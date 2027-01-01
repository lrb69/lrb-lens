// The quick tour. Everything Lrb says here is written below, so it never asks Gemini anything.
// It uses find, clip and stage from app.js, and make, openChat and chat from chat.js.

const card = find("card"), shade = find("shade"), rings = find("rings"), invite = find("invite");
const visible = (item) => item.getClientRects().length > 0;

const STOPS = [
  { show: () => [stage], title: "Lrb-Lens: Animation Analyzer",
    words: () => `Hi, I'm Lrb! I take an anime clip apart, frame by frame, drawing by drawing, and show you why it feels fast or slow. This one's ${clip.mine ? "yours" : "a fight scene"}. Press play!` },
  { show: () => [strip], title: "The boxes",
    words: "Each box is one drawing. The wider the box, the longer that drawing stays. Slide along them and the video follows." },
  { show: () => [document.querySelector(".now")], title: "Ones, twos and threes", counts: true,
    words: "A second has 24 frames, but artists rarely draw them all. A new drawing every frame is \"on ones\", and looks smooth. Every 2 or 3 frames is \"on twos\" or \"on threes\", and looks snappier. Longer than 4 is \"held\", like a pause." },
  { show: () => [find("cast"), strip], title: "Who is on screen", skip: () => !clip.cast.length,
    words: "The bars under the boxes show who is in each drawing, and the percent is their share of the clip. Press a name to jump to the next time they appear." },
  { show: () => [find("clips"), find("looks")], title: "Fights and looks", apart: true,
    words: "Pick another fight here, or change the style of the whole page." },
  { show: () => [...document.querySelectorAll(".try")].filter(visible), title: "Try your own clip",
    words: "Got a short clip of your own? Upload it, and my friend Koma finds every new drawing in it. Give it a name too, and it goes on the right side of the book's spine." },
  { show: () => [document.querySelector(".ask-here"), find("ask-lrb")].filter(visible).slice(0, 1), title: "Ask me anything",
    words: () => (clip.mine
      ? "Want to know where the longest hold is, or when the timing changes? Ask me. I only get the timing of your clip, so I can't see who is in it."
      : "Want to know why a punch feels fast, or how long someone is on screen? Ask me. The suggested questions are free.") },
];

let stops = [];         // the stops for this clip
let at = -1;            // which stop is showing, or -1 when there is no tour
let cameFrom = 0;       // how far down the page was before the tour

const seen = {          // private windows may not allow this, and then the invitation just shows again
  get: () => { try { return localStorage.getItem("tour"); } catch { return null; } },
  set: () => {
    document.body.classList.remove("new-here");
    try { localStorage.setItem("tour", "seen"); } catch {}
  },
};
document.body.classList.toggle("new-here", !seen.get());      // How it works glows until they take or skip the tour

// ---------- Where things go ----------

// One box around all of these
function around(items) {
  const areas = items.map((item) => item.getBoundingClientRect());
  const left = Math.max(4, Math.min(...areas.map((a) => a.left)) - 8), top = Math.min(...areas.map((a) => a.top)) - 8;
  const right = Math.min(innerWidth - 4, Math.max(...areas.map((a) => a.right)) + 8);
  return { left, top, right, bottom: Math.max(...areas.map((a) => a.bottom)) + 8 };
}

function place() {
  if (at < 0) return;
  const stop = stops[at], items = stop.show(), { left, top, right, bottom } = around(items), gap = 14;
  // Things that are far apart get a hole each, so nothing between them lights up
  const holes = (stop.apart ? items.map((item) => [item]) : [items]).map(around);
  const cut = holes.map((hole) => `M${hole.left} ${hole.top}H${hole.right}V${hole.bottom}H${hole.left}Z`).join("");
  shade.style.clipPath = `path(evenodd, "M0 0H${innerWidth}V${innerHeight}H0Z${cut}")`;
  rings.replaceChildren(...holes.map((hole) => {
    const ring = make("div", "ring");
    Object.assign(ring.style, { left: `${hole.left}px`, top: `${hole.top}px`, width: `${hole.right - hole.left}px`, height: `${hole.bottom - hole.top}px` });
    return ring;
  }));

  const { offsetWidth: wide, offsetHeight: tall } = card;
  let x = Math.max(12, Math.min(left, innerWidth - wide - 12)), y = innerHeight - tall - 12;    // if nothing else fits
  if (bottom + gap + tall <= innerHeight - 8) y = bottom + gap;
  else if (top - gap - tall >= 8) y = top - gap - tall;
  else if (right + gap + wide <= innerWidth - 8) [x, y] = [right + gap, Math.max(12, Math.min(top, y))];
  else if (left - gap - wide >= 8) [x, y] = [left - gap - wide, Math.max(12, Math.min(top, y))];
  Object.assign(card.style, { left: `${x}px`, top: `${y}px` });
}

// Leaves room below for the card, and clears the bar at the top of a phone
function bringIntoView(stop) {
  const { top, bottom } = around(stop.show()), highest = smallScreen.matches ? 56 : 14;
  const spare = innerHeight - (bottom - top) - card.offsetHeight - 22;
  scrollBy({ top: top - Math.max(highest, spare / 2), behavior: "instant" });
}

// ---------- Moving through it ----------

function showStop(to) {
  at = to;
  const stop = stops[at];
  const say = (words) => (typeof words === "function" ? words() : words);      // some depend on the clip
  find("card-title").textContent = say(stop.title);
  find("card-words").textContent = say(stop.words);
  find("card-place").textContent = `${at + 1} of ${stops.length}`;
  find("counts").hidden = !stop.counts;
  find("card-back").hidden = at === 0;
  const last = at === stops.length - 1;
  find("card-skip").hidden = last;
  find("card-next").textContent = last ? "Done" : "Next";
  bringIntoView(stop);
  place();
  find("card-next").focus({ preventScroll: true });
}

function startTour() {
  if (!clip || at >= 0) return;
  seen.set();
  invite.hidden = true;
  cameFrom = scrollY;
  stops = STOPS.filter((stop) => !stop.skip?.());
  document.body.classList.add("touring");
  shade.hidden = rings.hidden = card.hidden = false;
  showStop(0);
}

function endTour() {
  if (at < 0) return;
  at = -1;
  document.body.classList.remove("touring");
  shade.hidden = rings.hidden = card.hidden = true;
  scrollTo({ top: cameFrom, behavior: "instant" });
  [...document.querySelectorAll(".how")].find(visible)?.focus({ preventScroll: true });
}

find("counts").append(...[["Ones", 1], ["Twos", 2], ["Threes", 3]].map(([name, stays]) => {
  const row = make("div", "");
  row.append(make("span", "", name));
  for (let frame = 0; frame < 6; frame += stays) {
    const box = make("i", "");
    box.style.gridColumn = `span ${stays}`;
    row.append(box);
  }
  return row;
}));

for (const button of [find("invite-yes"), ...document.querySelectorAll(".how")]) button.onclick = startTour;
find("invite-no").onclick = () => { seen.set(); invite.hidden = true; };
find("card-skip").onclick = endTour;
find("card-back").onclick = () => showStop(at - 1);
find("card-next").onclick = () => (at === stops.length - 1 ? endTour() : showStop(at + 1));

addEventListener("keydown", (event) => { if (event.key === "Escape") endTour(); });
// They can press these buttons through the hole. The tour closes first, so the chat remembers the right place on the page
addEventListener("click", (event) => { if (event.target.closest?.(".ask-here, .ask-lrb, .try")) endTour(); }, true);
for (const change of ["scroll", "resize"]) addEventListener(change, place);
new ResizeObserver(place).observe(document.querySelector("main"));

// The invitation waits for the first clip, so it isn't the first thing anyone sees
document.addEventListener("clipchange", () => { if (!seen.get()) setTimeout(() => { invite.hidden = Boolean(seen.get()); }, 1200); }, { once: true });
