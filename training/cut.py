"""Cut a short clip out of a longer video:
  python -m training.cut film.webm 420 12 clips/fight1.mp4
  (input file, start in seconds, length in seconds, new file)
"""
import sys
from pathlib import Path

import cv2


def main():
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    source, target = Path(sys.argv[1]), Path(sys.argv[4])
    start, length = float(sys.argv[2]), float(sys.argv[3])
    if not source.exists():
        sys.exit(f"No file found at: {source}")

    video = cv2.VideoCapture(str(source))
    fps = video.get(cv2.CAP_PROP_FPS)
    # Read forward one frame at a time: slower than jumping, but exact
    for _ in range(round(start * fps)):
        if not video.grab():
            sys.exit("The start time is after the end of the video.")

    target.parent.mkdir(parents=True, exist_ok=True)
    writer, count = None, 0
    while count < round(length * fps):
        ok, frame = video.read()
        if not ok:
            break
        if writer is None:
            height, width = frame.shape[:2]
            writer = cv2.VideoWriter(str(target), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
        writer.write(frame)
        count += 1
    if writer is None:
        sys.exit("No frames were found at that time.")
    writer.release()
    print(f"Saved {target}: {count} frames, {count / fps:.1f} seconds, {fps:.2f} fps")


if __name__ == "__main__":
    main()
