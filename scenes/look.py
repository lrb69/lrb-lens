"""Asks Gemini who is in each drawing of a clip, what they are doing and their expression:

  python -m scenes.look jjk-1            the stronger model, Gemini 3.8 Flash (about 20 free requests a day)
  python -m scenes.look jjk-1 --lite     the fast model that Lrb chats with

It sends one request for each shot, so Gemini can use a clear drawing to recognise someone in a blurry one,
and never mixes two shots. It saves after every shot. Run it again to carry on where it stopped.
"""
import json
import sys
import time
from pathlib import Path

import cv2
import httpx2
from google import genai
from google.genai import errors, types

from lens import tools
from lens.agent import AgentProblem, explain, read_key
from lens.video import Clip

HERE = Path(__file__).parent
FOUND = HERE / "found"  # what Gemini said, before anyone has checked it
STRONG, LITE = "gemini-3.8-flash", "gemini-3.5-flash-lite"
WAIT = 15        # seconds between requests, because the strong model allows 5 a minute
TRIES = 3        # for each shot, because every try uses up one of the day's requests
HEIGHT = 576     # how tall the pictures are that Gemini gets
NOBODY_LISTED = ["someone else", "unsure"]
SEEN = ["clearly", "from behind", "only a part"]

QUESTION = """These are all the drawings of one shot from an animated clip, in order. The line before each picture gives
its frame number.

For every drawing, list each person you can see in it, one entry for each name.

Who it can be
{cast}
- someone else: a person who is none of the above
- unsure: a person, but you cannot tell who
Use these names exactly. If a name stands for a group, give one entry for the whole group.

How to decide
- Use the whole shot. If a person is blurry, turned away or partly out of the picture in one drawing, look at the
  drawings before and after it to see who it is.
- The other drawings only tell you who someone is, never that they are there. If a person is hidden behind something
  or has left the picture, leave them out of that drawing, even if they are in the drawings on both sides of it.
- Go by what you can see, not by what you know about the story. If the shot never shows enough, say unsure.
- seen: "clearly" if the face or most of the body can be recognised, "from behind" if they are turned away, and
  "only a part" if there is only a hand, an arm, a blur or something similar.
- doing: what they are doing at that moment, in 2 to 6 words. The drawings around it show how they move.
- expression: only from this drawing, in 1 to 3 words. Write "not visible" unless you can see the eyes or the mouth
  well enough to tell. That includes anyone turned away, blurred or tiny. A plain face is "neutral". Never copy an
  expression from another drawing or guess it from what is happening.
- If a drawing has nobody in it, give it an empty list of people.
- Return every drawing exactly once: {frames}."""


def answer_form(names):
    person = {"type": "object", "required": ["who", "seen", "doing", "expression"], "properties": {
        "who": {"type": "string", "enum": [*names, *NOBODY_LISTED]}, "seen": {"type": "string", "enum": SEEN},
        "doing": {"type": "string"}, "expression": {"type": "string"}}}
    return {"type": "array", "items": {"type": "object", "required": ["frame", "people"], "properties": {
        "frame": {"type": "integer"}, "people": {"type": "array", "items": person}}}}


def drawings_in(report):
    """For each shot, its drawings as (first frame, last frame)."""
    starts = sorted({0, *report["new_drawings"], *report["shot_starts"]})
    spans = list(zip(starts, [s - 1 for s in starts[1:]] + [report["frames"] - 1]))
    edges = [*report["shot_starts"], report["frames"]]
    return [[span for span in spans if a <= span[0] < b] for a, b in zip(edges, edges[1:])]


def tidy(answer, spans, names):
    """Gemini's answer for one shot, or a sentence saying what is wrong with it."""
    wanted = [first for first, _ in spans]
    try:
        given = {int(one["frame"]): one["people"] for one in answer}
        if sorted(given) != wanted or len(answer) != len(wanted):
            return f"It described {len(answer)} drawings, but the shot has {len(wanted)}."
        for people in given.values():
            for person in people:
                if person["who"] not in [*names, *NOBODY_LISTED] or person["seen"] not in SEEN:
                    return f"It used a name that isn't on the list: {person['who']}."
        # One entry for each name, even if Gemini gave a group several. The first is the one it noticed most
        return [{"start_frame": first, "end_frame": last,
                 "people": list({p["who"]: p for p in reversed(given[first])}.values())[::-1]} for first, last in spans]
    except (KeyError, TypeError, ValueError):
        return "Its answer was not in the right form."


def ask(gemini, model, pictures, spans, cast):
    names = list(cast)
    people = "\n".join(f"- {name}: {looks}" for name, looks in cast.items())
    parts = [types.Part(text=QUESTION.format(cast=people, frames=", ".join(str(first) for first, _ in spans)))]
    for first, _ in spans:
        parts += [types.Part(text=f"Frame {first}:"),
                  types.Part(inline_data=types.Blob(mime_type="image/jpeg", data=pictures[first]))]
    config = types.GenerateContentConfig(
        response_mime_type="application/json", response_json_schema=answer_form(names),
        thinking_config=types.ThinkingConfig(thinking_level="medium"))
    for attempt in range(1, TRIES + 1):
        started = time.monotonic()
        try:
            reply = gemini.models.generate_content(
                model=model, contents=[types.Content(role="user", parts=parts)], config=config)
            result = tidy(json.loads(reply.text or "null"), spans, names)
            if isinstance(result, list):
                return result, time.monotonic() - started
            problem = result
        except errors.APIError as error:
            if error.code == 429 and "PerDay" in str(error.details):
                raise AgentProblem(f"{model} has no free requests left today. They come back at about 1:30 pm. "
                                   "Everything so far is saved, so run this again then.") from error
            if error.code != 429 and error.code < 500:
                raise AgentProblem(explain(error)) from error
            problem = "The model is busy." if error.code != 429 else "Too many requests in one minute."
        except json.JSONDecodeError:
            problem = "Its answer was not in the right form."
        except (httpx2.HTTPError, OSError) as error:
            raise AgentProblem("Could not reach Gemini. Check your internet connection.") from error
        if attempt < TRIES:
            print(f"    {problem} Trying again in 30 seconds.", flush=True)
            time.sleep(30)
    raise AgentProblem(f"This shot didn't work after {TRIES} tries. {problem} The other shots are saved, "
                       "so run this again later.")


def in_words(frames):
    """[3, 4, 5, 9] becomes 3-5, 9."""
    parts = []
    for frame in sorted(frames):
        if parts and frame == parts[-1][1] + 1:
            parts[-1][1] = frame
        else:
            parts.append([frame, frame])
    return ", ".join(f"{a}-{b}" if a != b else str(a) for a, b in parts)


def show(shots, total):
    """Who is on screen, for how long, and what they do."""
    everyone = {}
    for drawing in (d for shot in shots for d in shot):
        for person in drawing["people"]:
            mine = everyone.setdefault(person["who"], {seen: set() for seen in SEEN})
            mine[person["seen"]].update(range(drawing["start_frame"], drawing["end_frame"] + 1))
    for name, seen in everyone.items():
        frames = set().union(*seen.values())
        print(f"\n{name}: {len(frames)} of {total} frames ({len(frames) / total:.0%}): {in_words(frames)}")
        for how, some in seen.items():
            if some:
                print(f"    {how}: {in_words(some)}")
    print("\nDrawing by drawing")
    for drawing in (d for shot in shots for d in shot):
        people = "; ".join(f"{p['who']} ({p['seen']}), {p['doing']}, {p['expression']}" for p in drawing["people"])
        print(f"  {drawing['start_frame']}-{drawing['end_frame']}: {people or 'nobody'}")


def main():
    words = [word for word in sys.argv[1:] if not word.startswith("--")]
    model = LITE if "--lite" in sys.argv else STRONG
    casts = json.loads((HERE / "cast.json").read_text(encoding="utf-8"))
    if len(words) != 1 or words[0] not in casts:
        sys.exit(f"{__doc__}\nClips in cast.json: {', '.join(casts)}")
    clip, cast = words[0], casts[words[0]]
    tools.CLIPS = Path("web/videos")
    path, report = tools.load(clip)
    shots = drawings_in(report)

    save = FOUND / f"{clip}-{'lite' if model == LITE else 'strong'}.json"
    # Starts again if the question, the cast list or Koma's drawings have changed, because old answers may not fit
    made_from = {"model": model, "question": QUESTION, "cast": cast, "drawings": [[list(span) for span in shot] for shot in shots]}
    kept = json.loads(save.read_text(encoding="utf-8")) if save.exists() else {}
    done = kept["shots"] if kept.get("made_from") == made_from else {}

    print(f"{clip}: {sum(map(len, shots))} drawings in {len(shots)} shots, looked at by {model}")
    todo = [n for n in range(1, len(shots) + 1) if str(n) not in done]
    if todo:
        wanted = {first for n in todo for first, _ in shots[n - 1]}
        pictures = {number: cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()
                    for number, frame in enumerate(Clip(path, height=HEIGHT)) if number in wanted}
        gemini = genai.Client(api_key=read_key())
        for n in todo:
            if n != todo[0]:
                time.sleep(WAIT)
            spans = shots[n - 1]
            print(f"  Shot {n}, {len(spans)} drawings...", flush=True)
            done[str(n)], seconds = ask(gemini, model, pictures, spans, cast)
            FOUND.mkdir(exist_ok=True)
            save.write_text(json.dumps({"made_from": made_from, "shots": done}, indent=1, ensure_ascii=False),
                            encoding="utf-8")
            print(f"    done in {seconds:.0f}s", flush=True)
    show([done[str(n)] for n in range(1, len(shots) + 1)], report["frames"])
    print(f"\nSaved in {save}. Nobody has checked it yet.")


if __name__ == "__main__":
    try:
        main()
    except (AgentProblem, tools.Problem) as problem:
        sys.exit(f"\n{problem}")
    except KeyboardInterrupt:
        sys.exit("\nStopped. The finished shots are saved.")
