"""Reads frames from a video file, at the 24 frames per second that anime is made in."""
import sys

import cv2

MAX_FRAMES = 720      # about 30 seconds, for labelling and training
MAX_SECONDS = 120     # the most we analyze in one go


def shrink(frame, height):
    width = round(frame.shape[1] * height / frame.shape[0])
    return cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)


class Clip:
    """A video you can loop over frame by frame, without loading it all into memory."""

    def __init__(self, path, height=480, most=None):
        self.path, self.height = path, height
        video = cv2.VideoCapture(str(path))
        self.source_fps = video.get(cv2.CAP_PROP_FPS) or 24.0
        self.total = int(video.get(cv2.CAP_PROP_FRAME_COUNT))
        video.release()
        # 30 and 60 fps copies repeat frames, so go back to the original 24
        self.repeats = self.source_fps > 26
        self.fps = 24 * self.source_fps / round(self.source_fps) if self.repeats else self.source_fps
        self.most = most or round(MAX_SECONDS * self.fps)
        self.notes = []

    def __iter__(self):
        step = self.source_fps / self.fps
        video = cv2.VideoCapture(str(self.path))
        given = position = same = 0
        before = None
        while given < self.most:
            ok, frame = video.read()
            if not ok:
                break
            if self.repeats:
                tiny = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
                same += before is not None and cv2.absdiff(tiny, before).max() <= 6
                before = tiny
            if position == int((given + 0.5) * step):
                yield shrink(frame, self.height)
                given += 1
            position += 1
        video.release()
        self.finish(position, same)

    def finish(self, position, same):
        self.notes = []
        if self.repeats:
            self.notes.append(f"This file runs at {self.source_fps:.0f} fps, so it was read as 24 fps.")
            # A real copy of a 24 fps scene must contain at least this many repeats
            if same < 0.5 * position * (1 - self.fps / self.source_fps):
                self.notes.append("It looks smoothed (extra frames were invented), so the timing may be wrong.")
        if self.total > position + 2:
            self.notes.append(f"Only the first {position / self.source_fps:.0f} of "
                              f"{self.total / self.source_fps:.0f} seconds were analyzed.")


def read_frames(path, height=480):
    clip = Clip(path, height, MAX_FRAMES)
    frames = list(clip)
    if len(frames) < 2:
        sys.exit(f"Could not read a video from: {path}")
    return frames, clip.fps
