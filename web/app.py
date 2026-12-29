"""The website's server, built with FastAPI. The same code runs on your computer and on the live site.

Your computer:  python -m web.start      Live site:  python -m web.build, then upload the live folder
"""
import asyncio
import ipaddress
import json
import re
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse

from web import limits, storage, titles, upload
from web.chat import Lrb, read_question, read_saved_answers, tidy
from web.prepare import HERE
from web.settings import LIVE
from web.signing import sign, sign_report

BIGGEST_REQUEST = 40_000  # bytes, plenty for a question and the chat so far
SECONDS_TO_SEND = 15      # a question that arrives more slowly than this is dropped
SECONDS_TO_UPLOAD = 180    # and the same for a clip


@asynccontextmanager
async def lifespan(app):
    app.state.saved_answers = read_saved_answers()
    async with Lrb(app.state.team) as app.state.lrb:
        yield


# The automatic pages that describe the API are off, because visitors don't need them
app = FastAPI(title="Lrb-Lens", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.state.no_limit = False  # only web/start.py can switch these on
app.state.team = False


def address_of(request):
    """Who is asking. On the live site every request is passed on by Vercel, which says who it came from."""
    address = request.client.host if request.client else "unknown"
    if LIVE:
        passed_on = request.headers.get("x-vercel-forwarded-for") or request.headers.get("x-forwarded-for") or ""
        address = passed_on.split(",")[0].strip() or "unknown"
    try:
        found = ipaddress.ip_address(address)
    except ValueError:
        return address[:64]
    # One home gets millions of the newer, longer addresses, so count them as one visitor
    return str(ipaddress.ip_network((found, 64), strict=False)) if found.version == 6 else str(found)


def is_owner(request):
    """No limit has to be switched on, and only works on this computer. A request that was passed on by
    another server also seems to come from here, but it says who it was forwarded for."""
    passed_on = request.headers.get("x-forwarded-for") or request.headers.get("forwarded")
    return app.state.no_limit and not LIVE and not passed_on and request.client.host == "127.0.0.1"


def for_visitors(problem):
    """Technical details stay in the log. Visitors get something they can act on."""
    if "limit" in problem:
        return "I'm getting a lot of questions right now. Try again in a few minutes. The suggested questions still work."
    if re.search(r"key|\.env|Gemini|model|start|error", problem):
        return "I can't answer right now. Try again in a little while. The suggested questions still work."
    return problem


async def read_body(request, biggest=BIGGEST_REQUEST):
    """The whole request, unless it is too big."""
    promised = request.headers.get("content-length", "0")
    if not re.fullmatch(r"[0-9]{1,8}", promised) or int(promised) > biggest:
        raise HTTPException(400)
    body = bytearray()  # count what really arrives too, in case the promise was false
    async for piece in request.stream():
        body += piece
        if len(body) > biggest:
            raise HTTPException(400)
    return bytes(body)


@app.post("/api/ask")
async def ask(request: Request):
    """A question for Lrb. The answer comes back in pieces, one per line, so the page can show progress."""
    # Asking for JSON stops other websites from using this page's address to spend the Gemini limit
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(400)
    try:
        asked = read_question(await asyncio.wait_for(read_body(request), SECONDS_TO_SEND))
    except TimeoutError:
        raise HTTPException(408) from None
    if asked is None:
        raise HTTPException(400)

    async def lines():
        async for news in answer(request, asked):
            if "answer" in news:
                news = news | {"signature": sign(asked["question"], news["plain"])}
            yield json.dumps(news) + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson")


async def answer(request, asked):
    lrb, saved = app.state.lrb, app.state.saved_answers.get((asked["clip"], asked["question"]))
    if saved:
        yield saved
        return
    if is_owner(request):
        async for news in lrb.ask(**asked):
            yield news
        return
    visitor = address_of(request)
    left, problem = await asyncio.to_thread(limits.use_question, visitor)
    if problem:
        yield {"problem": problem}
        return
    async for news in lrb.ask(**asked):
        if "problem" in news:
            # Give the question back only if Gemini never answered. Otherwise people could use up the
            # free limit with questions that fail on purpose
            if not news.get("used_gemini"):
                await asyncio.to_thread(limits.give_back, visitor)
            print(f"A visitor's question failed: {news['problem']}", flush=True)
            news = {"problem": for_visitors(news["problem"])}
        yield news | {"left": left} if "answer" in news else news


def refuse(problem):
    """One line for the page. When someone has no uploads left, the page switches its button off."""
    line = {"problem": problem, "used_up": problem in (limits.UPLOADS_USED, limits.UPLOADS_FULL)}
    return StreamingResponse(iter([json.dumps(line) + "\n"]), media_type="application/x-ndjson")


@app.post("/api/big-clip")
async def big_clip(request: Request):
    """Where to send a clip over 4 MB. On the live site that is a private store, and the upload is counted here."""
    kind = await read_json(request, "kind")
    if not upload.is_video(kind):
        raise HTTPException(400)
    if not LIVE:
        return {"straight": True}  # this computer has no size limit, so it can come to us directly
    if not storage.is_ready():
        print("Clips over 4 MB need a Vercel Blob store. BLOB_READ_WRITE_TOKEN is missing.", flush=True)
        return {"problem": "Only clips under 4 MB work right now. Try a smaller one."}
    visitor = address_of(request)
    left, problem = await asyncio.to_thread(limits.use_upload, visitor, True)
    if problem:
        return refuse(problem)
    return {"left": left, **storage.ticket(kind, upload.BIGGEST, visitor)}


async def read_json(request, *wanted):
    """The named parts of a small JSON request, as text. Asking for JSON keeps other websites out."""
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(400)
    try:
        sent = json.loads(await asyncio.wait_for(read_body(request), SECONDS_TO_SEND))
        found = [str(sent[name]) for name in wanted]
    except (TimeoutError, ValueError, KeyError, TypeError, RecursionError):
        raise HTTPException(400) from None
    return found[0] if len(found) == 1 else found


async def fetch_stored(request, visitor):
    """A big clip that the page has already put in the store."""
    name, signature = await read_json(request, "stored", "signature")
    if not LIVE or not storage.is_ready() or not storage.is_theirs(name, signature, visitor):
        raise HTTPException(400)
    if not await asyncio.to_thread(limits.first_time, name):
        raise HTTPException(400)
    try:
        return await asyncio.to_thread(storage.take_out, name, upload.BIGGEST)
    except Exception as error:
        # Not given back. The site's 15 big uploads a day would run out if one visitor could keep trying
        print(f"Could not fetch a stored clip: {error!r}", flush=True)
        raise HTTPException(502) from None


@app.post("/api/measure")
async def measure(request: Request, fire: bool = False, anime: str = ""):
    """A visitor's own clip. Koma's progress comes back in pieces, one per line, and then the timing."""
    # Asking for a video type stops other websites from sending clips here through a visitor's browser
    visitor, free, left, big = address_of(request), is_owner(request), None, False
    if request.headers.get("content-type", "").startswith("application/json"):
        data, big = await fetch_stored(request, visitor), True  # already counted, when they asked where to send it
    elif not upload.is_video(request.headers.get("content-type", "")):
        raise HTTPException(400)
    else:
        if not free:
            left, problem = await asyncio.to_thread(limits.use_upload, visitor)
            if problem:
                return refuse(problem)
        try:
            data = await asyncio.wait_for(read_body(request, upload.BIGGEST), SECONDS_TO_UPLOAD)
        except (TimeoutError, HTTPException):
            if not free:
                await asyncio.to_thread(limits.give_upload_back, visitor)
            raise HTTPException(400) from None

    async def lines():
        news, loop, stop = asyncio.Queue(), asyncio.get_running_loop(), threading.Event()

        steps = []  # how far it got
        looking, heard = None, 0

        def tell(one):
            steps.append(one)
            loop.call_soon_threadsafe(news.put_nowait, one)

        def work():
            try:
                tell({"clip": upload.measure_upload(data, fire, lambda done: tell({"done": done}), stop)})
            except upload.Refused as problem:
                tell({"problem": str(problem), "give_back": len(steps) < 3})
            except Exception as error:  # details stay in the log
                print(f"A visitor's clip failed: {error!r}", flush=True)
                # Not given back once the work has begun, or a clip that always fails could keep the server busy all day
                tell({"problem": "Koma couldn't measure that clip. Try a shorter one.", "give_back": len(steps) < 3})

        threading.Thread(target=work, daemon=True).start()
        try:
            while True:
                one = await news.get()
                heard += 1
                if one.pop("give_back", False) and not free:
                    if big:  # its place in the site's 15 a day is gone, so it counts for this visitor too
                        one["problem"] += " Clips over 4 MB count even when they don't work."
                    else:
                        await asyncio.to_thread(limits.give_upload_back, visitor)
                # The name is looked up while Koma works, but only once the upload can't be given back any more.
                # So junk files never reach AniList, and nobody can cause more than 2 lookups a day
                if looking is None and ("clip" in one or ("done" in one and heard >= 3)):
                    looking = asyncio.create_task(asyncio.to_thread(titles.look_up, tidy(anime)[:titles.LONGEST]))
                if "clip" in one:
                    one["clip"]["signature"] = sign_report(one["clip"]["report"])  # so nobody can change it
                    one["clip"]["anime"], one["clip"]["japanese"] = await looking
                    if left is not None:
                        one["left"] = left
                yield json.dumps(one) + "\n"
                if "done" not in one:
                    return
        finally:
            stop.set()  # they left, or it is finished

    return StreamingResponse(lines(), media_type="application/x-ndjson")


if LIVE:
    @app.get("/")
    def home():
        """Vercel sends the page's other files itself, from the public folder."""
        return FileResponse(HERE / "site" / "index.html")
