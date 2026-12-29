"""Makes the live folder, which is everything the live website needs and nothing else:

  python -m web.build
  cd live
  vercel deploy --prod

PyTorch stays behind. Koma measures our own clips here, and only the results are published. A light copy of
Koma goes along, without PyTorch, to measure the clips that visitors upload. The folder is built
from a short list of files, so your key and other private files can't be uploaded by accident.
"""
import json
import os
import shutil
from pathlib import Path

from dotenv import dotenv_values

from lens import tools
from web.chat import CLIPS, read_saved_answers
from web.prepare import HERE, SITE, VIDEOS, find_video, prepare_all
from web.settings import HEADERS

LIVE = Path("live")
CODE = ["server.py", "lens/__init__.py", "lens/agent.py", "lens/checker.py", "lens/tools.py", "lens/timing.py",
        "lens/measure.py", "lens/light.py", "lens/lines.py", "lens/rules.py", "lens/scenes.py", "lens/shots.py", "lens/video.py", "web/app.py", "web/chat.py",
        "web/limits.py", "web/prepare.py", "web/settings.py", "web/signing.py", "web/storage.py", "web/titles.py", "web/upload.py", "web/clips.json",
        "models/koma.npz", "models/koma_fire.npz"]

PYPROJECT = """[project]
name = "lrb-lens"
version = "1.0.0"
requires-python = ">=3.13,<3.14"
dependencies = [
    "fastapi==0.169.1",
    "mcp==2.3.0",
    "google-genai==3.12.0",
    "numpy==2.5.5",
    "opencv-python-headless==5.1.0.95",
    "python-dotenv==1.2.5",
]

[tool.vercel]
entrypoint = "web.app:app"
"""

VERCEL = {
    "$schema": "https://openapi.vercel.sh/vercel.json",
    "functions": {"web/app.py": {"maxDuration": 300}},
    "headers": [{"source": "/(.*)", "headers": [
        {"key": key, "value": value}
        for key, value in {**HEADERS, "Strict-Transport-Security": "max-age=31536000"}.items()]}],
}


def copy(source, to):
    to.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, to)


def start_fresh():
    """Empty the folder, but keep .vercel, which remembers which Vercel project this is."""
    LIVE.mkdir(exist_ok=True)
    for old in LIVE.iterdir():
        if old.name == ".vercel":
            continue
        shutil.rmtree(old) if old.is_dir() else old.unlink()


def look_for_secrets():
    """Stop if your key or anything from .env ended up in the folder."""
    values = {**dotenv_values(".env"), "GEMINI_API_KEY": os.environ.get("GEMINI_API_KEY")
              or dotenv_values(".env").get("GEMINI_API_KEY")}
    private = [value.encode() for value in values.values() if value and len(value) > 8]
    for file in LIVE.rglob("*"):
        if file.is_file() and ".vercel" not in file.parts:
            if file.name.startswith(".env") or any(value in file.read_bytes() for value in private):
                start_fresh()
                raise SystemExit(f"STOPPED: {file} holds something private. Nothing was published.")


def main():
    prepare_all()
    ready = [clip for clip in CLIPS.values() if find_video(clip)]
    if not ready:
        raise SystemExit("There are no clips in web/videos, so there is nothing to publish.")
    start_fresh()
    for name in CODE:
        copy(name, LIVE / name)
    if (HERE / "answers.json").exists():
        copy(HERE / "answers.json", LIVE / "web/answers.json")

    # The page and the videos, which Vercel sends to visitors itself
    for file in SITE.rglob("*"):
        clip = file.relative_to(SITE).parts[1:2]
        old_clip = file.relative_to(SITE).parts[0] == "clips" and clip and clip[0] not in (
            "clips.json", *(one["id"] for one in ready))
        if file.is_file() and file.name != "timing.json" and not old_clip:
            copy(file, LIVE / "public" / file.relative_to(SITE))
    copy(SITE / "index.html", LIVE / "web/site/index.html")

    for clip in ready:
        report = tools.load(clip["id"])[1]
        (LIVE / "web/reports").mkdir(parents=True, exist_ok=True)
        (LIVE / "web/reports" / f"{clip['id']}.json").write_text(json.dumps(report), encoding="utf-8")
        notes = Path("scenes/checked") / f"{clip['id']}.json"  # who is on screen
        if notes.exists():
            copy(notes, LIVE / notes)
        # Lrb looks at single frames in the lighter copy, which has exactly the same frames
        light = SITE / "clips" / clip["id"] / "phone.mp4"
        copy(light if light.exists() else find_video(clip), LIVE / "web/videos" / f"{clip['id']}.mp4")

    (LIVE / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    (LIVE / "vercel.json").write_text(json.dumps(VERCEL, indent=2), encoding="utf-8")
    look_for_secrets()

    size = sum(f.stat().st_size for f in LIVE.rglob("*") if f.is_file()) / 1e6
    print(f"\nThe live folder is ready: {len(ready)} clips, {len(read_saved_answers())} saved answers, {size:.0f} MB.")
    print("No key or private file is in it.")


if __name__ == "__main__":
    main()
