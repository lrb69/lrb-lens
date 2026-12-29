"""Lets the live site take clips over 4 MB, which are too big to send straight to our server on Vercel's free plan.

The visitor's page puts the clip in a private Vercel Blob store, using a pass that is only good for that one file.
Our server fetches it and deletes it straight away. If something breaks halfway, Vercel deletes it after a day.
On your own computer none of this is needed, because there the server takes big clips directly.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import urllib.parse
import urllib.request

from web.signing import scramble

SERVICE = "https://vercel.com/api/blob"
VERSION = "13"      # of Vercel's Blob service, the same as in their own package, @vercel/blob 3.0.1
PASS_LASTS = 600    # seconds to start sending the clip
KEPT = 1            # days, only for clips we never got to delete
TOKEN = os.environ.get("BLOB_READ_WRITE_TOKEN", "").strip()  # only the server has it. Vercel adds it
NAME = re.compile(r"clips/[0-9a-f]{32}\.(mp4|webm)")


def is_ready():
    return TOKEN.startswith("vercel_blob_rw_") and len(TOKEN.split("_")) >= 5


def store():
    return TOKEN.split("_")[3]


def make_pass(rules):
    """What Vercel calls a client token: our rules, signed so that nobody can change them."""
    said = base64.b64encode(json.dumps(rules, separators=(",", ":")).encode()).decode()
    signed = hmac.new(TOKEN.encode(), said.encode(), hashlib.sha256).hexdigest()
    return f"vercel_blob_client_{store()}_{base64.b64encode(f'{signed}.{said}'.encode()).decode()}"


def ticket(kind, most, visitor):
    """Everything the page needs to send one clip. The name is random and says nothing about the visitor."""
    name = f"clips/{secrets.token_hex(16)}.{'webm' if kind == 'video/webm' else 'mp4'}"
    rules = {"pathname": name, "allowedContentTypes": [kind], "maximumSizeInBytes": most, "addRandomSuffix": False,
             "allowOverwrite": False, "ttlDays": KEPT, "validUntil": int((time.time() + PASS_LASTS) * 1000)}
    return {"to": f"{SERVICE}/?{urllib.parse.urlencode({'pathname': name})}", "stored": name,
            "signature": scramble("stored clip", name, visitor),  # only this visitor can use it
            "headers": {"authorization": f"Bearer {make_pass(rules)}", "x-api-version": VERSION,
                        "x-vercel-blob-store-id": store(), "x-vercel-blob-access": "private", "x-content-type": kind}}


def is_theirs(name, signature, visitor):
    expected = scramble("stored clip", str(name), visitor)
    return bool(NAME.fullmatch(str(name))) and hmac.compare_digest(expected.encode(), str(signature).encode("utf-8", "ignore"))


def address_of_clip(name):
    return f"https://{store()}.private.blob.vercel-storage.com/{name}"


def take_out(name, most):
    """The clip, which is deleted from the store whatever happens."""
    address = address_of_clip(name)
    try:
        request = urllib.request.Request(f"{address}?cache=0", headers={"Authorization": f"Bearer {TOKEN}"})
        with urllib.request.urlopen(request, timeout=60) as reply:
            data = reply.read(most + 1)
        if len(data) > most:
            raise ValueError("The stored clip is too big.")
        return data
    finally:
        delete(address)


def delete(address):
    request = urllib.request.Request(
        f"{SERVICE}/delete", json.dumps({"urls": [address]}).encode(), method="POST",
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json", "x-api-version": VERSION,
                 "x-vercel-blob-store-id": store()})
    try:
        urllib.request.urlopen(request, timeout=15).close()
    except Exception as error:  # Vercel deletes it after a day anyway
        print(f"Could not delete a stored clip: {error!r}", flush=True)
