"""The website's server, built with FastAPI. The same code runs on your computer and on the live site.

Your computer:  python -m web.start      Live site:  python -m web.build, then upload the live folder
"""
import asyncio
import ipaddress
import json
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse

from web import limits
from web.chat import Lrb, read_question, read_saved_answers
from web.prepare import HERE
from web.settings import LIVE
from web.signing import sign

BIGGEST_REQUEST = 40_000  # bytes, plenty for a question and the chat so far
SECONDS_TO_SEND = 15      # a question that arrives more slowly than this is dropped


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


async def read_body(request):
    """The whole request, unless it is too big."""
    promised = request.headers.get("content-length", "0")
    if not re.fullmatch(r"[0-9]{1,6}", promised) or int(promised) > BIGGEST_REQUEST:
        raise HTTPException(400)
    body = b""  # count what really arrives too, in case the promise was false
    async for piece in request.stream():
        body += piece
        if len(body) > BIGGEST_REQUEST:
            raise HTTPException(400)
    return body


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


if LIVE:
    @app.get("/")
    def home():
        """Vercel sends the page's other files itself, from the public folder."""
        return FileResponse(HERE / "site" / "index.html")
