// Plays a clip and keeps the timing strip in step with it.

const find = (id) => document.getElementById(id);
const video = find("video"), strip = find("strip"), play = find("play"), stage = find("stage");
const frameBox = find("frame");
const TIMINGS = { 1: "on ones", 2: "on twos", 3: "on threes", 4: "on fours" };

const drawScreen = makeManga(find("screen"));
const drawStills = [makeManga(find("still-1")), makeManga(find("still-2"))];

// The phone copies are 1280 pixels wide. Any screen that could show more gets the original video
const smallPhone = Math.max(screen.width, screen.height) <= 1000 && screen.width * Math.min(devicePixelRatio, 2) <= 1280;

let clips = [];
let clip = null;        // the clip on the page now
let drawing = -1;       // which drawing is showing, counted from 0
let shown = 0;          // the exact frame showing
let boxes = [];         // one box in the strip for each drawing
let pictures = [];      // the cover and the two small pictures
let started = false;    // false while the cover is still up
let wanted = null;      // the frame to jump to once the video finishes its last jump
let starting = 0;       // when Play was pressed, until the video really moves
let startedAt = 0;      // where in the video that was, in seconds
let manga = true;       // dots, or the original colours

// Problems are shown in words, even where the button is only an icon
function sayProblem(words) {
  play.classList.add("message");
  play.textContent = words;
}

// ---------- Working out where we are ----------

// Drawing 5 lasts until drawing 6 starts, and the last one lasts until the clip ends
const endOf = (n) => clip.drawings[n + 1] ?? clip.frames;
const shotOf = (frame) => clip.shots.findLastIndex((start) => start <= frame);

function drawingAt(frame) {
  let low = 0, high = clip.drawings.length - 1;
  while (low < high) {                       // look in the middle, then throw away half
    const middle = Math.ceil((low + high) / 2);
    if (clip.drawings[middle] <= frame) low = middle; else high = middle - 1;
  }
  return low;
}

const isThere = (one, frame) => one.on_screen.some(([first, last]) => first <= frame && frame <= last);

function showFrame(frame) {
  frame = Math.max(0, Math.min(frame, clip.frames - 1));
  shown = frame;
  const shot = shotOf(frame);
  find("shot").textContent = `Shot ${shot + 1} of ${clip.shots.length}`;
  find("frames").textContent = clip.frames - 1;
  if (document.activeElement !== frameBox) frameBox.value = frame;   // don't change it while they type
  const now = drawingAt(frame);
  const through = (frame - clip.drawings[now] + 0.5) / (endOf(now) - clip.drawings[now]);
  boxes[now].style.setProperty("--through", through);   // where the handle sits in its box
  if (now === drawing) return;
  boxes[drawing]?.classList.remove("on");
  boxes[now].classList.add("on");
  drawing = now;
  clip.cast.forEach((one, i) => find("cast").children[i].classList.toggle("here", isThere(one, clip.drawings[now])));
  const stays = endOf(now) - clip.drawings[now];
  find("now-word").textContent = TIMINGS[stays] ?? "held";
  find("now-detail").textContent = `This drawing stays for ${stays} frame${stays === 1 ? "" : "s"}`;
  const word = document.createElement("strong");
  word.textContent = find("now-word").textContent;
  find("full-now").replaceChildren(word, ` ${stays} frame${stays === 1 ? "" : "s"}`);      // the same, for full screen
  strip.setAttribute("aria-valuenow", now + 1);
  strip.setAttribute("aria-valuetext", `Drawing ${now + 1} of ${clip.drawings.length}, frame ${frame}`);
}

// ---------- Drawing the pictures ----------

// Each shot has its own brightness, so dark scenes still show their lines
const lookAt = (frame) => clip.looks[shotOf(frame)];

function redraw() {
  if (!clip) return;
  const source = started ? video : pictures[0];
  if (source) drawScreen?.(source, lookAt(clip.drawings[drawing]), { dots: manga });
  drawStills.forEach((draw, i) => {
    if (pictures[i + 1]) draw?.(pictures[i + 1], lookAt(clip.pictures[i + 1]), { dots: manga });
  });
}

// The browser calls this each time it shows a new frame of the video
function onVideoFrame(_, info) {
  if (!video.paused && info.mediaTime > startedAt) starting = 0;     // it really moves, and some browsers are slow to say so
  if (started && clip) {
    const frame = Math.min(Math.floor(info.mediaTime * clip.fps + 0.05), clip.frames - 1);
    drawScreen?.(video, lookAt(frame), { dots: manga });
    // While paused, goTo has already said where we are, and a late frame could be an old one
    if (!video.paused || video.ended) showFrame(frame);
  }
  waitForFrame();
}

function waitForFrame() {
  if (video.requestVideoFrameCallback) video.requestVideoFrameCallback(onVideoFrame);
  else requestAnimationFrame((time) => onVideoFrame(time, { mediaTime: video.currentTime }));
}

// ---------- Moving around ----------

function goTo(frame) {
  if (play.disabled) return;
  video.pause();
  started = true;
  stage.classList.add("started");
  frame = Math.max(0, Math.min(frame, clip.frames - 1));
  wanted = frame;
  if (!video.seeking) jump();
  showFrame(frame);
}

// While sliding, frames are asked for faster than the video can jump, so only the newest one is kept
function jump() {
  if (wanted === null) return;
  video.currentTime = (wanted + 0.5) / clip.fps;   // the middle of the frame, to be safe
  wanted = null;
}

function step(by) {
  const to = Math.max(0, Math.min(drawing + by, clip.drawings.length - 1));
  goTo(clip.drawings[to]);
}

function togglePlay() {
  // Some browsers take a moment to start. A second press in that moment would only cancel the first
  if (starting && performance.now() - starting < 1500) return;
  if (!video.paused) return video.pause();
  jump();
  if ((!started && video.currentTime > 0) || video.ended) video.currentTime = 0;
  started = true;
  starting = performance.now();
  startedAt = video.currentTime;
  video.play().catch(() => { starting = 0; showPlayButton(); });   // it couldn't start, so the button says Play
}

function showPlayButton() {
  const playing = !video.paused && !video.ended;
  stage.classList.toggle("playing", playing);
  if (started) stage.classList.add("started");
  if (play.disabled || play.classList.contains("message")) return;
  play.textContent = playing ? "Pause" : video.ended ? "Play again" : "Play the clip";
}

// ---------- Sound ----------

function setSound(on) {
  video.muted = !on;
  find("sound").classList.toggle("on", on);
  find("sound").title = on ? "Turn the sound off" : "Turn the sound on";
  find("sound").setAttribute("aria-label", find("sound").title);
}

find("sound").onclick = () => {
  setSound(video.muted);
  try { localStorage.setItem("sound", video.muted ? "off" : "on"); } catch {}   // private windows may not allow it
};

function showSoundButton() {
  find("sound").disabled = !clip.sound;      // a silent clip says "No sound" instead
  if (clip.sound) return setSound(!video.muted);
  find("sound").removeAttribute("aria-label");
  find("sound").title = "";
}

// ---------- Choosing a clip ----------

function buildStrip() {
  const longest = Math.max(...clip.shots.map((start, i) => (clip.shots[i + 1] ?? clip.frames) - start));
  boxes = [];
  strip.replaceChildren(...clip.shots.map((start, i) => {
    const end = clip.shots[i + 1] ?? clip.frames;
    const row = document.createElement("div");
    row.className = "shot";
    row.style.setProperty("--frames", end - start);
    row.style.setProperty("--share", (end - start) / longest);
    row.dataset.name = `Shot ${i + 1}`;
    const rows = document.createElement("div"), line = document.createElement("div");
    rows.className = "rows";
    line.className = "line";
    // Under each drawing, a bar for everyone who is in it
    const bars = clip.cast.map(() => {
      const bar = document.createElement("div");
      bar.className = "bar";
      return bar;
    });
    clip.drawings.forEach((from, n) => {
      if (from < start || from >= end) return;
      const box = document.createElement("i");
      box.style.flexGrow = endOf(n) - from;
      box.dataset.drawing = n;
      line.append(box);
      boxes[n] = box;
      bars.forEach((bar, who) => {
        const part = document.createElement("b");
        part.style.flexGrow = endOf(n) - from;
        part.classList.toggle("on", isThere(clip.cast[who], from));
        bar.append(part);
      });
    });
    rows.append(line, ...bars);
    row.append(rows);
    return row;
  }));
  strip.classList.toggle("tight", clip.frames > 180);
  strip.setAttribute("aria-valuemax", clip.drawings.length);
  frameBox.max = clip.frames - 1;
}

// The names under the strip. Pressing one goes to the next time they appear
function buildCast() {
  find("cast").replaceChildren(...clip.cast.map((one) => {
    const button = document.createElement("button"), key = document.createElement("span");
    key.className = "key";
    button.append(key, `${one.who} ${one.percent}%`);
    button.title = `On screen for ${one.percent}% of the clip. Go to the next time`;
    button.onclick = () => goTo((one.on_screen.find(([first]) => first > shown) ?? one.on_screen[0])[0]);
    return button;
  }));
}

const loadPicture = (url) => new Promise((done) => {
  const picture = new Image();
  picture.onload = () => done(picture);
  picture.onerror = () => done(null);
  picture.src = url;
});

// Shows how much has arrived, so a slow connection doesn't look broken
async function download(answer, stillWanted) {
  const size = Number(answer.headers.get("Content-Length")), pieces = [];
  let arrived = 0;
  const reader = answer.body.getReader();
  for (let piece = await reader.read(); !piece.done; piece = await reader.read()) {
    if (!stillWanted()) { reader.cancel(); break; }
    pieces.push(piece.value);
    arrived += piece.value.length;
    if (size) play.textContent = `${Math.min(99, Math.floor(arrived / size * 100))}%`;
  }
  return new Blob(pieces, { type: answer.headers.get("Content-Type") });
}

async function choose(next) {
  video.pause();
  clip = next;
  drawing = -1;
  wanted = null;
  started = false;
  pictures = [];
  stage.classList.remove("started", "playing");
  play.disabled = true;
  play.textContent = "0%";
  play.title = "Loading the clip";

  document.querySelectorAll("[data-volume]").forEach((spot) => { spot.textContent = clip.volume; });
  find("spine-title").textContent = clip.title;
  find("spine-japanese").textContent = clip.japanese;
  find("question").textContent = clip.question;
  find("answer").textContent = clip.answer;
  [find("answer-start").textContent, find("answer-end").textContent] = clip.short_answer;
  find("screen").style.setProperty("--shape", clip.width / clip.height);
  play.classList.remove("message");
  showSoundButton();
  document.dispatchEvent(new Event("clipchange"));   // chat.js listens for this
  for (const button of find("clips").children) {
    const chosen = button.dataset.id === clip.id;
    button.setAttribute("aria-pressed", chosen);
    if (chosen) find("clips").scrollLeft = button.offsetLeft - (find("clips").clientWidth - button.offsetWidth) / 2;
  }
  buildStrip();
  buildCast();
  showFrame(clip.pictures[0]);

  const folder = `clips/${clip.id}/`;
  const loading = [1, 2, 3].map(async (n) => {
    const picture = await loadPicture(clip.stills?.[n - 1] ?? `${folder}picture${n}.jpg`);
    if (clip !== next) return;               // they picked another clip while this one loaded
    pictures[n - 1] = picture;
    redraw();                                // show each picture as soon as it arrives
  });
  await loading[0];                          // the cover comes before the video
  if (clip !== next) return;
  try {
    // Load the whole video first, so jumping to any frame is instant
    let file = clip.file;                    // a visitor's own clip is already here
    if (!file) {
      const answer = await fetch(folder + (smallPhone && clip.phone ? clip.phone : clip.video));
      if (!answer.ok) throw new Error(answer.status);
      file = await download(answer, () => clip === next);
    }
    if (clip !== next) return;
    URL.revokeObjectURL(video.src);
    video.src = URL.createObjectURL(file);
    video.load();
    play.title = "";
    play.disabled = false;     // phones may not load any of it until play is tapped
    showPlayButton();
  } catch {
    if (clip === next) sayProblem("The video didn't load. Refresh the page");
  }
}

function buildClipPicker() {
  find("clips").replaceChildren(...clips.map((one) => {
    const button = document.createElement("button");
    button.dataset.id = one.id;
    const name = document.createElement("span");
    name.textContent = one.label;
    button.append(name);
    if (one.video) {
      const picture = new Image();
      picture.src = one.stills?.[0] ?? `clips/${one.id}/small.jpg`;
      picture.alt = "";
      const shot = one.shots.filter((start) => start <= one.pictures[0]).length - 1;
      picture.style.filter = `grayscale(1) brightness(${1.1 / one.looks[shot].bright}) contrast(1.3)`;
      button.prepend(picture);
    } else {
      button.disabled = true;
      button.title = "Not added yet";
    }
    button.onclick = () => choose(one);
    return button;
  }));
}

// ---------- Choosing a look ----------

function showLook(look) {
  document.documentElement.dataset.look = look;
  for (const button of find("looks").children) button.setAttribute("aria-pressed", button.dataset.show === look);
  requestAnimationFrame(redraw);             // the panels have changed shape
}

find("looks").onclick = (event) => {
  const look = event.target.dataset.show;
  if (look) showLook(look);
};

// ---------- Sliding along the strip ----------

// The frame under the mouse or finger
function frameAt(x, y) {
  const away = (box, at, from, to) => Math.max(box[from] - at, at - box[to], 0);
  const nearest = (items, distance) => items.reduce((best, item) => (distance(item) < distance(best) ? item : best));
  const across = (item) => away(item.getBoundingClientRect(), x, "left", "right");
  const down = (item) => away(item.getBoundingClientRect(), y, "top", "bottom");
  // Phones have one row for each shot, and wider screens have them all in one row
  const shot = nearest([...strip.children], (row) => down(row) * 10000 + across(row));
  const box = nearest([...shot.querySelectorAll("i")], across);
  const n = Number(box.dataset.drawing), { left, width } = box.getBoundingClientRect();
  const through = Math.max(0, Math.min((x - left) / width, 0.999));
  return clip.drawings[n] + Math.floor(through * (endOf(n) - clip.drawings[n]));
}

let slide = null;       // where the mouse or finger went down

strip.onpointerdown = (event) => {
  if (event.button !== 0 || !event.isPrimary || !clip) return;
  slide = { x: event.clientX, moving: event.pointerType === "mouse" };
  strip.setPointerCapture(event.pointerId);
  if (slide.moving) goTo(frameAt(event.clientX, event.clientY));
};
strip.onpointermove = (event) => {
  if (!slide) return;
  // A finger may only be scrolling the page, so wait until it moves sideways
  if (Math.abs(event.clientX - slide.x) > 6) slide.moving = true;
  if (slide.moving) goTo(frameAt(event.clientX, event.clientY));
};
strip.onpointerup = (event) => {
  if (slide && !slide.moving) goTo(frameAt(event.clientX, event.clientY));    // a tap
  slide = null;
};
strip.onpointercancel = () => { slide = null; };

// ---------- Typing a frame number ----------

let typing;
function goToTyped() {
  clearTimeout(typing);
  if (frameBox.value !== "") goTo(Math.round(frameBox.value));
}
frameBox.onfocus = () => { video.pause(); frameBox.select(); };
frameBox.oninput = () => { clearTimeout(typing); typing = setTimeout(goToTyped, 600); };   // they may still be typing
frameBox.onkeydown = (event) => { if (event.key === "Enter") frameBox.blur(); };
frameBox.onchange = goToTyped;
frameBox.onblur = () => {
  clearTimeout(typing);
  requestAnimationFrame(() => showFrame(shown));   // a number that is too big becomes the last frame
};

// ---------- Buttons ----------

play.onclick = togglePlay;
find("back").onclick = () => step(-1);
find("next").onclick = () => step(1);
strip.onkeydown = (event) => {
  const moves = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, Home: -Infinity, End: Infinity };
  if (!(event.key in moves)) return;
  event.preventDefault();
  step(moves[event.key]);
};
find("ink-switch").onclick = (event) => {
  manga = !manga;
  event.target.textContent = manga ? "Show the original colours" : "Show it as manga";
  redraw();
};
video.onplay = showPlayButton;
video.onplaying = video.onpause = video.onended = () => { starting = 0; showPlayButton(); };
video.onseeked = () => { showPlayButton(); if (started) redraw(); jump(); };
video.onerror = () => sayProblem("This browser can't play the video");
const resized = new ResizeObserver(() => requestAnimationFrame(redraw));
resized.observe(find("screen"));
resized.observe(find("still-1"));

// ---------- Start ----------

document.addEventListener("touchstart", () => {}, { passive: true });   // iPhones only show a pressed button if a page listens for touches

if (!drawScreen) document.documentElement.classList.add("no-manga");   // show the plain video instead
// Phones have a mail app, but many computers don't, so there it opens a new Gmail message instead
if (matchMedia("(hover: hover) and (pointer: fine)").matches) {
  const email = find("email");
  email.href = "https://mail.google.com/mail/?view=cm&fs=1&to=" + email.href.replace("mailto:", "");
  email.target = "_blank";
  email.rel = "noopener";
}

let kept = "off";                            // silent until the visitor asks for sound
try { kept = localStorage.getItem("sound") ?? "off"; } catch {}
setSound(kept === "on");

showLook(document.documentElement.dataset.look);
waitForFrame();
fetch("clips/clips.json").then((answer) => answer.json()).then((all) => {
  clips = all;
  buildClipPicker();
  const first = clips.find((one) => one.video);
  if (first) choose(first);
  else sayProblem("Add a video to web/videos first");
}).catch(() => sayProblem("The clips didn't load. Refresh the page"));
