// The full screen button. It uses find, play and strip from app.js, and endTour from tour.js.
// iPhones only allow real full screen for plain videos, and this clip is drawn on a canvas.
// So the page itself changes first, and then the browser is asked to hide its own bars too.

const fullButton = find("full");
let pageAt = 0;         // how far down the page was
let resting;            // counts down to hiding the controls

const isFull = () => document.body.classList.contains("full");

// On wide screens the controls float over the clip, so they hide when nothing has moved for a while
function wake() {
  clearTimeout(resting);
  document.body.classList.remove("quiet");
  if (isFull()) resting = setTimeout(rest, 2500);
}

function rest() {
  if (!isFull()) return;
  const busy = slide || document.activeElement === frameBox || document.querySelector(".timing:hover, .controls :hover, .full-button:hover");
  if (busy && matchMedia("(hover: hover)").matches) return wake();
  document.body.classList.add("quiet");
}

function setFull(on) {
  if (on === isFull()) return;
  if (on) {
    pageAt = scrollY;
    endTour();
  }
  document.body.classList.toggle("full", on);
  wake();
  fullButton.title = on ? "Leave full screen" : "Full screen";
  fullButton.setAttribute("aria-label", fullButton.title);
  if (on) {
    document.documentElement.requestFullscreen?.()
      .then(() => { if (!isFull()) document.exitFullscreen(); })      // they left before it had opened
      .catch(() => {});                                               // if the browser says no, the clip still fills the page
    strip.focus({ preventScroll: true });                             // so the arrow keys work straight away
  } else {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    scrollTo(0, pageAt);
    fullButton.focus({ preventScroll: true });
  }
}

fullButton.onclick = () => setFull(!isFull());

// A finger on the clip shows or hides the controls. A mouse shows them by moving, and a click plays or pauses
// Safari doesn't always say, or says wrongly, whether a click was a finger. It is right when the press starts
let pressedWith = "mouse";
const onClip = (event) => event.target === find("screen") || event.target === stage;
for (const kind of ["pointermove", "pointerdown"]) document.addEventListener(kind, (event) => {
  if (kind === "pointerdown") pressedWith = event.pointerType;
  if (isFull() && (event.pointerType === "mouse" || !onClip(event))) wake();
});
stage.addEventListener("click", (event) => {
  if (!isFull() || !onClip(event)) return;
  if (pressedWith === "mouse") play.click();
  else if (document.body.classList.contains("quiet")) wake();
  else { clearTimeout(resting); document.body.classList.add("quiet"); }
});

// Esc leaves the browser's full screen without telling the page which key was pressed
document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement) setFull(false); });

document.addEventListener("keydown", (event) => {
  if (!isFull() || event.ctrlKey || event.metaKey || event.altKey) return;
  if (event.key === "Escape") return setFull(false);
  wake();
  if (event.target.closest?.("button, input")) return;      // Space already presses a button
  if (event.key === " ") { event.preventDefault(); play.click(); }
  else if (event.target !== strip) strip.onkeydown(event);
});
