"""A secret that only this server knows. It signs Lrb's answers and Koma's reports, and helps scramble visitors'
addresses."""
import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path

from web.settings import LIVE

SAVED = Path("results/secret.txt")  # never published, because .gitignore skips the results folder


def read_secret():
    """On your computer it is made once and kept. The live site can't keep files, so it makes the same secret
    every time from the Gemini key, which only the server has. The key can't be worked out from it."""
    if LIVE:
        key = os.environ.get("GEMINI_API_KEY", "").strip()
        return hmac.new(key.encode(), b"lrb-lens signing", hashlib.sha256).digest() if key else secrets.token_bytes(32)
    if not SAVED.exists():
        SAVED.parent.mkdir(parents=True, exist_ok=True)
        SAVED.write_text(secrets.token_hex(32), encoding="utf-8")
    return SAVED.read_bytes().strip()


SECRET = read_secret()


def scramble(*words):
    """The same words always give the same code, but nobody can work it out without the secret."""
    return hmac.new(SECRET, "\0".join(words).encode("utf-8", "ignore"), hashlib.sha256).hexdigest()


def sign(question, answer):
    # As a JSON list, so it is always clear where the question ends and the answer starts
    return scramble("answer", json.dumps([question, answer]))


def is_ours(question, answer, signature):
    """False if Lrb never gave this answer, or if someone has changed it."""
    return same(sign(question, answer), signature)


def sign_report(report):
    """Koma's report on an uploaded clip. It has a label of its own, so an answer from Lrb can never pass as a report."""
    return scramble("koma report", report)


def is_our_report(report, signature):
    """False unless this server measured exactly this."""
    return same(sign_report(report), signature)


def same(expected, signature):
    return hmac.compare_digest(expected.encode(), str(signature).encode("utf-8", "ignore"))
