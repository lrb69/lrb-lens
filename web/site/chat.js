// The chat with Lrb. It uses clip, clips, shown, choose and goTo from app.js.

const chat = find("chat"), log = find("log"), ideas = find("ideas");
const askBox = find("ask-box"), askSend = find("ask-send"), openButton = find("ask-lrb");
const smallScreen = matchMedia("(max-width: 980px)");

let earlier = [];       // this chat so far, sent with each question so Lrb can follow along
let waiting = false;    // true while Lrb is answering
let talkedAbout = null; // the clip the last message was about
let pageWas = 0;        // how far down the page was before the chat opened

const make = (tag, name, words = "") => {
  const made = document.createElement(tag);
  made.className = name;
  made.textContent = words;
  return made;
};

// ---------- Messages ----------

function addMessage(kind, words) {
  const message = make("div", `message ${kind}`), inside = make("div", "inside");
  inside.append(make("p", "", words));
  message.append(inside);
  log.append(message);
  return inside;
}

const toNewest = () => { log.scrollTop = log.scrollHeight; };

const CHECKED = { timing: "Timing checked by Koma", scene: "Checked against the scene notes",
  both: "Checked by Koma and the scene notes" };

// Where a number is in the answer, or -1. The 12 inside 129 or 5.12 doesn't count
function placeOf(number, words) {
  if (!number) return -1;
  for (let at = words.indexOf(number); at >= 0; at = words.indexOf(number, at + 1)) {
    if (!/[\w.-]$/.test(words.slice(0, at)) && !/^(\w|\.\d)/.test(words.slice(at + number.length))) return at;
  }
  return -1;
}

function showAnswer(inside, news) {
  const text = inside.querySelector("p");
  const at = placeOf(news.number, news.answer);
  text.textContent = news.answer;
  if (at >= 0) {                              // the Fight page makes the main number big and red
    const after = at + news.number.length;
    text.replaceChildren(news.answer.slice(0, at), make("strong", "", news.number), news.answer.slice(after));
  }
  if (news.jumps.length) {
    const jumps = make("div", "jumps");
    jumps.append(...news.jumps.map((jump) => {
      const button = make("button", "jump", jump.words);
      button.onclick = () => showMoment(jump);
      button.dataset.clip = jump.clip;
      return button;
    }));
    inside.append(jumps);
  }
  if (news.status === "checked") {
    inside.append(make("small", "", CHECKED[news.checked] || CHECKED.timing));
    if (news.failed) {                        // the claim checker sent Lrb back at least once
      const tries = news.failed === 1 ? "Lrb's first try" : `Lrb's first ${news.failed} tries`;
      inside.append(make("small", "", `${tries} didn't pass, so he fixed it`));
    }
  }
  if (news.left <= 3) {
    const left = news.left === 0 ? "That was your last question for today" : `${news.left} question${news.left === 1 ? "" : "s"} left today`;
    inside.append(make("small", "", left));
  }
  if (news.status === "warning") inside.append(make("small", "", "I couldn't confirm all of this"));
}

async function showMoment({ clip: id, frame }) {
  if (clip.id !== id) await choose(clips.find((one) => one.id === id));
  if (clip.id === id) goTo(frame);
}

// ---------- Asking ----------

async function ask(question) {
  question = question.trim();
  if (!question || waiting || !clip) return;
  waiting = askSend.disabled = true;
  askBox.value = "";
  sayWhichClip();
  addMessage("mine", question);
  const inside = addMessage("lrb thinking", "Thinking…"), text = inside.querySelector("p");
  showIdeas();
  toNewest();

  let done = false;
  const hear = (news) => {
    if (news.step) text.textContent = news.step;
    if (news.wait) text.textContent = `Lots of questions right now. Trying again in ${news.wait} seconds…`;
    if (news.problem) text.textContent = news.problem;
    if (news.answer) {
      showAnswer(inside, news);
      earlier = [...earlier, { question, answer: news.plain, signature: news.signature }].slice(-5);
    }
    if (news.problem || news.answer) {
      done = true;
      inside.parentElement.classList.remove("thinking");
      inside.parentElement.classList.toggle("problem", Boolean(news.problem));
    }
    toNewest();
  };
  try {
    const reply = await fetch("api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        clip: clip.id, frame: shown, question, earlier,
        ...(clip.mine && { report: clip.report, report_signature: clip.signature, title: clip.given }),
      }),
    });
    if (!reply.ok) throw new Error(reply.status);
    const reader = reply.body.pipeThrough(new TextDecoderStream()).getReader();
    let rest = "";
    for (let piece = await reader.read(); !piece.done; piece = await reader.read()) {
      const lines = (rest + piece.value).split("\n");   // one line for each piece of news
      rest = lines.pop();
      lines.filter(Boolean).forEach((line) => hear(JSON.parse(line)));
    }
  } catch { /* explained just below */ }
  if (!done) hear({ problem: "I can't be reached right now. Try again in a moment." });
  waiting = askSend.disabled = false;
  showIdeas();
}

find("ask-form").onsubmit = (event) => {
  event.preventDefault();
  ask(askBox.value);
};

// ---------- Ideas for questions ----------

const alreadyAsked = new Set();

function showIdeas() {
  const left = (clip?.ask ?? []).filter((idea) => !alreadyAsked.has(clip.id + idea));
  ideas.replaceChildren(...left.map((idea) => {
    const button = make("button", "idea", idea);
    button.disabled = waiting;
    button.onclick = () => {
      alreadyAsked.add(clip.id + idea);
      ask(idea);
    };
    return button;
  }));
}

// A visitor's second clip takes the place of the first, so the chat about the first one is over
function forgetVisitorsClip() {
  if (talkedAbout !== "your-clip" && !log.querySelector('[data-clip="your-clip"]')) return;
  earlier = [];
  talkedAbout = "their last clip";
  for (const idea of [...alreadyAsked]) if (idea.startsWith("your-clip")) alreadyAsked.delete(idea);
  for (const button of log.querySelectorAll('[data-clip="your-clip"]')) button.disabled = true;
}

// Switching clips in the middle of a chat adds a line saying so
function sayWhichClip() {
  if (talkedAbout && talkedAbout !== clip.id) log.append(make("p", "now-about", `Now looking at ${clip.label}`));
  talkedAbout = clip.id;
}

document.addEventListener("clipchange", showIdeas);

// ---------- Opening and closing ----------

function openChat() {
  if (!log.children.length) {
    const hello = addMessage("lrb", clip?.mine
      ? "Hi, I'm Lrb! Ask me how your clip is timed. I only get Koma's numbers, so I can't see who is in it."
      : "Hi, I'm Lrb! Ask me how this fight is animated or who is on screen. I check every number before I answer.");
    hello.append(make("small", "", "You can ask 10 questions a day. The suggested ones are free, except on your own clip."));   // the 10 is set in limits.py
  }
  pageWas = scrollY;
  chat.hidden = false;
  document.body.classList.add("chatting");
  scrollTo(0, 0);
  fitScreen();
  showIdeas();
  toNewest();
  if (smallScreen.matches) find("close-chat").focus();   // focusing the box would bring up the keyboard
  else askBox.focus();
}

function closeChat() {
  chat.hidden = true;
  document.body.classList.remove("chatting");
  scrollTo(0, pageWas);
  (smallScreen.matches ? openButton : document.querySelector(".ask-here")).focus({ preventScroll: true });
}

openButton.onclick = openChat;
document.querySelector(".ask-here").onclick = openChat;
// Wide screens have an Ask button beside Play, and this one takes over once that has scrolled away
new IntersectionObserver(([seen]) => openButton.classList.toggle("spare", seen.isIntersecting)).observe(stage);
find("close-chat").onclick = closeChat;
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !chat.hidden) closeChat();
});

// A phone's keyboard covers half the screen, so the chat shrinks to fit above it and the video tucks away.
// iPhones also push the page up when the keyboard opens, so the chat moves to the part you can see.
function fitScreen() {
  const height = visualViewport?.height ?? innerHeight;
  const page = document.documentElement.style, was = page.getPropertyValue("--screen");
  page.setProperty("--screen", `${height}px`);
  page.setProperty("--pushed", `${visualViewport?.offsetTop ?? 0}px`);
  document.body.classList.toggle("short", height < 480);
  if (!chat.hidden && was !== `${height}px`) toNewest();
}
for (const change of ["resize", "scroll"]) (window.visualViewport ?? window).addEventListener(change, fitScreen);
fitScreen();
