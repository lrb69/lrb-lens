"""The claim checker: compares what the agent says with what Koma measured.

This is ordinary code, not another AI. The agent sends its answer with a list of claims, and we check
  1. every claim on the list against the measurements
  2. every number in the answer, so nothing can be said without being on the list
  3. every clip it names, so it can't answer about a clip that doesn't exist
"""
import re

from lens import tools

# What the agent can claim. Each claim is about a whole clip, one shot, or a range of frames.
KINDS = {
    "timing": "these frames are all on this timing",
    "mostly": "these frames are mostly on this timing",
    "changes": "the timing changes to this timing at start_frame",
    "longest": "the longest section with this timing is start_frame to end_frame (set rank to 2 for the second longest)",
    "sections": "value is how many separate sections have this timing (0 if there are none)",
    "percent": "value is the percent of frames on this timing",
    "drawings": "value is the number of drawings",
    "drawings_per_second": "value is the average drawings per second",
    "seconds": "value is the length in seconds",
    "frames": "value is the number of frames, or the number of frames on this timing if you give one",
    "shots": "value is how many shots the clip has",
}
NEEDS_TIMING = ("timing", "mostly", "changes", "longest", "sections", "percent")
NEEDS_VALUE = ("sections", "percent", "drawings", "drawings_per_second", "seconds", "frames", "shots")

CLAIM_FORM = {
    "type": "object",
    "properties": {
        "answer": {"type": "string", "description": "What the person will read."},
        "claims": {
            "type": "array",
            "description": "Every measured fact in the answer. Leave it empty if there are none.",
            "items": {
                "type": "object",
                "properties": {
                    "clip": {"type": "string"},
                    "kind": {"type": "string", "enum": list(KINDS),
                             "description": "; ".join(f"{k}: {v}" for k, v in KINDS.items())},
                    "shot": {"type": "integer", "description": "The shot it is about, if it is about one shot."},
                    "start_frame": {"type": "integer", "description": "First frame, if it is about certain frames."},
                    "end_frame": {"type": "integer", "description": "Last frame, if it is about certain frames."},
                    "timing": {"type": "string", "enum": tools.TIMINGS},
                    "value": {"type": "number"},
                    "rank": {"type": "integer", "description": "Only for longest: 2 is the second longest, and so on."},
                },
                "required": ["clip", "kind"],
            },
        },
    },
    "required": ["answer", "claims"],
}

SMALL = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
         "seventeen eighteen nineteen").split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
NUMBER_WORD = "|".join(SMALL + TENS + ["hundred", "a hundred"])
SPOKEN = re.compile(rf"\b((?:{NUMBER_WORD})(?:[\s-]+(?:and\s+)?(?:{NUMBER_WORD}))*)\s+"
                    r"(?:\w+\s+)?(drawings|shots|holds|frames|seconds)\b", re.I)
PHRASE = re.compile(rf"\b((?:{NUMBER_WORD})(?:[\s-]+(?:and\s+)?(?:{NUMBER_WORD}))*)\b", re.I)
DECIMAL = re.compile(PHRASE.pattern + rf"\s+point\s+({'|'.join(SMALL[:10])})\b", re.I)
FILE_NAME = re.compile(r"\b[\w-]+\.(?:mp4|mkv|mov|webm)\b", re.I)
MISSING = re.compile(r"\b(no|not|isn't|don't|doesn't|can't|cannot|couldn't|unable|without|only)\b|n’t\b", re.I)
BETWEEN = r"frames?\s+(\d+)\s*(?:-|–|—|to|through|until|and)\s*(?:frame\s+)?(\d+)"
RANGE_THEN_TIMING = re.compile(BETWEEN + r"\s+(?:are|is|were|was|run|runs|stay|stays|play|plays)\s+"
                               r"(?:all\s+|entirely\s+|completely\s+)?(?:animated\s+)?on\s+(ones|twos|threes|fours)\b", re.I)
TIMING_THEN_RANGE = re.compile(r"(?:all|entirely|completely|is|are|stays?|runs?)\s+on\s+(ones|twos|threes|fours)\s+"
                               r"(?:from|across|during|in|for|between)\s+" + BETWEEN, re.I)
SUGGESTION = re.compile(r"(?:would you like|want|do you want|shall|you could|you can|if you)\b[^.!?]*[.!?]", re.I)


def spoken_number(words):
    """'one hundred and twenty' becomes 120."""
    total = 0
    for word in re.split(r"[\s-]+", words.lower()):
        if word in SMALL:
            total += SMALL.index(word)
        elif word in TENS:
            total += 20 + 10 * TENS.index(word)
        elif word == "hundred":
            total = max(total, 1) * 100
    return total


def with_digits(text):
    """Turn 'nineteen drawings' into '19 drawings', leaving everyday phrases like 'two frames' alone."""
    # "twenty-one point two" becomes 21.2, and any number from 13 up becomes digits
    text = DECIMAL.sub(lambda m: f"{spoken_number(m[1])}.{SMALL.index(m[2].lower())}", text)
    text = PHRASE.sub(lambda m: str(spoken_number(m[1])) if spoken_number(m[1]) > 12
                      and m[1].lower() not in ("hundred", "a hundred") else m[0], text)

    def swap(found):
        number, thing = spoken_number(found[1]), found[2].lower()
        everyday = number <= 1 or (thing == "frames" and number <= 5)  # used when explaining twos and threes
        return found[0] if everyday else found[0].replace(found[1], str(number), 1)
    return SPOKEN.sub(swap, text)


class Wrong(Exception):
    """A claim that does not match the measurements."""


def close(said, true):
    """Rounding is fine: 21 matches 21.2, but 21.4 does not."""
    if float(said).is_integer():
        return abs(said - true) <= 0.5
    return abs(said - true) < 0.11


def show(sections):
    parts = [f"{s['start_frame']}-{s['end_frame']} {s['timing']}" for s in sections[:6]]
    return ", ".join(parts) + (" and more" if len(sections) > 6 else "")


def drawing_at(report, frame):
    """The first and last frame of the drawing that is on screen at this frame."""
    starts = [0] + report["new_drawings"] + [report["frames"]]
    number = sum(s <= frame for s in starts)
    return starts[number - 1], starts[number] - 1


def check_claim(claim):
    """Return the numbers this claim explains and how many frames it lasts, or raise Wrong with the reason."""
    kind, timing, value = claim.get("kind"), claim.get("timing"), claim.get("value")
    edge = kind if kind in ("start_frame", "end_frame") and value is not None else None
    if edge:  # Gemini sometimes lists where something starts or ends as a fact of its own
        kind = "frames"
    if kind not in KINDS:
        raise Wrong(f"'{kind}' is not a kind of claim.")
    # A claim that only says where, such as "frames 0 to 249", is fine: we check that the place exists
    only_a_place = claim.get("start_frame") is not None and claim.get("end_frame") is not None and (
        (kind in ("timing", "mostly") and timing is None) or (kind in NEEDS_VALUE and value is None))
    if only_a_place or edge:
        kind = "place"
    if kind in NEEDS_TIMING and timing not in tools.TIMINGS:
        raise Wrong(f"A '{kind}' claim needs a timing.")
    if kind in NEEDS_VALUE and value is None:
        raise Wrong(f"A '{kind}' claim needs a value.")
    try:
        path, report = tools.load(str(claim.get("clip", "")))
    except tools.Problem as problem:
        raise Wrong(str(problem)) from problem

    # Which frames is it about?
    last, shots, number = report["frames"] - 1, tools.shots_of(report), claim.get("shot")
    first_frame, last_frame = 0, last
    where = path.name
    if number:
        if not 1 <= number <= len(shots):
            raise Wrong(f"{path.name} has {len(shots)} shot(s), so there is no shot {number}.")
        first_frame, last_frame = shots[number - 1]
        where = f"shot {number} of {path.name}"
    if edge:
        true = first_frame if edge == "start_frame" else last_frame
        if value != true:
            raise Wrong(f"{where} is frames {first_frame}-{last_frame}, so {value:g} is not where it "
                        f"{'starts' if edge == 'start_frame' else 'ends'}.")
    start, end = claim.get("start_frame"), claim.get("end_frame")
    explained = {n for n in (number, start, end, value) if n is not None}
    if kind not in ("changes", "longest") and start is not None:
        end = last_frame if end is None else end
        if not 0 <= start <= end <= last:
            raise Wrong(f"{path.name} has frames 0 to {last}, so {start}-{end} is not possible.")
        if number and not first_frame <= start <= end <= last_frame:
            raise Wrong(f"Shot {number} of {path.name} is frames {first_frame}-{last_frame}, not {start}-{end}.")
        first_frame, last_frame, where = start, end, f"frames {start}-{end} of {path.name}"

    summary, sections = tools.describe(report, first_frame, last_frame)
    share = summary["percent_of_frames"].get(timing, 0)
    same = [s for s in sections if s["timing"] == timing]

    if kind == "timing" and share < 95:
        raise Wrong(f"{where} is not all on {timing}. It is: {show(sections)}.")
    if kind == "mostly" and share != max(summary["percent_of_frames"].values()):
        raise Wrong(f"{where} is not mostly {timing}. The shares are {summary['percent_of_frames']}.")
    if kind == "changes" and not any(s["start_frame"] == start for s in same if s["start_frame"] > first_frame):
        raise Wrong(f"{where} does not change to {timing} at frame {start}. It is: {show(sections)}."
                    + (f" Frame {start} is where it starts, so claim timing for those frames instead."
                       if start == first_frame else ""))
    if kind == "longest":
        rank = claim.get("rank") or 1
        sizes = sorted((s["end_frame"] - s["start_frame"] for s in same), reverse=True)
        if not 1 <= rank <= len(same):
            raise Wrong(f"{where} has {len(same)} sections with the timing {timing}.")
        mine = [s for s in same if (s["start_frame"], s["end_frame"]) == (start, end)]
        if not mine or end - start != sizes[rank - 1]:
            true = next(s for s in same if s["end_frame"] - s["start_frame"] == sizes[rank - 1])
            raise Wrong(f"Number {rank} of the longest {timing} sections in {where} is "
                        f"{true['start_frame']}-{true['end_frame']}. For the second longest, set rank to 2.")
    on_timing = sum(s["end_frame"] - s["start_frame"] + 1 for s in same)
    if kind in NEEDS_VALUE:
        true = {"sections": len(same), "percent": share, "shots": len(shots),
                "frames": on_timing if timing else last_frame - first_frame + 1}.get(kind, summary.get(kind))
        exact = kind in ("sections", "shots", "drawings", "frames")
        if value != true if exact else not close(value, true):
            what = f"{timing} {kind}" if timing and kind in (*NEEDS_TIMING, "frames") else kind.replace("_", " ")
            raise Wrong(f"{where}: {what} is {true}, not {value:g}.")

    # Simple facts that come with the place it talks about, such as when the shot starts and how long it is
    explained |= {first_frame, last_frame, last_frame - first_frame + 1, summary["start_second"], summary["seconds"]}
    if kind in ("changes", "longest") and start is not None:
        explained.add(round(start / report["fps"], 2))
    if kind in ("longest", "timing") and start is not None and end is not None:
        explained |= {end - start + 1, round((end - start + 1) / report["fps"], 2)}
        explained.add(sum(s["drawings"] for s in tools.describe(report, start, end)[1]))
    if kind == "sections" or kind == "frames" and timing:  # listing where those sections are is fine too
        explained |= {frame for s in same for frame in (s["start_frame"], s["end_frame"])}
    length = {last_frame - first_frame + 1}
    if kind == "frames" and timing:
        length.add(on_timing)
    if start is not None and end is not None:
        length.add(end - start + 1)
    if start is not None and 0 <= start <= last:  # how long the drawing at that frame stays
        first, until = drawing_at(report, start)
        explained |= {first, until, until - first + 1}
        length.add(until - first + 1)
    return explained, length


def check_ranges(answer, clips):
    """Catch 'frames 54-79 are on ones' in the text itself, even if the list says something else.

    Only sentences that tie a range directly to a timing count, so "at frame 104 it is on ones, in a shot
    of frames 80 to 126" is left alone.
    """
    problems = []
    said = [(m[1], m[2], m[3]) for m in RANGE_THEN_TIMING.finditer(answer)]
    said += [(m[2], m[3], m[1]) for m in TIMING_THEN_RANGE.finditer(answer)]
    for start, end, timing in said:
        claim = {"kind": "timing", "timing": timing.lower(), "start_frame": int(start), "end_frame": int(end)}
        reasons = []
        for clip in clips:
            try:
                check_claim({"clip": clip, **claim})
                break
            except Wrong as wrong:
                reasons.append(str(wrong))
        else:
            problems += reasons[:1]
    return problems


def check(answer, claims, question=""):
    """Everything wrong with an answer, as sentences the agent can act on. An empty list means it passed."""
    problems, explained, clips = [], {24}, []
    lengths = set()  # how many frames things last, which is not the same as a frame's number
    for claim in claims or []:
        try:
            numbers, length = check_claim(claim)
            explained |= numbers
            lengths |= length
        except Wrong as wrong:
            problems.append(str(wrong))
            explained |= {claim[k] for k in ("shot", "start_frame", "end_frame", "value") if claim.get(k) is not None}
        if claim.get("clip") and claim["clip"] not in clips:
            clips.append(claim["clip"])
    # "What happens at frame 101?" The drawing on that frame can be described too
    for clip in clips:
        for frame in map(int, re.findall(r"\bframe\s+(\d{1,6})\b", question, re.I)):
            try:
                report = tools.load(str(clip))[1]
            except tools.Problem:
                continue
            if frame < report["frames"]:
                first, until = drawing_at(report, frame)
                explained |= {first, until, until - first + 1}
                lengths.add(until - first + 1)
    answer = with_digits(answer)
    problems += [p for p in check_ranges(answer, clips) if p not in problems]

    # Naming a clip that doesn't exist is only fine when saying that it's missing
    real = {name.lower() for path in tools.clip_files() for name in (path.name, path.stem)}
    for name in dict.fromkeys(FILE_NAME.findall(answer)):
        near = [part for part in re.split(r"(?<=[.!?])\s+", answer) if name in part]
        if name.lower() not in real and not any(MISSING.search(part) for part in near):
            problems.append(f"There is no clip called {name}. Tell the person that, and do not describe it.")

    # Differences between two claimed values are fine: "11.2 more per second"
    by_kind = {}
    for claim in claims or []:
        if claim.get("value") is not None:
            by_kind.setdefault(claim.get("kind"), []).append(claim["value"])
    for values in by_kind.values():
        explained |= {round(abs(a - b), 2) for a in values for b in values}

    # The size of a clip that was named is fine to mention: "it only goes up to frame 249"
    for path in tools.clip_files():
        if re.search(rf"\b{re.escape(path.stem)}\b", f"{answer} {question}", re.I):
            report = tools.load(path.name)[1]
            explained |= {report["frames"], report["frames"] - 1, len(tools.shots_of(report))}
            lengths.add(report["frames"])

    text = SUGGESTION.sub(" ", answer)  # "Want to see frame 50 instead?" is an offer, not a fact
    for path in tools.clip_files():  # the 1 in "fight1" is a name, not a number
        text = re.sub(re.escape(path.stem) + r"(\.\w+)?", " ", text, flags=re.I)
    # "90 frames" must be a length. Frames 0 to 90 are 91 frames, an easy mistake to make
    for said in dict.fromkeys(re.findall(r"(?<!frame )(?<!frames )(?<!to )(?<![\w.-])(\d+)[\s-]frames?\b", text)):
        if int(said) > 5 and int(said) in explained - lengths:
            problems.append(f"The answer says {said} frames, but nothing you listed is {said} frames long. "
                            "Frames 0 to 90 are 91 frames.")
    asked = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", question)}
    for said in dict.fromkeys(re.findall(r"(?<![\w.])\d+(?:\.\d+)?", text)):
        number = float(said)
        if number not in asked and not any(close(number, true) if not float(true).is_integer() else number == true
                                           for true in explained):
            problems.append(f"The answer says {said}, but no claim covers it. Add the claim, or remove the number.")
    return problems
