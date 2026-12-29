"""Lets the website ask Lrb questions.

Lrb starts once and stays awake. Each question brings its own chat history, so nothing about
visitors is stored here.
"""
import asyncio
import json
import re
import time
from pathlib import Path

from google.genai import types

from lens import scenes, tools
from lens.agent import Agent, AgentProblem
from server import mcp
from web import limits
from web.prepare import HERE, VIDEOS, find_video
from web.settings import LIVE
from web.signing import is_ours
from web.upload import REPORT

CLIPS = {clip["id"]: clip for clip in json.loads((HERE / "clips.json").read_text(encoding="utf-8"))}
ANSWERS = HERE / "answers.json"  # made by web/save_answers.py
LONGEST_QUESTION = 400
LONGEST_TITLE = 40  # the name a visitor gives their clip
MOST_EARLIER = 5  # how many earlier questions Lrb is reminded of
MOST_BUTTONS = 3
tools.CLIPS = VIDEOS
if LIVE:
    tools.REPORTS = HERE / "reports"  # measured by Koma before the site was published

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
  person more than a percentage. Look for one in Koma's report before you compare or describe shots.
- Explain what the timing does for the viewer in everyday words, as your own take, such as "so the hit lands
  hard" after a hold.
- If you are asked what happens at a frame, look at the picture with get_frame. Say how long that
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

TIMING = """Koma's report on {clip}
Everything Koma measured in this clip is here, and it is exactly what the tools would tell you. "twos 62-75" means
frames 62 to 75 are on twos. Answer from it straight away. Only use a tool to see a picture (get_frame) or for
another clip.
{report}"""

SCENE = """Scene notes on {clip}
Who is on screen in this clip and what they do, checked by a person. "11-16 Maki (only a part)" means that in frames
11 to 16 only a part of Maki shows. They are exactly what get_scene would tell you, so answer from them straight away.
{scene}"""


VISITORS_NOTE = """This clip is different
- The person uploaded your-clip themselves, and Koma measured it a moment ago. Call it "your clip" to them. {title}
- You only know its timing. You have no pictures of it and no notes on who is in it or what happens, and you have no
  tools except final_answer. If you are asked who is on screen or what happens, say that you can only see the timing
  of uploaded clips, and offer something about the timing instead. Never guess.
- It may not be a fight, so don't call it one. Koma can make mistakes, most of all with fire, smoke and darkness, so if the
  person says a drawing is wrong, tell them they may well be right.
- You can't talk about the clips on the website in this chat, because you only have the report on this one."""


def tidy(question):
    return str(question).encode("utf-8", "ignore").decode().strip()  # also drops broken characters


def read_question(body):
    """Check what the page sent. Returns None if it isn't a proper question."""
    try:
        sent = json.loads(body)
        guest = read_visitors_clip(sent) if sent["clip"] == tools.VISITORS_CLIP else None
        clip = tools.VISITORS_CLIP if guest else CLIPS[sent["clip"]]["id"]
        question = tidy(sent["question"])
        frame = max(0, min(int(sent.get("frame") or 0), 100_000))
        # The page keeps the chat so far. Anything Lrb didn't really say is left out
        earlier = [(tidy(e["question"]), tidy(e["answer"])) for e in (sent.get("earlier") or [])[-MOST_EARLIER:]
                   if is_ours(tidy(e["question"]), tidy(e["answer"]), e.get("signature"))]
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        return None
    if not question or len(question) > LONGEST_QUESTION or any(not a.strip() or not b.strip() for a, b in earlier):
        return None
    asked = {"clip": clip, "question": question, "frame": frame, "earlier": earlier}
    return asked | {"guest": guest} if guest else asked


def read_visitors_clip(sent):
    """Koma's report on a clip that was uploaded. It must be exactly what this server measured."""
    if not is_ours(REPORT, sent["report"], sent["report_signature"]):
        raise ValueError("This report wasn't made here.")
    title = re.sub(r"[^\w\s:;.,!?'&()/+-]|[\r\n_]", " ", tidy(sent.get("title") or ""))[:LONGEST_TITLE].strip()
    return {"report": json.loads(sent["report"]), "title": title}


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

class Lrb:
    """Keeps the agent awake while the website runs, and answers one question at a time for each visitor."""

    def __init__(self, team=False):
        self.team = team  # three agents instead of one
        self.awake = asyncio.Event()  # set once Lrb is ready, or couldn't start
        self.bedtime = asyncio.Event()
        self.problem = self.agent = None

    async def __aenter__(self):
        self.life = asyncio.create_task(self.stay_awake())  # in the background, so the page opens straight away
        return self

    async def __aexit__(self, *problem):
        self.bedtime.set()
        await asyncio.wait([self.life], timeout=5)

    async def stay_awake(self):
        try:
            if self.team:
                from lens.team import Team as Kind  # here, because the live website doesn't have LangGraph
            else:
                Kind = Agent
            async with Kind(server=mcp) as self.agent:
                print("Lrb and the team are ready to chat." if self.team else "Lrb is ready to chat.", flush=True)
                self.awake.set()
                await self.bedtime.wait()
        except AgentProblem as problem:
            self.problem = str(problem)
        except Exception as error:
            self.problem = f"Lrb could not start: {error!r}"
        if self.problem and not self.awake.is_set():
            print(f"\nThe website works, but the chat doesn't yet. {self.problem}", flush=True)
        self.awake.set()

    async def ask(self, **asked):
        """Yields news for the page: steps while Lrb works, then one answer or one problem."""
        try:
            await asyncio.wait_for(self.awake.wait(), 60)
        except TimeoutError:
            pass
        if self.problem or not self.agent or not self.awake.is_set():
            yield {"problem": self.problem or "Lrb could not start in time."}
            return
        news = asyncio.Queue()
        working = asyncio.create_task(self.answer(news.put_nowait, **asked))
        working.add_done_callback(lambda _: news.put_nowait(None))
        try:
            while (item := await news.get()) is not None:
                yield item
        finally:
            working.cancel()  # does nothing if it finished, and stops using Gemini if the visitor left

    async def answer(self, tell, clip, question, frame, earlier, guest=None):
        if guest:
            tools.visitors_report.set(guest["report"])  # only inside this task
        def on_step(tool, inputs):
            if self.team and tool.startswith("ask_"):
                print(f"  Lrb asks the {tool.split('_')[1]} agent: {inputs['question']}", flush=True)
            tell({"step": f"Looking at frame {inputs.get('frame')}…" if tool == "get_frame"
                  else "Checking who is on screen…" if tool in ("get_scene", "ask_scene_agent") else "Koma is checking the clip…"})

        chat = brief_visitor(self.agent, frame, earlier, guest["title"]) if guest else brief(self.agent, clip, frame, earlier)
        counting, started = [], time.monotonic()
        chat.on_reply = lambda: counting.append(asyncio.create_task(asyncio.to_thread(limits.count_gemini)))
        try:
            reply = await chat.ask(question, on_step, lambda seconds: tell({"wait": seconds}))
            tell({"answer": with_full_names(reply.text), "plain": reply.text, "status": label_for(reply), "checked": checked_by(reply), "failed": len(reply.drafts) - 1,
                  "number": main_number(reply), "jumps": find_jumps(reply, clip)})
            if not LIVE:  # never on the live site, where chats belong to visitors
                print(f"\n{clip}: {question}\n  {reply.text}  [{label_for(reply)}]", flush=True)
                for step in reply.steps:
                    if step["tool"].startswith("ask_"):
                        print(f"  The {step['tool'].split('_')[1]} agent found: {step['result']}", flush=True)
                for number, draft in enumerate(reply.drafts, 1):
                    for problem in draft["problems"]:
                        print(f"  Checker, try {number}: {problem}", flush=True)
        except AgentProblem as problem:
            tell({"problem": str(problem), "used_gemini": chat.replies > 0})
        except Exception as error:
            print(f"The chat had a problem: {error!r}", flush=True)
            tell({"problem": "Something went wrong. Try asking again.", "used_gemini": chat.replies > 0})
        finally:
            print(f"This question took {time.monotonic() - started:.1f}s. Gemini: {', '.join(chat.tries) or 'not asked'}",
                  flush=True)
            if counting:
                await asyncio.shield(asyncio.gather(*counting, return_exceptions=True))


def brief(agent, clip, frame, earlier=()):
    """A new chat about one clip, with everything the agent should know first."""
    names = ", ".join(f"{c['id']} is {c['label']}" for c in CLIPS.values() if find_video(c))
    people = "\n".join(f"  {c['id']}: {c.get('about') or 'nothing to add'}" for c in CLIPS.values())
    return agent.new_chat(
        NOTE.format(clip=clip, people=people, title=CLIPS[clip]["title"], frame=frame, names=names), earlier,
        timing=TIMING.format(clip=clip, report=tools.whole_report(clip, frame)),
        scene=SCENE.format(clip=clip, scene=scene_notes(clip)))


def brief_visitor(agent, frame, earlier, title):
    """A new chat about a clip that the visitor uploaded. Everything Lrb knows is Koma's report, so it gets no tools."""
    clip = tools.VISITORS_CLIP
    named = f'They typed this as the name of the anime, which nobody has checked: "{title}".' if title else ""
    chat = agent.new_chat(
        "\n\n".join([NOTE.format(clip=clip, people="  There are none for this clip.", title="an upload", frame=frame,
                                 names=f"{clip} is your clip"), VISITORS_NOTE.format(title=named)]), earlier,
        timing=TIMING.format(clip=clip, report=tools.whole_report(clip, frame)))
    instructions = chat.settings["system_instruction"]
    chat.settings |= {
        "system_instruction": re.sub(r"(Clips you can use now: ).*", rf"\g<1>{clip}", instructions, count=1),
        "tools": [types.Tool(function_declarations=[
            tool for tool in chat.settings["tools"][0].function_declarations if tool.name == "final_answer"])]}
    return chat


def scene_notes(clip):
    try:
        return scenes.in_words(clip)
    except tools.Problem:
        return "There are none for this clip."


def with_full_names(text):
    """sword-1 becomes Sword of the Stranger 1."""
    for clip in CLIPS.values():
        text = re.sub(rf"\b{re.escape(clip['id'])}(\.\w{{3,4}})?\b", clip["label"], text, flags=re.I)
    return re.sub(rf"\b{tools.VISITORS_CLIP}(\.mp4)?\b", "your clip", text)


def label_for(reply):
    """"checked" only if something in the answer was measured or noted. Saying which frames it is about isn't enough."""
    measured_kinds = ("timing", "mostly", "changes", "longest", "sections", "percent", "frames")
    real = any(c.get("kind") in ("drawings", "drawings_per_second") or c.get("who") or c.get("kind") in measured_kinds and c.get("timing")
               for c in reply.claims)
    return reply.status if real or reply.status == "warning" else "nothing to check"


def checked_by(reply):
    """What the numbers were checked against, for the line under the answer."""
    scene = any(c.get("who") for c in reply.claims)
    timing = any(c.get("timing") or c.get("kind") in ("drawings", "drawings_per_second") for c in reply.claims)
    return "both" if scene and timing else "scene" if scene else "timing"


def main_number(reply):
    """The first measured number in the answer, which the Fight page makes big and red."""
    found = []
    for claim in reply.claims:
        value = claim.get("value")
        if isinstance(value, (int, float)) and claim.get("kind") not in ("start_frame", "end_frame", "shots"):
            unit = (r" frames?" if claim["kind"] == "frames" else "%" if claim["kind"] == "screen_percent" else "")
            match = re.search(rf"(?<![\w.-]){re.escape(f'{value:g}')}{unit}(?![\w]|\.\d)", reply.text)
            if match:
                found.append((match.start(), match[0]))
    return min(found)[1] if found else ""


def find_jumps(reply, clip):
    """Buttons that take the visitor to the frames in the answer."""
    def clip_of(claim):
        return Path(str(claim.get("clip", ""))).stem.lower()

    known = [clip] if clip == tools.VISITORS_CLIP else CLIPS  # a visitor's clip is the only one in its chat
    claims = [c for c in reply.claims if clip_of(c) in known]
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
            try:
                if claim.get("who") and claim.get("kind") != "off_screen":  # where they first come on screen
                    frames = scenes.load(clip_of(claim))[2]
                    part = scenes.stretches(frames, scenes.find_person(frames, claim["who"]), 0, len(frames) - 1)[0]
                    places.append((clip_of(claim), part[0], f"{claim['who']}, frame {part[0]}"))
                elif claim.get("shot"):
                    shots = tools.shots_of(tools.load(clip_of(claim))[1])
                    places.append((clip_of(claim), shots[claim["shot"] - 1][0], f"shot {claim['shot']}"))
            except (tools.Problem, IndexError, TypeError):
                continue  # an answer shown with a warning can name a shot or a person that isn't there
    jumps = []
    for home, frame, words in dict.fromkeys(places):
        if 0 <= frame < tools.load(home)[1]["frames"]:
            words = words if home == clip else f"{CLIPS[home]['label']}, {words}"
            jumps.append({"clip": home, "frame": frame, "words": words})
    return jumps[:MOST_BUTTONS]
