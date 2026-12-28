"""A secret that only this server knows. It signs Lrb's answers, and helps scramble visitors' addresses."""
import hashlib
import hmac
import os
import secrets
from pathlib import Path

SAVED = Path("results/secret.txt")  # never published, because .gitignore skips the results folder


def read_secret():
    """From the LRB_SECRET setting when the site is hosted. Otherwise it is made once and kept on this computer."""
    if os.environ.get("LRB_SECRET"):
        return os.environ["LRB_SECRET"].encode()
    if not SAVED.exists():
        SAVED.parent.mkdir(parents=True, exist_ok=True)
        SAVED.write_text(secrets.token_hex(32), encoding="utf-8")
    return SAVED.read_bytes().strip()


SECRET = read_secret()


def scramble(*words):
    """The same words always give the same code, but nobody can work it out without the secret."""
    return hmac.new(SECRET, "\0".join(words).encode("utf-8", "ignore"), hashlib.sha256).hexdigest()


def sign(question, answer):
    return scramble("answer", question, answer)


def is_ours(question, answer, signature):
    """False if Lrb never gave this answer, or if someone has changed it."""
    return hmac.compare_digest(sign(question, answer).encode(), str(signature).encode("utf-8", "ignore"))
