// Visitors can see how their own clip is timed. Koma measures it on the server, which deletes it straight away.
// The page plays the copy that never left the visitor's computer. It uses app.js and chat.js.

const box = find("upload"), pick = find("upload-file"), fire = find("upload-fire"), clipName = find("upload-clip-name");
const send = find("upload-send"), bar = find("upload-bar"), news = find("upload-news");
const BIGGEST = 20_000_000, STRAIGHT = 4_000_000, LONGEST = 10;     // the same as in upload.py

let picked = null;      // the file, once it has passed the checks
let sending = null;     // lets Cancel stop it halfway
let usedUp = "";        // why there are no uploads left today

function sayNews(words, problem = false) {
  news.textContent = words;
  news.classList.toggle("wrong", problem);
}

function showProgress(percent) {
  bar.classList.toggle("idle", percent === null);
  bar.value = percent ?? 0;
}

// With no uploads left, sending a clip would only be refused, so the box says so and switches off
function noneLeft(why) {
  usedUp = why;
  picked = null;
  pick.disabled = fire.disabled = clipName.disabled = send.disabled = true;
  sayNews(why, true);
}

// ---------- Checking the file before it is sent ----------

// Loads the clip in a hidden video, which also shows whether this browser can play it
function openClip(file) {
  return new Promise((done, failed) => {
    const probe = document.createElement("video");
    probe.muted = true;
    probe.playsInline = true;
    probe.preload = "auto";
    probe.onloadeddata = () => done(probe);
    probe.onerror = () => failed(new Error("This browser can't play that video. Save it as an H.264 .mp4 and try again."));
    setTimeout(() => failed(new Error("That video took too long to open. Try another one.")), 15000);
    probe.src = URL.createObjectURL(file);
    probe.load();
  });
}

function closeClip(probe) {
  URL.revokeObjectURL(probe.src);
  probe.removeAttribute("src");
}

const kindOf = (file) => (/webm/.test(file.type) || /\.webm$/i.test(file.name) ? "video/webm" : "video/mp4");

async function checkFile() {
  const file = pick.files[0];
  picked = null;
  send.disabled = true;
  find("upload-name").textContent = file ? file.name : "Choose a clip";
  if (!file) return sayNews("");
  if (!/\.(mp4|m4v|webm)$/i.test(file.name)) return sayNews("That isn't an .mp4 or .webm video.", true);
  if (file.size > BIGGEST) {
    return sayNews(`That clip is ${(file.size / 1e6).toFixed(1)} MB, and the most is 20 MB. Try a shorter one, or save it at 720p.`, true);
  }
  sayNews("Checking the clip…");
  try {
    const probe = await openClip(file), { duration } = probe;
    closeClip(probe);
    if (file !== pick.files[0]) return;       // they picked another one meanwhile
    if (!Number.isFinite(duration)) throw new Error("I couldn't tell how long that video is. Save it as an .mp4 and try again.");
    if (duration > LONGEST + 0.5) throw new Error(`That clip is ${Math.round(duration)} seconds long, and the most is ${LONGEST}.`);
    picked = file;
    send.disabled = false;
    sayNews(`Ready: ${duration.toFixed(1)} seconds, ${(file.size / 1e6).toFixed(1)} MB`);
  } catch (problem) {
    if (file === pick.files[0]) sayNews(problem.message, true);
  }
}

// Empties the box after a clip is measured, ready for the next one
function startAgain() {
  find("upload-form").reset();
  find("upload-name").textContent = "Choose a clip";
  picked = null;
  sayNews("");
}

// ---------- Big clips ----------

class Refused extends Error {
  constructor(why, usedUp) { super(why); this.usedUp = usedUp; }
}

// The live site can't take more than about 4 MB directly, so it says where a bigger clip should go
async function askWhere(file) {
  const reply = await fetch("api/big-clip", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind: kindOf(file) }), signal: sending.signal,
  });
  if (!reply.ok) throw new Error(reply.status);
  return reply.json();
}

// Puts the clip in a private store, which our server empties as soon as it has read it. This older way of sending
// is used because it can tell how much has gone
function store(file, { to, headers }, signal) {
  return new Promise((done, failed) => {
    const request = new XMLHttpRequest();
    request.open("PUT", to);
    for (const [name, value] of Object.entries(headers)) request.setRequestHeader(name, value);
    request.upload.onprogress = ({ loaded, total }) => {
      const percent = Math.min(99, Math.floor(loaded / total * 100));
      showProgress(percent);
      sayNews(`Sending your clip… ${percent}%`);
    };
    request.onload = () => {
      if (request.status !== 200) return failed(new Error(request.status));
      showProgress(0);
      sayNews("Koma is getting ready…");
      done();
    };
    request.onerror = () => failed(new Error("The clip couldn't be sent"));
    signal.onabort = () => { request.abort(); failed(new DOMException("Cancelled", "AbortError")); };
    request.send(file);
  });
}

// ---------- Measuring ----------

async function measure() {
  if (!picked || sending) return;
  const file = picked, name = clipName.value.trim().replace(/\s+/g, " ");      // exactly what they typed
  sending = new AbortController();
  send.disabled = pick.disabled = fire.disabled = true;
  sayNews("Sending your clip…");
  showProgress(0);
  let result = null, problem = null, stop = false;
  try {
    const where = file.size > STRAIGHT ? await askWhere(file) : { straight: true };
    if (where.problem) throw new Refused(where.problem, where.used_up);
    if (!where.straight) await store(file, where, sending.signal);
    const reply = await fetch(`api/measure?fire=${fire.checked}`, {
      method: "POST", signal: sending.signal,
      headers: { "Content-Type": where.straight ? kindOf(file) : "application/json" },
      body: where.straight ? file : JSON.stringify({ stored: where.stored, signature: where.signature }),
    });
    if (!reply.ok) throw new Error(reply.status);
    const reader = reply.body.pipeThrough(new TextDecoderStream()).getReader();
    let rest = "";
    for (let piece = await reader.read(); !piece.done; piece = await reader.read()) {
      const lines = (rest + piece.value).split("\n");
      rest = lines.pop();
      for (const line of lines.filter(Boolean)) {
        const one = JSON.parse(line);
        if (one.done !== undefined) {
          showProgress(one.done);
          sayNews(`Koma is measuring every frame… ${one.done}%`);
        }
        if (one.problem) [problem, stop] = [one.problem, one.used_up];
        if (one.clip) result = { left: where.left, ...one };
      }
    }
    if (result) {
      await showClip(file, name, result);
      startAgain();
      if (result.left === 0) usedUp = "That's your 2 clips for today! Come back tomorrow for more.";
    }
    else sayNews(problem ?? "Koma stopped before it finished. Try again in a moment.", true);
  } catch (error) {
    if (error.name === "AbortError") sayNews("");
    else if (error instanceof Refused) {
      [problem, stop] = [error.message, error.usedUp];
      sayNews(problem, true);
    }
    else sayNews("That didn't work. Check your connection and try again.", true);
  }
  sending = null;
  showProgress(null);
  pick.disabled = fire.disabled = false;
  send.disabled = !picked;
  if (stop) usedUp = problem;
  if (usedUp) noneLeft(usedUp);
}

// ---------- Showing it ----------

function takePicture(probe, frame, fps) {
  return new Promise((done, failed) => {
    probe.onseeked = () => {
      const canvas = document.createElement("canvas");
      canvas.width = Math.min(1280, probe.videoWidth);
      canvas.height = Math.round(canvas.width * probe.videoHeight / probe.videoWidth);
      canvas.getContext("2d").drawImage(probe, 0, 0, canvas.width, canvas.height);
      done(canvas.toDataURL("image/jpeg", 0.88));
    };
    setTimeout(() => failed(new Error("Couldn't show a picture")), 10000);
    probe.currentTime = (frame + 0.5) / fps;
  });
}

async function showClip(file, name, { clip: timing, left }) {
  const { drawings, frames, fps } = timing;
  const stays = drawings.map((from, n) => (drawings[n + 1] ?? frames) - from);
  const held = Math.max(...stays), at = drawings[stays.indexOf(held)];
  const wanted = [Math.floor(frames * 0.15), at, Math.floor(frames * (at > frames / 2 ? 0.4 : 0.8))];
  const probe = await openClip(file), stills = [];
  for (const frame of wanted) stills.push(await takePicture(probe, frame, fps));
  const { videoWidth: width, videoHeight: height } = probe;
  closeClip(probe);

  const others = clips.filter((one) => !one.mine), frameWord = held === 1 ? "frame" : "frames";
  const mine = {
    ...timing, id: "your-clip", mine: true, given: name, label: "Your clip", title: name || "Your clip", japanese: "あなたのクリップ",
    volume: others.length + 1, file, stills, pictures: wanted, video: file.name, width, height, sound: true, cast: [],
    ask: ["Is it mostly on ones or twos?", "Where is the longest hold?", "Does the timing change?"],
    question: "Which drawing is held longest?", answer: `The one at frame ${at}. It stays for ${held} ${frameWord}.`,
    short_answer: [`The one at frame ${at}. It stays for`, `${held} ${frameWord}.`],
  };
  const uploads = left === undefined ? "" : left ? ` You have ${left} upload left today.` : " That was your last upload for today.";
  mine.note = [...timing.notes, `Koma measured this just now and can make mistakes, so check it by eye.${uploads}`].join(" ");
  clips = [...others, mine];
  buildClipPicker();
  forgetVisitorsClip();
  box.close();
  choose(mine);
  scrollTo(0, 0);
}

// The spine was made for names of about 21 letters, so longer ones get smaller. Japanese letters are twice as wide
function fitTitle() {
  const size = [...clip.title].reduce((sum, letter) => sum + (letter > "\u2e80" ? 2 : 1), 0);
  find("spine-title").style.setProperty("--fit", Math.min(1, 21 / size));
  find("spine-japanese").style.setProperty("--fit", Math.min(1, 14 / Math.max(1, clip.japanese.length)));
}

document.addEventListener("clipchange", () => {
  fitTitle();
  document.querySelector(".stamp").textContent = clip.mine ? "Measured by Koma" : "Checked by Koma";
  const thing = clip.mine ? "your clip" : "this fight";
  askBox.placeholder = `Ask about ${thing}`;
  openButton.textContent = `Ask Lrb about ${thing}`;
  find("own-note").textContent = clip.note ?? "";
  find("own-note").hidden = !clip.note;
});

// ---------- Opening and closing ----------

for (const button of document.querySelectorAll(".try")) button.onclick = () => { video.pause(); box.showModal(); };
find("upload-cancel").onclick = () => box.close();
box.onclose = () => sending?.abort();
pick.onchange = checkFile;
find("upload-form").onsubmit = (event) => {
  event.preventDefault();
  measure();
};
