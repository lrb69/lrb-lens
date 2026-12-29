"""The things an AI can ask Lrb-Lens to do. Every answer comes from measurements."""
import json
import threading
from contextvars import ContextVar
from pathlib import Path

import cv2

from lens import MODEL_FILE
from lens.timing import analyze, find_sections
from lens.video import Clip

CLIPS = Path("clips")  # the website uses its own folder of videos
SAVED = Path("results/saved")
REPORTS = None  # a folder of finished reports, for the live website, which has no PyTorch to make them
CODE_VERSION = 2  # raise this when the analysis changes, so old saved results are redone
TIMINGS = ["ones", "twos", "threes", "fours", "hold"]
one_at_a_time = threading.Lock()

# A visitor's own clip. While its report is set, it is the only clip there is, and only for the question being
# answered right now, so two visitors can never see each other's
VISITORS_CLIP = "your-clip"
visitors_report = ContextVar("visitors_report", default=None)


class Problem(Exception):
    """Something the person or the AI can fix, such as a wrong clip name."""


def clip_files():
    if visitors_report.get():
        return [Path(f"{VISITORS_CLIP}.mp4")]  # only a name, because the clip itself is already deleted
    return sorted(p for p in CLIPS.glob("*") if p.suffix.lower() in (".mp4", ".mkv", ".mov", ".webm"))


def list_clips():
    return {"clips": [p.name for p in clip_files()]}


def find_clip(name):
    clips = clip_files()
    for path in clips:
        if name.strip().lower() in (path.name.lower(), path.stem.lower()):
            return path
    raise Problem(f"There is no clip called '{name}'. Clips you can use: "
                  + (", ".join(p.name for p in clips) or "none, the clips folder is empty"))


def version_of(path):
    """Changes if the clip, the model or the code has changed, which means analyzing again."""
    model_time = MODEL_FILE.stat().st_mtime_ns if MODEL_FILE.exists() else 0
    return [path.stat().st_size, path.stat().st_mtime_ns, model_time, CODE_VERSION]


def read_saved(path):
    """The saved analysis of a clip, or None if there isn't one that is still right."""
    if REPORTS:
        return json.loads((REPORTS / f"{path.stem}.json").read_text(encoding="utf-8"))
    try:
        kept = json.loads((SAVED / f"{path.name}.json").read_text(encoding="utf-8"))
        return kept["report"] if kept["version"] == version_of(path) else None
    except (OSError, ValueError, KeyError):
        return None  # missing or damaged, so analyze again


def save(path, report):
    SAVED.mkdir(parents=True, exist_ok=True)
    (SAVED / f"{path.name}.json").write_text(
        json.dumps({"version": version_of(path), "report": report}), encoding="utf-8")


def load(name):
    """The full analysis of a clip. It is saved, so asking again is instant."""
    path = find_clip(name)
    if visitors_report.get():
        return path, visitors_report.get()
    with one_at_a_time:
        report = read_saved(path)
        if report is None:
            try:
                report = analyze(path)
            except SystemExit as error:
                raise Problem(str(error)) from error
            save(path, report)
    return path, report


def describe(report, start, end):
    """The timing of the frames from start to end, counting both."""
    frames = end - start + 1
    new = [f in set(report["new_drawings"]) for f in range(start + 1, end + 1)]
    sections = find_sections(new, frames)
    for s in sections:
        s["start_frame"] += start
        s["end_frame"] += start
    drawings = sum(s["drawings"] for s in sections)
    share = {t: sum(s["end_frame"] - s["start_frame"] + 1 for s in sections if s["timing"] == t) for t in TIMINGS}
    return {
        "start_frame": start, "end_frame": end, "frames": frames,
        "start_second": round(start / report["fps"], 2), "seconds": round(frames / report["fps"], 2),
        "drawings": drawings, "drawings_per_second": round(drawings / frames * report["fps"], 1),
        "percent_of_frames": {t: round(n / frames * 100) for t, n in share.items() if n},
    }, sections


def shots_of(report):
    starts = report["shot_starts"] + [report["frames"]]
    return [(a, b - 1) for a, b in zip(starts, starts[1:])]


def pick_shot(name, number):
    path, report = load(name)
    shots = shots_of(report)
    if not 1 <= number <= len(shots):
        raise Problem(f"{path.name} has {len(shots)} shot(s), so shot must be from 1 to {len(shots)}.")
    summary, sections = describe(report, *shots[number - 1])
    return {"clip": path.name, "shot": number, **summary}, sections


def analyze_clip(clip):
    path, report = load(clip)
    summary, _ = describe(report, 0, report["frames"] - 1)
    shots = [{"shot": i + 1, **describe(report, a, b)[0]} for i, (a, b) in enumerate(shots_of(report))]
    return {"clip": path.name, "fps": report["fps"], **summary, "shots": shots, "notes": report["notes"]}


def get_shot(clip, shot):
    summary, sections = pick_shot(clip, shot)
    return {**summary, "sections": sections}


def find_moments(clip, timing, min_frames=1):
    words = {"1": "ones", "one": "ones", "2": "twos", "two": "twos", "3": "threes", "three": "threes",
             "4": "fours", "four": "fours", "holds": "hold", "held": "hold",
             "1s": "ones", "2s": "twos", "3s": "threes", "4s": "fours"}
    wanted = timing.strip().lower().removeprefix("on ")
    wanted = words.get(wanted, wanted)
    if wanted not in TIMINGS:
        raise Problem(f"'{timing}' is not a timing. Use one of: {', '.join(TIMINGS)}.")
    path, report = load(clip)
    moments = []
    for number, (a, b) in enumerate(shots_of(report), 1):
        for s in describe(report, a, b)[1]:
            length = s["end_frame"] - s["start_frame"] + 1
            if s["timing"] == wanted and length >= min_frames:
                moments.append({"shot": number, "start_frame": s["start_frame"], "end_frame": s["end_frame"],
                                "start_second": round(s["start_frame"] / report["fps"], 2),
                                "frames": length, "drawings": s["drawings"]})
    moments.sort(key=lambda m: -m["frames"])
    return {"clip": path.name, "timing": wanted, "found": len(moments), "longest_first": moments[:10]}


def whole_report(clip, frame):
    """Everything Koma measured in a clip, as short text. The website gives it to Lrb together with the question,
    so Lrb can often answer straight away instead of asking for it first."""
    path, report = load(clip)
    last = report["frames"] - 1

    def sum_up(part):
        share = ", ".join(f"{n}% {timing}" for timing, n in part["percent_of_frames"].items())
        return (f"frames {part['start_frame']} to {part['end_frame']} ({part['frames']} frames), {part['drawings']} "
                f"drawings, {part['drawings_per_second']} drawings per second, {share}")

    lines = [f"Whole clip, at {report['fps']} frames per second: {sum_up(describe(report, 0, last)[0])}"]
    for number, (a, b) in enumerate(shots_of(report), 1):
        summary, sections = describe(report, a, b)
        parts = "; ".join(f"{s['timing']} {s['start_frame']}-{s['end_frame']}" for s in sections)
        lines.append(f"Shot {number}: {sum_up(summary)}. In order: {parts}")
    starts = [0] + report["new_drawings"] + [last + 1]
    frame = min(frame, last)
    now = sum(s <= frame for s in starts)
    lines.append(f"The drawing on frame {frame} stays from frame {starts[now - 1]} to {starts[now] - 1}, which is "
                 f"{starts[now] - starts[now - 1]} frame(s).")
    return "\n".join(lines + [f"Note: {note}" for note in report["notes"]])


def compare_shots(clip, shot_a, shot_b, other_clip=""):
    a, b = pick_shot(clip, shot_a)[0], pick_shot(other_clip or clip, shot_b)[0]
    difference = round(a["drawings_per_second"] - b["drawings_per_second"], 1)
    busier = "neither" if difference == 0 else "a" if difference > 0 else "b"
    return {"a": a, "b": b, "more_drawings_per_second": busier, "difference_per_second": abs(difference)}


def get_frame(clip, frame):
    """A picture of one frame, with a line saying which drawing it belongs to."""
    path, report = load(clip)
    last = report["frames"] - 1
    if not 0 <= frame <= last:
        raise Problem(f"{path.name} has frames 0 to {last}.")
    for number, picture in enumerate(Clip(path, most=frame + 1)):
        if number == frame:
            break
    starts = [0] + report["new_drawings"] + [last + 1]
    drawing = sum(s <= frame for s in starts)
    shot = sum(s <= frame for s in report["shot_starts"])
    words = (f"Frame {frame} of {path.name}, at {frame / report['fps']:.2f} seconds, in shot {shot}. "
             f"It shows drawing {drawing}, which is on screen from frame {starts[drawing - 1]} "
             f"to {starts[drawing] - 1}.")
    return cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes(), words
