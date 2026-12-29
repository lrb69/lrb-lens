"""Finds the correct name of an anime, and its official Japanese title, for the spine of an uploaded clip.

It asks AniList, a free anime database, so a small typo still finds the right anime. If nothing is a close match,
the name stays as it was typed and the page says "your clip" in Japanese, because that is better than a wrong title.
To try it:  python -m web.titles "Tokyo ghol"
"""
import json
import re
import sys
import unicodedata
import urllib.request
from difflib import SequenceMatcher

ADDRESS = "https://graphql.anilist.co"
QUERY = """query ($name: String) { Page(perPage: 50) { media(search: $name, type: ANIME, sort: POPULARITY_DESC) {
  title { romaji english native } synonyms popularity } } }"""
SECONDS = 4        # for each search. The clip is being measured meanwhile, so nobody waits for this
MOST_SEARCHES = 4
LONGEST = 40       # letters
CLOSE_ENOUGH = 0.8  # 1 is exactly the same
JAPANESE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")


def plain(name):
    """Only letters and numbers, so "Re:ZERO" and "re zero" are the same."""
    name = unicodedata.normalize("NFKD", name or "").casefold()
    return "".join(letter for letter in name if letter.isalnum())


def likeness(name, title):
    """How close two names are, and the correct spelling of what was typed."""
    alike = SequenceMatcher(None, plain(name), plain(title)).ratio()
    # People shorten long titles, so "frieren" is fine for "Frieren: Beyond Journey's End", and becomes "Frieren"
    short = " ".join(title.split()[:len(name.split())]).rstrip(":;,.-– ")
    if len(plain(name)) >= 4 and short != title:
        alike_short = SequenceMatcher(None, plain(name), plain(short)).ratio() * 0.95
        if alike_short > alike:
            return alike_short, short
    return alike, title


def pick(name, found):
    """The best match, as (how close it is, how well known it is, correct name, Japanese title)."""
    best = (0, 0, name, "")
    for anime in found:
        titles = anime.get("title") or {}
        japanese = titles.get("native") or ""
        for title in (titles.get("english"), titles.get("romaji"), japanese, *(anime.get("synonyms") or [])):
            if title and plain(title):
                alike, correct = likeness(name, title)
                best = max(best, (round(alike, 3), anime.get("popularity") or 0, correct, japanese),
                           key=lambda one: one[:2])
    return best


def searches(name):
    """The name first. If a typo hides it, then its words, and then only the start of it."""
    words = sorted((word for word in name.split() if len(word) >= 4), key=len, reverse=True)
    return list(dict.fromkeys([name, *words[:2], name[:4]]))[:MOST_SEARCHES]


def ask(name):
    request = urllib.request.Request(
        ADDRESS, json.dumps({"query": QUERY, "variables": {"name": name}}).encode(), method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "Lrb-Lens"})
    with urllib.request.urlopen(request, timeout=SECONDS) as reply:
        return json.loads(reply.read(1_000_000))["data"]["Page"]["media"]


def look_up(name):
    """Returns (correct name, Japanese title). If AniList can't help, the name comes back as it was typed."""
    if not plain(name):
        return name, ""
    try:
        for words in searches(name):
            alike, _, correct, japanese = pick(name, ask(words))
            if alike >= CLOSE_ENOUGH:
                return correct[:LONGEST].strip(), japanese[:LONGEST] if JAPANESE.search(japanese) else ""
    except Exception as error:
        print(f"Could not look up the anime: {error!r}", flush=True)
    return name, ""


if __name__ == "__main__":
    correct_name, japanese_title = look_up(" ".join(sys.argv[1:]))
    print(correct_name)
    print(japanese_title or "No Japanese title found.")
