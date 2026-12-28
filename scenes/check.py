"""Opens a page on this computer where you check and correct what Gemini saw:  python -m scenes.check

Your answers are saved in scenes/checked after every change, so you can stop at any time and carry on later.
Gemini's own answers in scenes/found are never changed.
"""
import json
import os
import sys
import threading
import webbrowser
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path

import cv2
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware

from lens import tools
from lens.video import Clip, shrink
from scenes.look import FOUND, NOBODY_LISTED, SEEN, drawings_in
from web.start import free_port

HERE = Path(__file__).parent
CHECKED = HERE / "checked"  # what you say, which is what Lrb will use
HIDDEN = "not visible"
LONGEST = 80  # letters in an action or an expression
saving = threading.Lock()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def titles():
    return {clip["id"]: clip["label"] for clip in read(Path("web/clips.json"))}


def clean(drawing):
    """An expression only makes sense if the face can be seen, so the others are taken out."""
    people = [{**p, "expression": p["expression"] if p["seen"] == "clearly" else HIDDEN} for p in drawing["people"]]
    return {**drawing, "people": people}


@lru_cache
def spans_of(clip):
    path, report = tools.load(clip)
    return path, report["frames"], [[list(span) for span in shot] for shot in drawings_in(report)]


def load(clip):
    """Your answers for a clip, and Gemini's for the shots you haven't touched."""
    _, frames, spans = spans_of(clip)
    fits = lambda shot, wanted: [[d["start_frame"], d["end_frame"]] for d in shot] == wanted
    found = next((FOUND / f"{clip}-{kind}.json" for kind in ("strong", "lite")
                  if (FOUND / f"{clip}-{kind}.json").exists()
                  and len(read(FOUND / f"{clip}-{kind}.json")["shots"]) == len(spans)), None)
    if not found:
        return None
    guesses = read(found)["shots"]
    mine = read(CHECKED / f"{clip}.json")["shots"] if (CHECKED / f"{clip}.json").exists() else {}
    shots = []
    for number, wanted in enumerate(spans, 1):
        guess, my = guesses[str(number)], mine.get(str(number))
        if my and fits(my["drawings"], wanted):
            shot = {"checked": my["checked"], "drawings": my["drawings"]}
        elif fits(guess, wanted):
            shot = {"checked": False, "drawings": [clean(d) for d in guess]}
        else:
            return None  # Koma's drawings have changed since Gemini looked, so look again
        # Gemini guesses most often when someone is never seen clearly in the whole shot
        seen = {}
        for person in (p for d in guess for p in d["people"]):
            seen.setdefault(person["who"], set()).add(person["seen"])
        shot["unclear"] = [who for who, ways in seen.items() if "clearly" not in ways and who not in NOBODY_LISTED]
        shots.append(shot)
    return {"id": clip, "frames": frames, "names": [*read(HERE / "cast.json")[clip], *NOBODY_LISTED], "shots": shots}


@lru_cache
def pictures_of(clip):
    path, _, spans = spans_of(clip)
    wanted = {first for shot in spans for first, _ in shot}
    jpg = lambda picture, quality: cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()
    return {number: {"big": jpg(frame, 88), "small": jpg(shrink(frame, 90), 75)}
            for number, frame in enumerate(Clip(path, height=576)) if number in wanted}


def problem_with(change, data):
    """What is wrong with something the page sent, or None."""
    try:
        shot = data["shots"][change["shot"] - 1] if change["shot"] >= 1 else None
        if shot is None or type(change["checked"]) is not bool:
            return "wrong shot"
        spans = [(d["start_frame"], d["end_frame"]) for d in shot["drawings"]]
        if [(d["start_frame"], d["end_frame"]) for d in change["drawings"]] != spans:
            return "wrong drawings"
        for drawing in change["drawings"]:
            names = [p["who"] for p in drawing["people"]]
            if len(names) != len(set(names)) or not set(names) <= set(data["names"]):
                return "wrong name"
            for p in drawing["people"]:
                if p["seen"] not in SEEN or not all(isinstance(p[k], str) and len(p[k]) <= LONGEST
                                                    for k in ("doing", "expression")):
                    return "wrong answer"
    except (KeyError, TypeError, IndexError, AttributeError):
        return "wrong form"


@asynccontextmanager
async def opening(app):
    tools.CLIPS = Path("web/videos")
    yield


app = FastAPI(lifespan=opening, docs_url=None, redoc_url=None, openapi_url=None)
# Other websites can't reach this page through your browser
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


@app.get("/")
def page():
    return FileResponse(HERE / "page" / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/clips")
def clips():
    names = titles()
    ready = [(clip, load(clip)) for clip in read(HERE / "cast.json")]
    return [{**data, "title": names.get(clip, clip)} for clip, data in ready if data]


@app.get("/picture/{clip}/{size}/{frame}.jpg")
def picture(clip: str, size: str, frame: int):
    known = clip in read(HERE / "cast.json") and size in ("big", "small")
    found = pictures_of(clip).get(frame) if known else None
    if not found:
        raise HTTPException(404)
    return Response(found[size], media_type="image/jpeg",
                    headers={"Cache-Control": "max-age=3600"})


@app.post("/save/{clip}")
async def save(clip: str, request: Request):
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415)
    data = load(clip) if clip in read(HERE / "cast.json") else None
    if not data:
        raise HTTPException(404)
    try:
        change = await request.json()
    except ValueError:
        raise HTTPException(400) from None
    wrong = problem_with(change, data)
    if wrong:
        raise HTTPException(400, wrong)
    drawings = [{"start_frame": d["start_frame"], "end_frame": d["end_frame"], "people": [
        {k: p[k].strip() for k in ("who", "seen", "doing", "expression")} for p in d["people"]]}
        for d in change["drawings"]]
    path = CHECKED / f"{clip}.json"
    with saving:
        CHECKED.mkdir(exist_ok=True)
        kept = read(path) if path.exists() else {"clip": clip, "shots": {}}
        kept["frames"] = data["frames"]
        kept["shots"][str(change["shot"])] = {"checked": change["checked"], "drawings": [clean(d) for d in drawings]}
        kept["shots"] = dict(sorted(kept["shots"].items(), key=lambda item: int(item[0])))
        half = path.with_suffix(".new")  # written on the side first, so stopping half way can't spoil the file
        half.write_text(json.dumps(kept, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(half, path)
    return {"saved": True}


def main():
    tools.CLIPS = Path("web/videos")
    ready = [data for data in map(load, read(HERE / "cast.json")) if data]
    if not ready:
        sys.exit("Nothing to check yet. First run: python -m scenes.look jjk-1 --lite")
    for number, data in enumerate(ready, 1):  # all of them first, so the page never has to wait
        print(f"Getting the pictures ready, clip {number} of {len(ready)}...", flush=True)
        pictures_of(data["id"])
    door, port = free_port("127.0.0.1")
    address = f"http://localhost:{port}"
    done = sum(shot["checked"] for data in ready for shot in data["shots"])
    print(f"{len(ready)} clips, {done} of {sum(len(d['shots']) for d in ready)} shots checked so far.")
    print(f"The checking page is open at {address}\nPress Ctrl+C here to stop it. Everything is saved as you go.",
          flush=True)
    if "--quiet" not in sys.argv:
        threading.Timer(1.5, webbrowser.open, [address]).start()
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", timeout_graceful_shutdown=2))
    try:
        server.run(sockets=[door])
    except KeyboardInterrupt:
        pass
    print("\nStopped.")


if __name__ == "__main__":
    main()
