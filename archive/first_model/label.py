"""Label real clips by hand:  python label.py clips/fight.mp4

The window flips between two neighbouring frames. Press:
  N = new drawing     H = held drawing (even if the camera moves)
  C = cut to a different shot          S = skip, not sure
  B = go back one     Q = save and quit
"""
import csv
import sys
from pathlib import Path

import cv2

LABELS = Path("data/labels.csv")
KEYS = {"n": "new", "h": "held", "c": "cut", "s": "skip"}
MAX_FRAMES = 720  # about 30 seconds


def load_labels():
    if not LABELS.exists():
        return {}
    with LABELS.open(newline="", encoding="utf-8") as f:
        return {(r["clip"], int(r["frame"])): r["label"] for r in csv.DictReader(f)}


def save_labels(labels):
    with LABELS.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["clip", "frame", "label"])
        for (clip, frame), label in sorted(labels.items()):
            writer.writerow([clip, frame, label])


def read_frames(path, height=None):
    video = cv2.VideoCapture(str(path))
    fps = video.get(cv2.CAP_PROP_FPS)
    frames = []
    while len(frames) < MAX_FRAMES:
        ok, frame = video.read()
        if not ok:
            break
        if height:
            width = round(frame.shape[1] * height / frame.shape[0])
            frame = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
        frames.append(frame)
    video.release()
    if len(frames) < 2:
        sys.exit(f"Could not read a video from: {path}")
    return frames, fps


def ask(frames, i, text):
    # Flip between the two frames until a valid key is pressed
    window, show_second = "Lrb-Lens labeller", False
    while True:
        img = frames[i if show_second else i - 1].copy()
        cv2.rectangle(img, (0, 0), (img.shape[1], 34), (0, 0, 0), -1)
        side = "2nd" if show_second else "1st"
        cv2.putText(img, f"{side} | {text}", (8, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        cv2.imshow(window, img)
        key = cv2.waitKey(350)
        if key != -1:
            key = chr(key & 0xFF).lower()
            if key in KEYS or key in "bq":
                return key
        if cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1:
            return "q"
        show_second = not show_second


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    path = Path(sys.argv[1])
    if not path.exists():
        sys.exit(f"No file found at: {path}")
    frames, fps = read_frames(path, height=480)
    print(f"{path.name}: {len(frames)} frames at {fps:.2f} frames per second")
    if fps > 25:
        print("Note: most anime is 24 fps, so this file may contain extra repeated frames.")

    labels = load_labels()
    i = 1
    while i < len(frames) and (path.name, i) in labels:
        i += 1  # carry on from where you stopped
    while i < len(frames):
        key = ask(frames, i, f"{i}/{len(frames) - 1}  N new  H held  C cut  S skip  B back  Q quit")
        if key == "q":
            break
        if key == "b":
            i = max(1, i - 1)
            continue
        labels[(path.name, i)] = KEYS[key]
        save_labels(labels)
        while i < len(frames) and (path.name, i) in labels:
            i += 1  # jump to the next pair without an answer
    cv2.destroyAllWindows()

    mine = [v for (clip, _), v in labels.items() if clip == path.name]
    print("Labelled so far:", {name: mine.count(name) for name in KEYS.values()})


if __name__ == "__main__":
    main()
