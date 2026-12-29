"""Stops visitors from using up the free Gemini requests, which everyone shares.

Suggested questions have saved answers, so they never count. A question that fails counts only if Gemini
had already done some work on it. The counts are kept in a file on your computer, and in a small online
database (Redis) on the live site, because Vercel doesn't keep files between visits.
"""
import json
import os
import threading
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from web.settings import LIVE
from web.signing import scramble

EACH_VISITOR = 10  # questions a day for one visitor
WHOLE_SITE = 130   # questions a day for everyone
EACH_UPLOADS = 2   # clips a day that one visitor can upload
ALL_UPLOADS = 40   # and everyone together. Measuring uses the server's free time, not Gemini
BIG_UPLOADS = 15   # of those can be over 4 MB. Together they stay inside the free 10 GB a month of Vercel Blob
GEMINI_CALLS = 450  # Gemini allows about 500 a day for free. One question uses about 3, and at most about 10
SAVED = Path("results/usage.json")
one_at_a_time = threading.Lock()
warned = set()  # the days we already warned about

ALL_USED = (f"That's all {EACH_VISITOR} of your questions for today! Come back tomorrow for more. "
            "The suggested questions still work.")
SITE_FULL = ("Lots of people have asked me things today, so I'm out of answers until tomorrow. "
             "The suggested questions still work.")
UPLOADS_USED = f"That's your {EACH_UPLOADS} clips for today! Come back tomorrow for more."
UPLOADS_FULL = "Lots of people have uploaded clips today, so Koma is resting until tomorrow."
BIG_FULL = "Today's big uploads are all used. Try a clip under 4 MB, or come back tomorrow."
NO_UPLOADS = "Uploads aren't working right now. Try again in a little while."
NO_COUNTS = "I can't answer right now. Try again in a little while. The suggested questions still work."


def today():
    """Gemini's free limit starts again at midnight in California, so ours does too."""
    return (datetime.now(timezone.utc) - timedelta(hours=8)).date().isoformat()


def name_for(address):
    """Counts are kept under a scrambled name that changes every day, so no addresses are stored."""
    return scramble("visitor", today(), address)[:16]


class FileCounts:
    """For your own computer."""

    def read(self):
        try:
            kept = json.loads(SAVED.read_text(encoding="utf-8"))
            if kept["day"] == today():
                return kept
        except (OSError, ValueError, KeyError, TypeError):
            pass  # no file yet, or a damaged one
        return {"day": today(), "everyone": 0, "gemini": 0, "visitors": {}}

    def add(self, visitor=0, everyone=0, gemini=0, name=None):
        """Change the counts, and return the new (visitor, everyone, gemini)."""
        with one_at_a_time:
            counts = self.read()
            counts["everyone"] = max(0, counts["everyone"] + everyone)
            counts["gemini"] = max(0, counts.get("gemini", 0) + gemini)
            if name:
                counts["visitors"][name] = max(0, counts["visitors"].get(name, 0) + visitor)
            SAVED.parent.mkdir(parents=True, exist_ok=True)
            SAVED.write_text(json.dumps(counts), encoding="utf-8")
            return counts["visitors"].get(name, 0), counts["everyone"], counts["gemini"]


class RedisCounts:
    """For the live site. Redis changes a count in one step, so two visitors at once can't confuse it."""

    def __init__(self):
        self.url = os.environ.get("KV_REST_API_URL") or os.environ.get("UPSTASH_REDIS_REST_URL") or ""
        self.token = os.environ.get("KV_REST_API_TOKEN") or os.environ.get("UPSTASH_REDIS_REST_TOKEN") or ""

    def add(self, visitor=0, everyone=0, gemini=0, name=None):
        if not self.url or not self.token:
            raise OSError("The database for counting questions isn't connected.")
        start = f"lrb:{today()}"
        steps = [(f"{start}:visitor:{name or 'nobody'}", visitor), (f"{start}:everyone", everyone),
                 (f"{start}:gemini", gemini)]
        orders = [["INCRBY", key, str(by)] for key, by in steps] + [["EXPIRE", key, "172800"] for key, _ in steps]
        request = urllib.request.Request(
            f"{self.url.rstrip('/')}/multi-exec", json.dumps(orders).encode(), method="POST",
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=5) as reply:
            results = json.load(reply)
        return tuple(int(one["result"]) for one in results[:3])


counts = RedisCounts() if LIVE else FileCounts()


def use_question(address):
    """Take one question from this visitor. Returns how many are left, or why they can't ask."""
    name = name_for(address)
    try:
        mine, everyone, gemini = counts.add(visitor=1, everyone=1, name=name)
        if mine <= EACH_VISITOR and everyone <= WHOLE_SITE and gemini < GEMINI_CALLS:
            return EACH_VISITOR - mine, None
        counts.add(visitor=-1, everyone=-1, name=name)
    except Exception as error:  # if we can't count, we don't answer, so the limit can't be skipped
        print(f"Could not count a question: {error!r}", flush=True)
        return None, NO_COUNTS
    if mine > EACH_VISITOR:
        return None, ALL_USED
    if today() not in warned:
        warned.add(today())
        print(f"WARNING: today's limit is used up ({everyone - 1} questions, {gemini} Gemini calls). "
              "New questions are refused until tomorrow.", flush=True)
    return None, SITE_FULL


def give_back(address):
    try:
        counts.add(visitor=-1, everyone=-1, name=name_for(address))
    except Exception as error:
        print(f"Could not give a question back: {error!r}", flush=True)


def use_upload(address, big=False):
    """Take one upload from this visitor. Returns how many are left, or why they can't upload.

    Uploads are counted like questions, under names of their own, so the two never mix."""
    name = f"upload-{name_for(address)}"
    try:
        if big and counts.add(name="uploads-big")[0] >= BIG_UPLOADS:
            return None, BIG_FULL
        mine, _, _ = counts.add(visitor=1, name=name)
        if mine <= EACH_UPLOADS:
            together, _, _ = counts.add(visitor=1, name="uploads-everyone")
            if together <= ALL_UPLOADS:
                if big:  # never given back, because the free space is used either way
                    counts.add(visitor=1, name="uploads-big")
                return EACH_UPLOADS - mine, None
            counts.add(visitor=-1, name="uploads-everyone")
        counts.add(visitor=-1, name=name)
    except Exception as error:  # if we can't count, we don't measure
        print(f"Could not count an upload: {error!r}", flush=True)
        return None, NO_UPLOADS
    return None, UPLOADS_USED if mine > EACH_UPLOADS else UPLOADS_FULL


def first_time(stored):
    """True once for each stored clip, so one upload can't be measured again and again."""
    try:
        return counts.add(visitor=1, name=f"stored-{stored[-20:]}")[0] == 1
    except Exception as error:
        print(f"Could not check a stored clip: {error!r}", flush=True)
        return False


def give_upload_back(address):
    try:
        counts.add(visitor=-1, name=f"upload-{name_for(address)}")
        counts.add(visitor=-1, name="uploads-everyone")
    except Exception as error:
        print(f"Could not give an upload back: {error!r}", flush=True)


def count_gemini():
    """Called every time Gemini answers, so the count is right even if the visitor leaves halfway."""
    try:
        counts.add(gemini=1)
    except Exception as error:
        print(f"Could not count a Gemini call: {error!r}", flush=True)
