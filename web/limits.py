"""Stops visitors from using up the free Gemini requests, which everyone shares.

Suggested questions have saved answers, so they never count. A question that fails counts only if Gemini
had already done some work on it.
"""
import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from web.signing import scramble

EACH_VISITOR = 10  # questions a day for one visitor
WHOLE_SITE = 130   # questions a day for everyone
GEMINI_CALLS = 450  # Gemini allows about 500 a day for free. One question uses about 3, and at most about 10
SAVED = Path("results/usage.json")
one_at_a_time = threading.Lock()
warned = set()  # the days we already warned about


def today():
    """Gemini's free limit starts again at midnight in California, so ours does too."""
    return (datetime.now(timezone.utc) - timedelta(hours=8)).date().isoformat()


def read_counts():
    try:
        kept = json.loads(SAVED.read_text(encoding="utf-8"))
        if kept["day"] == today():
            return kept
    except (OSError, ValueError, KeyError, TypeError):
        pass  # no file yet, or a damaged one
    return {"day": today(), "everyone": 0, "gemini": 0, "visitors": {}}


def write_counts(counts):
    SAVED.parent.mkdir(parents=True, exist_ok=True)
    SAVED.write_text(json.dumps(counts), encoding="utf-8")


def count_gemini():
    """Called every time Gemini answers, so the count is right even if the visitor leaves halfway."""
    with one_at_a_time:
        counts = read_counts()
        counts["gemini"] = counts.get("gemini", 0) + 1
        write_counts(counts)


def name_for(address):
    """Counts are kept under a scrambled name that changes every day, so no addresses are stored."""
    return scramble("visitor", today(), address)[:16]


def change(address, by):
    """Add to this visitor's count, or take a question back. Returns what they have left, or why they can't ask."""
    with one_at_a_time:
        counts, name = read_counts(), name_for(address)
        used = counts["visitors"].get(name, 0)
        if by > 0 and used >= EACH_VISITOR:
            return None, (f"That's all {EACH_VISITOR} of your questions for today! Come back tomorrow for more. "
                          "The suggested questions still work.")
        if by > 0 and (counts["everyone"] >= WHOLE_SITE or counts.get("gemini", 0) >= GEMINI_CALLS):
            if today() not in warned:
                warned.add(today())
                print(f"WARNING: today's limit is used up ({counts['everyone']} questions, "
                      f"{counts.get('gemini', 0)} Gemini calls). New questions are refused until tomorrow.", flush=True)
            return None, ("Lots of people have asked me things today, so I'm out of answers until tomorrow. "
                          "The suggested questions still work.")
        counts["visitors"][name] = max(0, used + by)
        counts["everyone"] = max(0, counts["everyone"] + by)
        write_counts(counts)
        return EACH_VISITOR - counts["visitors"][name], None
