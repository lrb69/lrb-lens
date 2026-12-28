"""Asks Lrb the suggested questions once and saves the answers:  python -m web.save_answers

You read each answer and decide if it is good enough. Visitors then get it instantly, without using Gemini.

  y  keep it      n  ask again      s  skip it for now

Add --again to go through every question, even the ones that already have an answer. The old answer stays
unless you press y on a new one.
"""
import asyncio
import sys
import textwrap

from web.chat import CLIPS, Lrb, read_saved_answers, save_answer
from web.prepare import find_video, prepare_all


async def ask_lrb(lrb, clip, question):
    """The full answer, or None if something went wrong."""
    async for news in lrb.ask(clip=clip["id"], question=question, frame=clip["pictures"][0], earlier=[]):
        if "wait" in news:
            print(f"    Gemini asked us to slow down. Trying again in {news['wait']} seconds...", flush=True)
        if "problem" in news:
            print(f"    {news['problem']}")
        if "answer" in news:
            return news
    return None


def main():
    sys.stdout.reconfigure(errors="replace")
    prepare_all()
    done = read_saved_answers()
    to_do = [(clip, question) for clip in CLIPS.values() if find_video(clip)
             for question in clip["ask"] if "--again" in sys.argv or (clip["id"], question) not in done]
    if not to_do:
        return print("\nEvery suggested question has a saved answer. "
                     "To redo them, add --again to the command.")
    print(f"\n{len(to_do)} questions to go. This uses about 3 Gemini requests each.")
    try:
        asyncio.run(go_through(to_do, done))
        print(f"\nDone. {len(read_saved_answers())} answers are saved in web/answers.json.")
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. The answers you kept are saved.")


async def go_through(to_do, done):
    async with Lrb() as lrb:
        for number, (clip, question) in enumerate(to_do, 1):
            old = done.get((clip["id"], question))
            choice = "n"
            while choice == "n":
                print(f"\n[{number} of {len(to_do)}] {clip['label']}: {question}", flush=True)
                if old:
                    print(textwrap.indent(textwrap.fill(f"Old answer: {old['answer']}", 76), "    ") + "\n")
                news = await ask_lrb(lrb, clip, question)
                if news is None:
                    return print("\nStopped here. Run this again later to carry on from this question.")
                print(textwrap.indent(textwrap.fill(news["answer"], 76), "    "))
                print(f"    Buttons: {', '.join(j['words'] for j in news['jumps']) or 'none'}")
                if news["status"] == "warning":
                    print("    Koma couldn't confirm all of this, so it's better to ask again.")
                choice = ""
                while choice not in ("y", "n", "s"):
                    choice = input("    Keep it? y = yes, n = ask again, s = skip: ").strip().lower()[:1]
            if choice == "y":
                save_answer(clip["id"], question, news)


if __name__ == "__main__":
    main()
