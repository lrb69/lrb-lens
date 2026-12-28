"""The claim checker: compares what the agent says with what Koma measured and who is on screen.

This is ordinary code, not another AI. The agent sends its answer with a list of claims, and we check
  1. every claim on the list against the measurements and the checked notes on who is on screen
  2. every number in the answer, so nothing can be said without being on the list
  3. every clip it names, so it can't answer about a clip that doesn't exist
"""
import math
import re

from lens import scenes, tools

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
    "screen_frames": "value is how many frames who is on screen",
    "screen_percent": "value is the percent of the frames who is on screen",
    "screen_seconds": "value is how many seconds who is on screen",
    "on_screen": "who is on screen in all of these frames",
    "off_screen": "who is in none of these frames",
    "appears": "who comes on screen at start_frame",
}
SCREEN = ("screen_frames", "screen_percent", "screen_seconds", "on_screen", "off_screen", "appears")  # these need who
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
                    "who": {"type": "string", "description": "The character, for claims about who is on screen. "
                            "Leave out start_frame and end_frame if the number is about the whole clip or shot."},
                    "rank": {"type": "integer", "description": "Only for longest: 2 is the second longest, and so on."},
                },
                "required": ["clip", "kind"],
            },
        },
    },
    "required": ["answer", "claims"],
}

MOST_CLAIMS = 60  # far more than an answer needs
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


def tidy(claims):
    """The claims with every value in the right form. Gemini sometimes sends "65" instead of 65. Anything that can't
    be used is left out, so the claim fails the check instead of stopping the answer."""
    neat = []
    for claim in claims if isinstance(claims, list) else []:
        if not isinstance(claim, dict):
            continue
        kept = {key: claim[key] for key in ("clip", "kind", "timing", "who") if isinstance(claim.get(key), str)}
        for key in ("shot", "start_frame", "end_frame", "rank", "value"):
            try:
                number = float(claim[key])
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if math.isfinite(number) and not isinstance(claim[key], bool):
                kept[key] = int(number) if number.is_integer() else number
        neat.append(kept)
    return neat[:MOST_CLAIMS]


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
    if claim.get("who") and f"screen_{kind}" in SCREEN and not timing:  # "frames" with a name means screen time
        kind = f"screen_{kind}"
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
    wider = first_frame, last_frame, where  # the whole clip or shot, even if the claim gives certain frames
    if kind not in ("changes", "longest", "appears") and start is not None:
        end = last_frame if end is None else end
        if not 0 <= start <= end <= last:
            raise Wrong(f"{path.name} has frames 0 to {last}, so {start}-{end} is not possible.")
        if number and not first_frame <= start <= end <= last_frame:
            raise Wrong(f"Shot {number} of {path.name} is frames {first_frame}-{last_frame}, not {start}-{end}.")
        first_frame, last_frame, where = start, end, f"frames {start}-{end} of {path.name}"

    if kind in SCREEN:
        try:
            numbers, length = check_screen(claim, kind, first_frame, last_frame, where, explained)
        except Wrong:
            if not from_first_to_last(claim, kind, wider):
                raise
            numbers, length = check_screen(claim, kind, *wider, explained)
        if from_first_to_last(claim, kind, wider):  # then the screen time of the whole clip or shot is fine too
            more = check_screen({**claim, "value": None}, "wider", *wider, explained)
            numbers, length = numbers | more[0], length | more[1]
        return numbers, length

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


def from_first_to_last(claim, kind, wider):
    """"Maki is there for 65 of 117 frames, from frame 11 to 106." Gemini lists 11 and 106 as the frames of the claim,
    but the 65 of 117 is about the whole clip. True if someone's first and last frame are exactly the ones given."""
    if not kind.startswith("screen_") or claim.get("start_frame") is None:
        return False
    try:
        frames = scenes.load(str(claim["clip"]))[2]
        parts = scenes.stretches(frames, scenes.find_person(frames, claim.get("who") or ""), *wider[:2])
    except tools.Problem:
        return False
    return bool(parts) and (parts[0][0], parts[-1][1]) == (claim["start_frame"], claim.get("end_frame"))


def check_screen(claim, kind, first_frame, last_frame, where, explained):
    """The same for a claim about who is on screen."""
    try:
        _, report, frames = scenes.load(str(claim["clip"]))
        who = scenes.find_person(frames, claim.get("who") or "")
    except tools.Problem as problem:
        raise Wrong(str(problem)) from problem
    time = scenes.screen_time(report, frames, who, first_frame, last_frame)
    count, total, parts = time["frames_on_screen"], time["out_of_frames"], time["on_screen"]
    there = ", ".join(f"{a}-{b}" for a, b in parts) or "none"
    value, start = claim.get("value"), claim.get("start_frame")

    if kind.startswith("screen_"):
        if value is None:
            raise Wrong(f"A '{kind}' claim needs a value.")
        true = {"screen_frames": count, "screen_percent": count / total * 100, "screen_seconds": time["seconds"]}[kind]
        if value != true if kind == "screen_frames" else not close(value, true):
            raise Wrong(f"{where}: {who} is on screen for {count} of {total} frames, which is {time['percent']}% "
                        f"and {time['seconds']} seconds, not {value:g}.")
    if kind == "on_screen" and count < total:
        raise Wrong(f"{who} is not on screen in all of {where}, only in frames {there}.")
    if kind == "off_screen" and count:
        raise Wrong(f"{who} is on screen in {where}, in frames {there}.")
    if kind == "appears" and start not in [a for a, _ in parts]:
        raise Wrong(f"{who} does not come on screen at frame {start}. In {where} they are in frames {there}.")

    # Everything else about this person's screen time in the same place is fine to mention too
    explained |= {first_frame, last_frame, total, count, total - count, time["percent"], time["seconds"],
                  round(count / total * 100, 1), round(total / report["fps"], 2)}
    explained |= {frame for part in parts for frame in part}
    if kind != "off_screen":
        explained.add(len(parts))
    return explained, {total, count, total - count, *(b - a + 1 for a, b in parts)}


def check_names(answer, claims, own):
    """Catch the right number given to the wrong person, such as Maki's 56% said about someone else.
    Own has every number that each person's claims explain, such as the length of the clip."""
    numbers = {}
    for claim in claims:
        if claim.get("who") and claim.get("value") is not None:
            numbers.setdefault(str(claim["who"]), set()).add(float(claim["value"]))
    problems = []
    for sentence in re.split(r"(?<=[.!?;])\s+", answer):
        named = [who for who in numbers if re.search(rf"\b{re.escape(who)}\b", sentence, re.I)]
        if len(named) != 1:
            continue  # with two names, the order of the words decides who is who, so leave it alone
        others = set().union(*(n for who, n in numbers.items() if who != named[0]))
        others -= numbers[named[0]] | {float(n) for n in own.get(named[0], ())}
        for said in re.findall(r"(?<![\w.])(\d+(?:\.\d+)?)(?=%| percent| frames?\b| seconds?\b)", sentence):
            if float(said) in others:
                problems.append(f"The answer gives {said} to {named[0]}, but in your claims it belongs to someone else.")
    return problems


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
    claims = tidy(claims)
    problems, explained, clips = [], {24}, []
    own = {}  # the numbers that belong to each person
    lengths = set()  # how many frames things last, which is not the same as a frame's number
    for claim in claims or []:
        try:
            numbers, length = check_claim(claim)
            explained |= numbers
            lengths |= length
            own.setdefault(str(claim.get("who")), set()).update(numbers)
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
    problems += check_names(answer, claims or [], own)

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
