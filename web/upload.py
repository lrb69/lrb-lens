"""Lets a visitor see how their own clip is timed.

The clip is written to a temporary file, Koma measures it, and the file is deleted straight away, even if
something goes wrong. Nothing about it is kept, and Gemini never sees it. If
the visitor asks Lrb about it, Lrb gets only the timing. The page plays the visitor's own copy.
"""
import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "protocol_whitelist;file")  # a video can't open web addresses

import cv2
import numpy as np

from lens import light, lines, measure, tools
from lens.shots import colours, find_cuts
from lens.video import Clip
from web.prepare import brightness

BIGGEST = 20_000_000  # bytes
STRAIGHT = 4_000_000  # bigger clips go through web/storage.py on the live site, because Vercel stops them at 4.5 MB
LONGEST = 10         # seconds
SHORTEST = 12        # frames. Koma looks at a few neighbours of every frame
MOST_TIME = 200      # seconds of work, well inside the 300 that Vercel allows
REPORT = "clip report"  # signed together with every report
one_at_a_time = threading.Semaphore(2)

WRONG_KIND = "That file isn't an .mp4 or .webm video. Save it as an .mp4 and try again."
CANT_READ = "I couldn't read that video. Save it as an H.264 .mp4 and try again."


class Refused(Exception):
    """The visitor can fix this, so they are told exactly what it says."""


class Stopped(Exception):
    """The visitor left, so there is no reason to finish."""


def kind_of(start):
    """What a file really is, from its first bytes. Its name could say anything."""
    if start[4:8] == b"ftyp":
        return ".mp4"
    if start[:4] == b"\x1a\x45\xdf\xa3":
        return ".webm"
    return None


def check(path):
    """Look at the size and length before doing any real work."""
    video = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        if not video.isOpened():
            raise Refused(CANT_READ)
        fps, frames = video.get(cv2.CAP_PROP_FPS), video.get(cv2.CAP_PROP_FRAME_COUNT)
        width, height = (int(video.get(side)) for side in (cv2.CAP_PROP_FRAME_WIDTH, cv2.CAP_PROP_FRAME_HEIGHT))
    finally:
        video.release()
    if not 10 <= fps <= 61:
        raise Refused("That video's frame rate is unusual. Koma reads 24, 25, 30 and 60 frames a second.")
    if frames / fps > LONGEST + 0.5:
        raise Refused(f"That clip is {frames / fps:.0f} seconds long. The most is {LONGEST} seconds.")
    if not (120 <= height <= 2160 and 120 <= width <= 3840 and 0.4 < width / height < 4):
        raise Refused("That video's size is unusual. Try one between 240p and 4K.")


def look_through(path, fire, tell, stop):
    """Every measurement for the clip, keeping only two frames in memory at a time."""
    clip = Clip(path, most=round((LONGEST + 0.5) * 26))
    expected = max(1, min(clip.total / clip.source_fps * clip.fps, clip.most))
    measured, looks, samples = [], [], []
    before = before_lines = None
    until = time.monotonic() + MOST_TIME
    for number, frame in enumerate(clip):
        if stop.is_set() or time.monotonic() > until:
            raise Stopped
        looks.append(colours(frame))
        if number % 4 == 0:
            samples.append(cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA))
        now, now_lines = measure.prepare(frame), lines.prepare(frame) if fire else None
        if before is not None:
            row = measure.compare(before, now)
            measured.append(row + lines.compare(before_lines, now_lines) if fire else row)
        before, before_lines = now, now_lines
        if number % 6 == 0:
            tell(min(99, round(number / expected * 100)))
    if len(looks) < SHORTEST:
        raise Refused("That clip is too short, or I couldn't read it. Try one between 1 and 10 seconds.")
    return clip, np.array(measured, np.float32), looks, samples


def measure_upload(data, fire, tell, stop):
    """Koma's answer for one uploaded clip, in the same shape the page uses for its own clips."""
    kind = kind_of(data[:16])
    if kind is None:
        raise Refused(WRONG_KIND)
    handle, name = tempfile.mkstemp(suffix=kind, prefix="visitor-")  # a random name, never the visitor's
    path = Path(name)
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
        check(path)
        with one_at_a_time:
            clip, measured, looks, samples = look_through(path, fire, tell, stop)
    except cv2.error:
        raise Refused(CANT_READ) from None
    finally:
        path.unlink(missing_ok=True)

    new = light.decide(measured, fire)
    cuts = find_cuts(looks)
    new[[cut - 1 for cut in cuts]] = True  # a new shot always starts with a new drawing
    shots = [0] + cuts
    ends = cuts + [len(looks)]
    bright = [brightness(samples[-(-start // 4):-(-end // 4)]) for start, end in zip(shots, ends)]
    drawings = [i + 1 for i, yes in enumerate(new) if yes]
    # What Lrb needs to answer questions. The page keeps it, because the server keeps nothing
    report = json.dumps({"clip": f"{tools.VISITORS_CLIP}.mp4", "fps": round(clip.fps, 3), "frames": len(looks),
                         "new_drawings": drawings, "shot_starts": shots, "notes": clip.notes})
    return {"fps": clip.fps, "frames": len(looks), "drawings": [0] + drawings, "shots": shots, "looks": bright,
            "notes": clip.notes, "report": report}


def is_video(content_type):
    return re.fullmatch(r"video/(mp4|webm)", content_type.split(";")[0].strip().lower()) is not None
