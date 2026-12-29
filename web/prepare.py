"""Gets each video in web/videos ready for the website.

Koma measures it once, and the result is saved, so the website never needs Koma or PyTorch.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np

from lens import MODEL_FILE, scenes, tools
from lens.timing import analyze

HERE = Path(__file__).parent
VIDEOS, SITE = HERE / "videos", HERE / "site"
PLAYABLE = {"avc1", "h264", "vp09", "vp90", "vp80", "av01"}  # what browsers can play
SMALL = 2  # add one to this when the phone copies need making again
VERSION = 2  # add one to this when the saved files need making again


def find_video(clip):
    """The video named after the clip, such as jjk-1.mp4."""
    for ending in (".mp4", ".webm"):
        path = VIDEOS / (clip["id"] + ending)
        if path.exists():
            return path
    return None


def has_sound(path):
    """Every part of an .mp4 says what it holds, and "soun" is the word for sound."""
    file = path.read_bytes()
    return bool(re.search(rb"hdlr.{8}soun|A_OPUS|A_VORBIS", file, re.DOTALL))


def video_format(path):
    code = int(cv2.VideoCapture(str(path)).get(cv2.CAP_PROP_FOURCC))
    return "".join(chr(code >> 8 * i & 255) for i in range(4)).lower()


def read_pictures(path, report, wanted):
    """Read the chosen frames, and how bright each shot is so its manga version isn't too dark."""
    video = cv2.VideoCapture(str(path))
    step = (video.get(cv2.CAP_PROP_FPS) or report["fps"]) / report["fps"]
    places = {int((frame + 0.5) * step): frame for frame in wanted}
    ends = [int(start * step) for start in report["shot_starts"][1:]]
    pictures, samples = {}, [[] for _ in report["shot_starts"]]
    position = 0
    while True:
        ok, frame = video.read()
        if not ok:
            break
        if position in places:
            pictures[places[position]] = frame
        if position % 4 == 0:
            shot = sum(position >= end for end in ends)
            samples[shot].append(cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA))
        position += 1
    video.release()
    return pictures, [brightness(shot) for shot in samples]


def brightness(frames):
    if not frames:  # a shot too short to sample
        return {"bright": 0.8, "one_colour": 0}
    frames = np.array(frames)
    grey = np.percentile(frames @ [0.114, 0.587, 0.299], 98.5) / 255
    strong = np.percentile(frames.max(axis=3), 98.5) / 255
    # A scene lit in one colour, such as all red, looks nearly black in plain grey
    one_colour = float(np.clip((strong / max(grey, 0.01) - 1.2) / 0.6, 0, 1))
    bright = grey + (strong - grey) * 0.65 * one_colour
    return {"bright": round(float(max(bright, 0.08)), 3), "one_colour": round(one_colour, 3)}


def page_text(clip, ready):
    """The question and answer, if they were written for this exact video."""
    if ready["frames"] != clip["frames"]:
        return longest_hold(ready)
    return {key: clip[key] for key in ("question", "answer", "answer_frame", "short_answer")}


def longest_hold(ready):
    """A question and answer that are true for any clip."""
    starts = ready["drawings"]
    stays = np.diff(starts + [ready["frames"]])
    at = int(np.argmax(stays))
    return {"question": "Which drawing is held longest?",
            "answer": f"The one at frame {starts[at]}. It stays for {stays[at]} frames.",
            "short_answer": [f"The one at frame {starts[at]}. It stays for", f"{stays[at]} frames."],
            "answer_frame": int(starts[at])}


def prepare(clip):
    """Returns everything the page needs to show this clip, or None if there is no video yet."""
    path = find_video(clip)
    if path is None:
        return None
    if video_format(path) not in PLAYABLE:
        print(f"  {path.name}: browsers can't play this kind of video ({video_format(path)}). "
              "Save it as an H.264 .mp4 and try again.")
        return None

    folder = SITE / "clips" / clip["id"]
    saved = folder / "timing.json"
    file = path.stat()
    made_from = [VERSION, file.st_size, file.st_mtime_ns, MODEL_FILE.stat().st_mtime_ns]
    if saved.exists():
        kept = json.loads(saved.read_text(encoding="utf-8"))
        wanted = [min(frame, kept["frames"] - 1) for frame in clip["pictures"]]
        if kept["made_from"][:4] == made_from and kept["pictures"] == wanted:
            print(f"  {clip['label']}: ready")
            share_with_lrb(path, kept)
            make_small(path, kept, folder)
            return kept | page_text(clip, kept)

    print(f"  {clip['label']}: Koma is measuring it, about 10 to 40 seconds...", flush=True)
    report = analyze(path)
    if report["frames"] != clip["frames"]:
        print(f"    This video has {report['frames']} frames and the text in clips.json was written "
              f"for {clip['frames']}, so the page will use its longest hold instead.")
    wanted = [min(frame, report["frames"] - 1) for frame in clip["pictures"]]
    pictures, looks = read_pictures(path, report, wanted)

    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, folder / f"video{path.suffix}")
    for number, frame in enumerate(wanted, start=1):
        picture = pictures[frame]
        width = min(1280, picture.shape[1])
        height = round(picture.shape[0] * width / picture.shape[1])
        picture = cv2.resize(picture, (width, height), interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(folder / f"picture{number}.jpg"), picture, [cv2.IMWRITE_JPEG_QUALITY, 88])
    height, width = pictures[wanted[0]].shape[:2]
    ready = {"video": f"video{path.suffix}", "width": width, "height": height,
             "fps": report["fps"], "frames": report["frames"],
             "drawings": [0] + report["new_drawings"], "shots": report["shot_starts"],
             "pictures": wanted, "looks": looks, "notes": report["notes"], "made_from": made_from}
    saved.write_text(json.dumps(ready), encoding="utf-8")
    print(f"    {len(ready['drawings'])} drawings in {report['frames']} frames, "
          f"{len(ready['shots'])} shots")
    share_with_lrb(path, ready)
    make_small(path, ready, folder)
    return ready | page_text(clip, ready)


def who_is_there(path, ready):
    """The bars under the timing strip: how much screen time everyone with a name gets, and when."""
    try:
        frames = scenes.read_notes(path, ready["frames"])
    except tools.Problem:
        return []  # nobody has noted who is in this clip, so the page shows no bars
    last = ready["frames"] - 1
    times = [scenes.screen_time(ready, frames, who, 0, last) for who in scenes.names_in(frames)
             if who not in ("someone else", "unsure")]
    return [{key: time[key] for key in ("who", "percent", "on_screen")} for time in times]


def make_small(path, ready, folder):
    """Phones get a lighter copy of the video that still has more detail than their screen can show.

    Bigger screens get the original, untouched. The copy has exactly the same frames, and Koma always
    measures the original.
    """
    thumbnail = folder / "small.jpg"
    if not thumbnail.exists():
        picture = cv2.imread(str(folder / "picture1.jpg"))
        height = round(picture.shape[0] * 300 / picture.shape[1])
        cv2.imwrite(str(thumbnail), cv2.resize(picture, (300, height), interpolation=cv2.INTER_AREA),
                    [cv2.IMWRITE_JPEG_QUALITY, 80])
    original = folder / f"video{path.suffix}"
    if not original.exists() or original.stat().st_size != path.stat().st_size:
        shutil.copyfile(path, original)
    if ready.get("small") == SMALL and (folder / "phone.mp4").exists():
        return
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
    except ImportError:
        print("    Phones will load this slowly. To fix that: pip install imageio-ffmpeg")
        return
    print("    Making a lighter copy for phones...", flush=True)
    making = folder / "making.mp4"
    done = subprocess.run(
        [get_ffmpeg_exe(), "-y", "-i", str(path), "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1",
         "-vf", "scale=-2:'min(720,ih)':flags=lanczos", "-fps_mode", "passthrough",  # keep every frame once
         "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p",
         "-bf", "0", "-g", "12",  # makes jumping to a frame quick
         "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-movflags", "+faststart", str(making)],
        capture_output=True)
    if done.returncode or count_frames(making) != count_frames(path):
        making.unlink(missing_ok=True)
        print("    That didn't work, so phones will get the original.")
        return
    making.replace(folder / "phone.mp4")
    ready |= {"video": original.name, "small": SMALL, "phone": "phone.mp4"}
    (folder / "timing.json").write_text(json.dumps(ready), encoding="utf-8")
    before, after = path.stat().st_size / 1e6, (folder / "phone.mp4").stat().st_size / 1e6
    print(f"    {before:.1f} MB original, {after:.1f} MB for phones")


def count_frames(path):
    video, frames = cv2.VideoCapture(str(path)), 0
    while video.grab():
        frames += 1
    return frames


def share_with_lrb(path, ready):
    """Save Koma's results where Lrb looks for them, so the chat never has to measure a clip again."""
    if tools.read_saved(path) is None:
        tools.save(path, {"clip": path.name, "fps": ready["fps"], "frames": ready["frames"],
                          "new_drawings": ready["drawings"][1:], "shot_starts": ready["shots"],
                          "notes": ready.get("notes", [])})


def prepare_all():
    if not MODEL_FILE.exists():
        raise SystemExit("Koma is missing. Run this from the lrb-lens folder, "
                         f"where {MODEL_FILE.as_posix()} is.")
    print("Getting the clips ready:")
    page_clips = []
    for clip in json.loads((HERE / "clips.json").read_text(encoding="utf-8")):
        ready = prepare(clip)
        if ready is None:
            print(f"  {clip['label']}: not added yet (web/videos/{clip['id']}.mp4)")
            ready = {}
        about = {key: clip[key] for key in ("id", "label", "title", "japanese", "volume", "ask")}
        if ready:
            about["sound"] = has_sound(find_video(clip))
            about["cast"] = who_is_there(find_video(clip), ready)
        page_clips.append(about | {key: ready[key] for key in ready if key != "made_from"})
    (SITE / "clips").mkdir(exist_ok=True)
    (SITE / "clips" / "clips.json").write_text(
        json.dumps(page_clips, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    prepare_all()
