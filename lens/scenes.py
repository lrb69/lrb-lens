"""Who is on screen, when, and what they are doing.

Gemini looked at every drawing first and Rushil corrected it (see the scenes folder), so this is only known for a
few clips. It has nothing to do with Koma, which measures timing.
"""
import json
from pathlib import Path

from lens import tools

CHECKED = Path(__file__).resolve().parent.parent / "scenes" / "checked"


def load(name):
    """The clip, its timing report, and who is in each frame."""
    path, report = tools.load(name)
    return path, report, read_notes(path, report["frames"])


def read_notes(path, count):
    """Who is in each frame of a clip, as {name: {seen, doing, expression}}."""
    file = CHECKED / f"{path.stem}.json"
    if not file.exists():
        raise tools.Problem(f"Nobody has noted who is on screen in {path.name}, so only its timing is known.")
    shots = json.loads(file.read_text(encoding="utf-8"))["shots"].values()
    frames = {}
    for drawing in (d for shot in shots if shot["checked"] for d in shot["drawings"]):
        people = {p["who"]: {k: p[k] for k in ("seen", "doing", "expression")} for p in drawing["people"]}
        frames.update(dict.fromkeys(range(drawing["start_frame"], drawing["end_frame"] + 1), people))
    if sorted(frames) != list(range(count)):
        raise tools.Problem(f"The notes on who is on screen in {path.name} are not finished or don't fit this video.")
    return [frames[f] for f in range(count)]


def names_in(frames):
    """Everyone in the clip, starting with whoever is on screen the longest."""
    names = dict.fromkeys(name for people in frames for name in people)
    return sorted(names, key=lambda name: -sum(name in people for people in frames))


def find_person(frames, who):
    """The name as it is written in the notes, so 'maki', 'Luo Lang' and 'the Gorilla' work too."""
    def plain(name):
        return str(name).lower().replace("-", " ").strip().removeprefix("the ")

    names = names_in(frames)
    for name in names:
        if plain(name) == plain(who):
            return name
    raise tools.Problem(f"There is nobody called '{who}' in the notes on this clip. It has: {', '.join(names)}.")


def stretches(frames, who, start, end):
    """The parts where someone stays on screen, as [first frame, last frame]."""
    parts = []
    for f in range(start, end + 1):
        if who in frames[f]:
            if parts and parts[-1][1] == f - 1:
                parts[-1][1] = f
            else:
                parts.append([f, f])
    return parts


def screen_time(report, frames, who, start, end):
    """How long someone is on screen between two frames, counting both."""
    count, total = sum(who in frames[f] for f in range(start, end + 1)), end - start + 1
    return {"who": who, "frames_on_screen": count, "out_of_frames": total, "percent": round(count / total * 100),
            "seconds": round(count / report["fps"], 2), "on_screen": stretches(frames, who, start, end)}


def moments(frames, start, end):
    """What everyone does, joining the frames where nothing about them changes."""
    found = []
    for who in names_in(frames[start:end + 1]):
        for f in range(start, end + 1):
            now, last = frames[f].get(who), found[-1] if found else None
            if now and last and last["who"] == who and last["end_frame"] == f - 1 and all(
                    last[k] == now[k] for k in now):
                last["end_frame"] = f
            elif now:
                found.append({"who": who, "start_frame": f, "end_frame": f, **now})
    return sorted(found, key=lambda m: m["start_frame"])


def get_scene(clip, shot=0):
    """Screen time and actions in a whole clip, or in one shot."""
    path, report, frames = load(clip)
    shots = tools.shots_of(report)
    if not 0 <= shot <= len(shots):
        raise tools.Problem(f"{path.name} has {len(shots)} shot(s), so shot must be from 1 to {len(shots)}.")
    start, end = shots[shot - 1] if shot else (0, report["frames"] - 1)
    return {"clip": path.name, **({"shot": shot} if shot else {}), "start_frame": start, "end_frame": end,
            "screen_time": [screen_time(report, frames, who, start, end) for who in names_in(frames[start:end + 1])],
            "moments": moments(frames, start, end)}


def in_words(clip):
    """The same as short text. The website gives it to Lrb together with the question."""
    _, report, frames = load(clip)
    lines = []

    def say(where, start, end):
        for who in names_in(frames[start:end + 1]):
            t = screen_time(report, frames, who, start, end)
            parts = ", ".join(f"{a}-{b}" for a, b in t["on_screen"])
            lines.append(f"{where}, {who}: on screen for {t['frames_on_screen']} of {t['out_of_frames']} frames, "
                         f"{t['percent']}%, {t['seconds']} seconds. Frames {parts}")

    say("Whole clip", 0, report["frames"] - 1)
    for number, (start, end) in enumerate(tools.shots_of(report), 1):
        if len(tools.shots_of(report)) > 1:
            say(f"Shot {number}", start, end)
        lines.append(f"Shot {number}, what they do: " + ("; ".join(
            f"{m['start_frame']}-{m['end_frame']} {m['who']} ({m['seen']}) {m['doing']}"
            + ("" if m["expression"] == "not visible" else f", looks {m['expression']}")
            for m in moments(frames, start, end)) or "nobody is on screen"))
    return "\n".join(lines)
