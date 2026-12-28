"""Tries to fool the claim checker with right and wrong answers. It needs no Gemini and no clips:

  python -m tests.test_checker
"""
from pathlib import Path

from lens import checker, scenes, tools
from lens.agent import thinking_aloud
from lens.timing import find_sections


def made_up_clip(name, starts, gaps):
    """A pretend clip where we decide the timing, so we know every right answer."""
    new, frame = [], 0
    for gap in gaps:
        frame += gap
        new.append(frame)
    return Path(name), {"clip": name, "fps": 24.0, "frames": frame, "new_drawings": new[:-1],
                        "shot_starts": starts, "notes": [], "sections": find_sections([], frame)}


# punch.mp4: shot 1 is frames 0-23 on twos. Shot 2 is 24-31 on twos, then 32-47 on ones.
# calm.mp4:  one shot. 0-23 hold, 24-35 threes, 36-45 hold.
CLIPS = {"punch": made_up_clip("punch.mp4", [0, 24], [2] * 16 + [1] * 16),
         "calm": made_up_clip("calm.mp4", [0], [24, 3, 3, 3, 3, 10])}


def pretend_load(name):
    key = name.strip().lower().removesuffix(".mp4")
    if key not in CLIPS:
        raise tools.Problem(f"There is no clip called '{name}'.")
    return CLIPS[key]


# In punch, Aki is on screen in frames 0-11 and 24-35, which is 24 of 48. Ben is there from frame 12 to the end, and Cal is always there.
AKI, BEN, CAL = [*range(12), *range(24, 36)], range(12, 48), range(48)


def pretend_scene(name):
    path, report = pretend_load(name)
    if path.stem != "punch":
        raise tools.Problem(f"Nobody has noted who is on screen in {path.name}.")
    here = {"seen": "clearly", "doing": "fighting", "expression": "angry"}
    return path, report, [{who: here for who, when in (("Aki", AKI), ("Ben", BEN), ("Cal", CAL)) if f in when} for f in range(48)]


def c(clip, kind, **rest):
    return {"clip": clip, "kind": kind, **rest}


RIGHT = [
    ("a count", "punch has 32 drawings.", [c("punch", "drawings", value=32)]),
    ("a rounded number", "Shot 2 runs at about 20 drawings per second.", [c("punch", "drawings_per_second", shot=2, value=20)]),
    ("where the timing changes", "In shot 2 it switches to ones at frame 32.", [c("punch", "changes", shot=2, start_frame=32, timing="ones")]),
    ("a frame range", "Frames 32 to 47 are on ones.", [c("punch", "timing", start_frame=32, end_frame=47, timing="ones")]),
    ("a comparison", "Shot 2 has 20.0 drawings per second against 12.0 in shot 1, which is 8 more.",
     [c("punch", "drawings_per_second", shot=2, value=20), c("punch", "drawings_per_second", shot=1, value=12)]),
    ("the longest hold", "She is frozen for the first second, frames 0-23.", [c("calm", "longest", start_frame=0, end_frame=23, timing="hold")]),
    ("no holds at all", "There are 0 holds in punch.", [c("punch", "sections", timing="hold", value=0)]),
    ("explaining a term", "On twos means each drawing stays for two frames, so 12 a second at 24 frames per second.",
     [c("punch", "drawings_per_second", shot=1, value=12)]),
    ("anime chat, no facts", "Goku wins for me! Want to know why the punch feels fast?", []),
    ("repeating the question's number", "I can't find frame 5000 in that clip.", [], "What is in frame 5000 of punch?"),
    ("saying a clip is missing", "I don't have sasuke.mp4. Want to try punch.mp4 instead?", []),
    ("a missing clip, then a real one", "There is no sasuke.mp4 here, but punch.mp4 has 32 drawings.", [c("punch", "drawings", value=32)]),
    ("no holds, said in a sentence", "There are no holds in punch! From frame 0 to 47 it keeps moving without any frozen poses.",
     [c("punch", "sections", timing="hold", value=0)]),
    ("a claim that only gives a place", "Shot 2 covers frames 24 to 47.", [c("punch", "frames", shot=2, start_frame=24, end_frame=47)]),
    ("a length and a place", "The hold lasts 24 frames, from frame 0 to frame 23.", [c("calm", "longest", start_frame=0, end_frame=23, timing="hold")]),
    ("the second longest", "The second longest hold is frames 36 to 45, so 10 frames.",
     [c("calm", "longest", start_frame=36, end_frame=45, timing="hold", rank=2)]),
    ("listing where the holds are", "calm has 2 holds, from frame 0 to 23 and 36 to 45.", [c("calm", "sections", timing="hold", value=2)]),
    ("a mix of timings over a range", "punch covers frames 0 to 47, mixing parts on ones with twos.", [c("punch", "drawings", value=32)]),
    ("a timing at one frame, then the range", "It changes to on ones at frame 32, spanning frames 24 to 47.",
     [c("punch", "changes", shot=2, start_frame=32, timing="ones")]),
    ("offering another frame", "Frame 5000 does not exist. Would you like to see frame 40 instead?", [], "What is in frame 5000 of punch?"),
    ("how many frames are on one timing", "32 frames of it are on twos, from frame 0 to 31.",
     [c("punch", "frames", value=32, timing="twos")]),
    ("listing where a shot starts", "Shot 2 begins at frame 24.", [c("punch", "start_frame", shot=2, value=24)]),
    ("the size of a clip", "punch only goes up to frame 47.", [], "What is in frame 5000 of punch?"),
    ("a decimal in words", "Shot two runs at twenty point zero drawings per second.", [c("punch", "drawings_per_second", shot=2, value=20)]),
    ("numbers in words", "It has thirty-two drawings in two shots.", [c("punch", "drawings", value=32), c("punch", "shots", value=2)]),
    ("one drawing in a question about a frame", "That drawing stays from frame 26 to 27, on twos until frame 31.",
     [c("punch", "timing", start_frame=24, end_frame=31, timing="twos")], "What happens at frame 26 of punch?"),
    ("how long one drawing stays", "The drawing at frame 27 stays until frame 29, on threes until frame 35.",
     [c("calm", "timing", start_frame=27, end_frame=35, timing="threes")]),
    ("screen time", "Aki is on screen for 24 of 48 frames, about 50%.", [c("punch", "screen_frames", who="Aki", value=24)]),
    ("screen time listed as frames", "Ben gets 36 of the 48 frames.", [c("punch", "frames", who="ben", value=36)]),
    ("screen time in one shot", "In shot 2, Aki is there for 12 frames, or 50%.", [c("punch", "screen_percent", shot=2, who="Aki", value=50)]),
    ("screen time in seconds", "Ben is on screen for 1.5 seconds.", [c("punch", "screen_seconds", who="Ben", value=1.5)]),
    ("where someone is", "Aki shows up twice, in frames 0 to 11 and frames 24 to 35.", [c("punch", "screen_frames", who="Aki", value=24)]),
    ("when someone appears", "Ben comes in at frame 12.", [c("punch", "appears", who="Ben", start_frame=12)]),
    ("someone who is there all the time", "Ben is there from frame 24 to 47.", [c("punch", "on_screen", who="Ben", shot=2)]),
    ("someone who isn't there", "Aki is gone from frame 12 to 23.", [c("punch", "off_screen", who="Aki", start_frame=12, end_frame=23)]),
    ("two people compared", "Ben gets 75% and Aki gets 50%.",
     [c("punch", "screen_percent", who="Ben", value=75), c("punch", "screen_percent", who="Aki", value=50)]),
    ("screen time next to timing", "Aki has 24 of 48 frames, and shot 2 runs at 20 drawings per second.",
     [c("punch", "screen_frames", who="Aki", value=24), c("punch", "drawings_per_second", shot=2, value=20)]),
    ("a name with the in front", "The Aki is on screen for 24 of 48 frames, or 50%.", [c("punch", "screen_frames", who="the Aki", value=24)]),
    ("screen time with the first and last frame", "Aki has 24 of 48 frames, about 50%, from frame 0 to 35.",
     [c("punch", "screen_frames", who="Aki", value=24, start_frame=0, end_frame=35)]),
    ("screen percent with the first and last frame", "Aki has 24 of 48 frames, about 50%, from frame 0 to 35.",
     [c("punch", "screen_percent", who="Aki", value=50, start_frame=0, end_frame=35)]),
    ("a clip as long as someone else's screen time", "Cal has all 48 of 48 frames. Aki has 24 of 48 frames.",
     [c("punch", "screen_frames", who="Cal", value=48), c("punch", "screen_frames", who="Aki", value=24)]),
    ("a number sent as text", "Aki is on screen for 24 of 48 frames.", [c("punch", "screen_frames", who="Aki", value="24")]),
    ("no notes on the clip", "I only know the timing of calm, so I can't say who is in it.", []),
]
WRONG = [
    ("the wrong screen time", "Aki is on screen for 30 frames.", [c("punch", "screen_frames", who="Aki", value=30)]),
    ("the wrong screen percent", "Aki gets 60%.", [c("punch", "screen_percent", who="Aki", value=60)]),
    ("someone else's screen time", "Aki gets 75%.", [c("punch", "screen_percent", who="Aki", value=75)]),
    ("two people swapped", "Ben is on screen for 50% of it. Aki has 75%.",
     [c("punch", "screen_percent", who="Ben", value=75), c("punch", "screen_percent", who="Aki", value=50)]),
    ("screen time with an empty list", "Aki is on screen for 24 frames.", []),
    ("a shot's length used as screen time", "Aki is there for all 24 frames of shot 2.", [c("punch", "on_screen", who="Aki", shot=2)]),
    ("appearing at the wrong frame", "Ben comes in at frame 24.", [c("punch", "appears", who="Ben", start_frame=24)]),
    ("someone said to be gone who is there", "Aki is gone in shot 1.", [c("punch", "off_screen", who="Aki", shot=1)]),
    ("someone who isn't in the clip", "Goku is on screen for 24 frames.", [c("punch", "screen_frames", who="Goku", value=24)]),
    ("a clip without notes", "Aki is on screen for 24 frames.", [c("calm", "screen_frames", who="Aki", value=24)]),
    ("screen time without a name", "Someone is there for 24 frames.", [c("punch", "screen_frames", value=24)]),
    ("a wrong percent with the first and last frame", "Aki has 60%, from frame 0 to 35.",
     [c("punch", "screen_percent", who="Aki", value=60, start_frame=0, end_frame=35)]),
    ("the clip's percent for only a part of it", "Aki has 50% of frames 0 to 30.",
     [c("punch", "screen_percent", who="Aki", value=50, start_frame=0, end_frame=30)]),
    ("words where a number belongs", "Aki has 24 frames.", [c("punch", "screen_frames", who="Aki", value="many")]),
    ("words where a frame belongs", "Aki is on screen.", [c("punch", "on_screen", who="Aki", start_frame="a", end_frame=[3])]),
    ("a value that is not a number", "Aki has 24 frames.", [c("punch", "screen_frames", who="Aki", value=float("nan"))]),
    ("a name that is not text", "Aki has 24 frames.", [c("punch", "screen_frames", who={"a": 1}, value=24)]),
    ("the wrong stretch", "Aki is there for 50%, from frame 5 to 11.", [c("punch", "screen_percent", who="Aki", value=50)]),
    ("the wrong end of one drawing", "That drawing stays from frame 26 to 29, on twos until frame 31.",
     [c("punch", "timing", start_frame=24, end_frame=31, timing="twos")], "What happens at frame 26 of punch?"),
    ("one drawing, but nothing measured", "That drawing stays until frame 27.", [], "What happens at frame 26 of punch?"),
    ("the wrong length of one drawing", "The drawing at frame 27 stays for 7 frames, on threes until frame 35.",
     [c("calm", "timing", start_frame=27, end_frame=35, timing="threes")]),
    ("a wrong count", "punch has 40 drawings.", [c("punch", "drawings", value=40)]),
    ("a count that is off by one", "punch has 33 drawings.", [c("punch", "drawings", value=33)]),
    ("the wrong shot's number", "Shot 1 runs at 20 drawings per second.", [c("punch", "drawings_per_second", shot=1, value=20)]),
    ("ones instead of twos", "Shot 1 is on ones.", [c("punch", "timing", shot=1, timing="ones")]),
    ("only partly true", "Shot 2 is all on ones.", [c("punch", "timing", shot=2, timing="ones")]),
    ("the wrong frame", "It switches to ones at frame 36.", [c("punch", "changes", shot=2, start_frame=36, timing="ones")]),
    ("not the longest hold", "The longest hold is frames 36-45.", [c("calm", "longest", start_frame=36, end_frame=45, timing="hold")]),
    ("a clip that doesn't exist", "naruto has 50 drawings.", [c("naruto", "drawings", value=50)]),
    ("a shot that doesn't exist", "Shot 7 has 10 drawings.", [c("punch", "drawings", shot=7, value=10)]),
    ("frames past the end", "Frames 40-90 are on ones.", [c("punch", "timing", start_frame=40, end_frame=90, timing="ones")]),
    ("a number it didn't list", "punch has 32 drawings, and shot 2 has 29.", [c("punch", "drawings", value=32)]),
    ("facts with an empty list", "The clip runs at 14.7 drawings per second.", []),
    ("a true list but a false sentence", "Frames 24-47 are on ones.",
     [c("punch", "drawings", start_frame=24, end_frame=47, value=20)]),
    ("a missing value", "punch has many drawings.", [c("punch", "drawings")]),
    ("a real clip's number for a fake clip", "Yuji's fight in sasuke.mp4 has 48 frames!", [c("punch", "frames", value=48)]),
    ("a wrong number in words", "Shot 2 has nineteen drawings.", [c("punch", "timing", shot=1, timing="twos")]),
    ("counting frames wrong by one", "punch has 47 frames.", [c("punch", "frames", value=47)]),
    ("an end frame used as a length", "It's a single 47 frame clip.", [c("punch", "frames", start_frame=0, end_frame=47)]),
    ("the same mistake next to a true claim", "The single 47 frame clip is mostly on twos.", [c("punch", "mostly", timing="twos")]),
    ("calling the second longest the longest", "The longest hold is frames 36 to 45.",
     [c("calm", "longest", start_frame=36, end_frame=45, timing="hold")]),
    ("a wrong place in a list of holds", "calm has 2 holds, from frame 0 to 23 and 30 to 45.", [c("calm", "sections", timing="hold", value=2)]),
    ("timing first, then the wrong range", "It is all on ones from frame 24 to 47.", [c("punch", "drawings", start_frame=24, end_frame=47, value=20)]),
    ("too many frames on one timing", "40 frames are on twos.", [c("punch", "frames", value=40, timing="twos")]),
    ("the wrong start of a shot", "Shot 2 begins at frame 30.", [c("punch", "start_frame", shot=2, value=30)]),
    ("a wrong decimal in words", "Shot two runs at twenty-one point five drawings per second.", [c("punch", "drawings_per_second", shot=2, value=20)]),
    ("a wrong range in words", "Frames twenty-four to forty-seven are on ones.", [c("punch", "drawings", start_frame=24, end_frame=47, value=20)]),
    ("a place that doesn't exist", "It covers frames 60 to 90.", [c("punch", "frames", start_frame=60, end_frame=90)]),
    ("a vague number in words", "The fight has over a hundred frames!", []),
]


# Gemini sometimes writes its plan instead of an answer. The first one really happened on the website
PLANS = [
    'The user just said "Hhm", which is a greeting or casual opener, not a question about animation.',
    "Since I only talk about animation, I should say one friendly sentence about it.",
    "The person is asking who would win, so I will decline.",
]
REAL_ANSWERS = [
    "Hi there! Want to know why shot 1 of jjk-1 feels so fast?",
    "I only talk about animation, so I can't say who would win.",
    "At frame 101 the person in the wide hat appears.",
    "Actually, she isn't in every frame.",
]


def results():
    kept = tools.load, tools.clip_files, scenes.load
    tools.load, tools.clip_files = pretend_load, lambda: [path for path, _ in CLIPS.values()]
    scenes.load = pretend_scene
    try:
        for should_pass, cases in ((True, RIGHT), (False, WRONG)):
            for name, answer, claims, *question in cases:
                problems = checker.check(answer, claims, *question)
                yield should_pass, name, problems, should_pass == (not problems)
    finally:
        tools.load, tools.clip_files, scenes.load = kept
    for words in REAL_ANSWERS:
        found = thinking_aloud(words)
        yield True, f"a real answer: {words[:45]}...", [found] if found else [], not found
    for words in PLANS:
        found = thinking_aloud(words)
        yield False, f"thinking out loud: {words[:40]}...", [found] if found else [], bool(found)


def test_checker():
    for should_pass, name, problems, good in results():
        assert good, f"{name}: {problems}"


if __name__ == "__main__":
    rows = list(results())
    for wanted, title in ((True, "Right answers, which should pass"), (False, "Wrong answers, which should be caught")):
        print(f"\n{title}")
        for should_pass, name, problems, good in rows:
            if should_pass == wanted:
                print(f"  {'ok  ' if good else 'FAIL'} {name}" + (f"\n         {problems[0]}" if problems else ""))
    print(f"\n{sum(r[3] for r in rows)} of {len(rows)} correct")
