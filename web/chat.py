"""Lets the website ask Lrb questions.

Lrb starts once and stays awake. Each question brings its own chat history, so nothing about
visitors is stored here.
"""
import asyncio
import json
import queue
import re
import threading
from pathlib import Path

from lens import tools
from lens.agent import Agent, AgentProblem
from web import limits
from web.prepare import HERE, VIDEOS, find_video
from web.signing import is_ours

CLIPS = {clip["id"]: clip for clip in json.loads((HERE / "clips.json").read_text(encoding="utf-8"))}
ANSWERS = HERE / "answers.json"  # made by web/save_answers.py
LONGEST_QUESTION = 400
MOST_EARLIER = 5  # how many earlier questions Lrb is reminded of
MOST_BUTTONS = 3
tools.CLIPS = VIDEOS  # the claim checker looks here, and Agent(clips=...) tells the tools

NOTE = """On the website
- You are chatting beside a video player on the Lrb-Lens website. Your name in this chat is Lrb.
- The person is looking at the clip {clip}, which is from {title}, and the video is on frame {frame} now.
  "This clip", "this fight" and "he" mean that clip. "Here" and "now" mean that frame.
- Rushil's notes on each clip. These are right, so trust them over your own guess. Never mention the notes to
  the person, just say what you know:
{people}
- The clips have these names on the page: {names}. In your answer write the short name, such as
  {clip}, and the page shows the full one. Only talk about other clips if the person does.
- The chat is narrow, so answer in 1 to 3 short sentences, and leave out the "Proof:" line.
- When you name a frame, write it as "frame 62". The page turns it into a button that jumps there, so
  mention the one or two frames that are most worth seeing: where something starts, changes or freezes.
  Where a shot ends is rarely worth seeing. Don't bring up the frame the video is on unless you are asked
  about "here" or "now".
- Say what makes the moment interesting. A long hold, or the frame where twos switch to ones, tells the
  person more than a percentage. Look for one with get_shot before you compare or describe shots.
- Explain what the timing does for the viewer in everyday words, as your own take, such as "so the hit lands
  hard" after a hold.
- If you are asked what happens at a frame, look at the picture and also use get_shot. Say how long that
  drawing stays, then what you see. One picture can't show movement, so don't guess what is moving.
- If you are asked what a term means, explain it, then point to a frame in this clip where it happens.
- Skip empty lines such as "you can check it out" or "it really comes alive", and don't end by suggesting
  a question when you have already answered one about a clip.
- These show the style. The clip and its numbers are made up, so never use them:
  "Shot 2, easily. It runs at 20 drawings per second, and shot 1 is at 9. The jump is at frame 45, where it
  goes from twos to ones, so the kick suddenly feels smoother."
  "Shot 3 opens on a hold. The drawing at frame 70 stays for 14 frames, so the fight seems to hold its
  breath before it starts again."
- Frames count from 0. If you are asked how many frames a clip has, say it like "117 frames, numbered
  0 to 116"."""


def tidy(question):
    return str(question).encode("utf-8", "ignore").decode().strip()  # also drops broken characters


def read_question(body):
    """Check what the page sent. Returns None if it isn't a proper question."""
    try:
        sent = json.loads(body)
        clip = CLIPS[sent["clip"]]["id"]
        question = tidy(sent["question"])
        frame = max(0, min(int(sent.get("frame") or 0), 100_000))
        # The page keeps the chat so far. Anything Lrb didn't really say is left out
        earlier = [(tidy(e["question"]), tidy(e["answer"])) for e in (sent.get("earlier") or [])[-MOST_EARLIER:]
                   if is_ours(tidy(e["question"]), tidy(e["answer"]), e.get("signature"))]
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        return None
    if not question or len(question) > LONGEST_QUESTION or any(not a.strip() or not b.strip() for a, b in earlier):
        return None
    return {"clip": clip, "question": question, "frame": frame, "earlier": earlier}


# ---------- Saved answers ----------

def measured(clip):
    """Changes if the video or Koma's results change, because then an old answer could be wrong."""
    report = tools.load(clip)[1]
    return [report["frames"], len(report["new_drawings"])]


def read_saved_answers():
    """The saved answers that are still right, as {(clip, question): answer}."""
    if not ANSWERS.exists():
        return {}
    saved = json.loads(ANSWERS.read_text(encoding="utf-8"))
    return {(one["clip"], one["question"]): one["news"] for one in saved
            if one["clip"] in CLIPS and one["question"] in CLIPS[one["clip"]]["ask"]
            and find_video(CLIPS[one["clip"]]) and one["measured"] == measured(one["clip"])}


def save_answer(clip, question, news):
    saved = json.loads(ANSWERS.read_text(encoding="utf-8")) if ANSWERS.exists() else []
    saved = [one for one in saved if (one["clip"], one["question"]) != (clip, question)]
    saved.append({"clip": clip, "question": question, "measured": measured(clip), "news": news})
    ANSWERS.write_text(json.dumps(saved, indent=1, ensure_ascii=False), encoding="utf-8")


# ---------- Lrb ----------

class Lrb(threading.Thread):
    """Keeps the agent awake in the background while the website runs."""

    def __init__(self):
        super().__init__(daemon=True)
        self.awake = threading.Event()  # set once Lrb is ready, or couldn't start
        self.problem = self.agent = self.loop = None

    def run(self):
        try:
            asyncio.run(self.stay_awake())
        except AgentProblem as problem:
            self.problem = str(problem)
        except Exception as error:
            self.problem = f"Lrb could not start: {error}"
        if self.problem and not self.awake.is_set():
            print(f"\nThe website works, but the chat doesn't yet. {self.problem}", flush=True)
        self.awake.set()

    async def stay_awake(self):
        self.loop, self.bedtime = asyncio.get_running_loop(), asyncio.Event()
        async with Agent(clips=VIDEOS) as self.agent:
            print("Lrb is ready to chat.", flush=True)
            self.awake.set()
            await self.bedtime.wait()

    def stop(self):
        if self.is_alive() and self.loop and self.agent:
            self.loop.call_soon_threadsafe(self.bedtime.set)
            self.join(5)

    def ask(self, **asked):
        """Yields news for the page: steps while Lrb works, then one answer or one problem."""
        self.awake.wait(60)
        if self.problem or not self.is_alive() or not self.agent:
            yield {"problem": self.problem or "Lrb is still waking up. Try again in a moment."}
            return
        news = queue.Queue()
        working = asyncio.run_coroutine_threadsafe(self.answer(news.put, **asked), self.loop)
        working.add_done_callback(lambda _: news.put(None))
        try:
            while (item := news.get()) is not None:
                yield item
        finally:
            working.cancel()  # does nothing if it finished, and stops using Gemini if the visitor left

    async def answer(self, tell, clip, question, frame, earlier):
        def on_step(tool, inputs):
            tell({"step": f"Looking at frame {inputs.get('frame')}…" if tool == "get_frame"
                  else "Koma is checking the clip…"})

        names = ", ".join(f"{c['id']} is {c['label']}" for c in CLIPS.values() if find_video(c))
        people = "\n".join(f"  {c['id']}: {c.get('about') or 'nothing to add'}"
                           for c in CLIPS.values())
        note = NOTE.format(clip=clip, people=people, title=CLIPS[clip]["title"], frame=frame, names=names)
        chat = self.agent.new_chat(note, earlier)
        chat.on_reply = limits.count_gemini
        try:
            reply = await chat.ask(question, on_step, lambda seconds: tell({"wait": seconds}))
            tell({"answer": with_full_names(reply.text), "plain": reply.text, "status": label_for(reply),
                  "number": main_number(reply), "jumps": find_jumps(reply, clip)})
        except AgentProblem as problem:
            tell({"problem": str(problem), "used_gemini": chat.replies > 0})
        except Exception as error:
            print(f"The chat had a problem: {error!r}", flush=True)
            tell({"problem": "Something went wrong. Try asking again.", "used_gemini": chat.replies > 0})


def with_full_names(text):
    """sword-1 becomes Sword of the Stranger 1."""
    for clip in CLIPS.values():
        text = re.sub(rf"\b{re.escape(clip['id'])}(\.\w{{3,4}})?\b", clip["label"], text, flags=re.I)
    return text


def label_for(reply):
    """"checked" only if Koma measured something in the answer. Saying which frames it is about isn't enough."""
    measured_kinds = ("timing", "mostly", "changes", "longest", "sections", "percent", "frames")
    real = any(c.get("kind") in ("drawings", "drawings_per_second") or c.get("kind") in measured_kinds and c.get("timing")
               for c in reply.claims)
    return reply.status if real or reply.status == "warning" else "nothing to check"


def main_number(reply):
    """The first measured number in the answer, which the Fight page makes big and red."""
    found = []
    for claim in reply.claims:
        value = claim.get("value")
        if isinstance(value, (int, float)) and claim.get("kind") not in ("start_frame", "end_frame", "shots"):
            unit = r" frames?" if claim["kind"] == "frames" else ""
            match = re.search(rf"(?<![\w.-]){re.escape(f'{value:g}')}{unit}(?![\w]|\.\d)", reply.text)
            if match:
                found.append((match.start(), match[0]))
    return min(found)[1] if found else ""


def find_jumps(reply, clip):
    """Buttons that take the visitor to the frames in the answer."""
    def clip_of(claim):
        return Path(str(claim.get("clip", ""))).stem.lower()

    claims = [c for c in reply.claims if clip_of(c) in CLIPS]
    about = {clip_of(c) for c in claims}
    places = []  # (clip, frame, words)
    # In "frame 54 to frame 79", only the start is worth jumping to
    text = re.sub(r"\b(frames?\s+\d+)\s*(?:to|-|–|through|until)\s*(?:frame\s+)?\d+", r"\1", reply.text, flags=re.I)
    text = re.sub(r"\b(between frames?\s+\d+) and (?:frame\s+)?\d+", r"\1", text, flags=re.I)
    for number in map(int, re.findall(r"\bframes?\s+(\d+)", text, re.I)):
        named = [clip_of(c) for c in claims if number in (c.get("start_frame"), c.get("end_frame"), c.get("value"))]
        home = clip if not about else next(iter(about)) if len(about) == 1 else named[0] if named else None
        if home:
            places.append((home, number, f"frame {number}"))
    if not places:  # no frame in the text, so go to the start of each shot it talks about
        for claim in claims:
            if claim.get("shot"):
                shots = tools.shots_of(tools.load(clip_of(claim))[1])
                places.append((clip_of(claim), shots[claim["shot"] - 1][0], f"shot {claim['shot']}"))
    jumps = []
    for home, frame, words in dict.fromkeys(places):
        if 0 <= frame < tools.load(home)[1]["frames"]:
            words = words if home == clip else f"{CLIPS[home]['label']}, {words}"
            jumps.append({"clip": home, "frame": frame, "words": words})
    return jumps[:MOST_BUTTONS]
