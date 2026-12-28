"""Is a team of three agents better than one? Both answer the same questions, and we count the right answers:

  python -m tests.one_or_team             asks the questions that have no result yet, so you can stop and carry on
  python -m tests.one_or_team show        only shows the results so far

The rule was agreed before anyone saw a result: the team wins only with at least 3 more right answers than one agent.
Otherwise we keep one agent, because it is simpler, faster and uses fewer requests.

Both use the same Gemini model, the same notes and the same claim checker. Saved answers are never used.
"""
import asyncio
import json
import re
import statistics
import sys
import textwrap
import time
from pathlib import Path

from lens.agent import Agent, AgentProblem
from lens.team import Team
from server import mcp
from web.chat import brief
from web.prepare import prepare_all

QUESTIONS = Path(__file__).with_name("team_questions.json")
SAVED = Path("results/one_or_team.json")
NAMES = {"one": "One agent", "team": "Team of three"}
NEEDED = 3
MOST_PER_MINUTE = 8  # Gemini's free limit is 15. One question can use several, so this leaves room


def is_right(question, text):
    """The answer must have every fact in the key, and none of the wrong ones."""
    return all(re.search(fact, text, re.I) for fact in question["must"]) and not any(
        re.search(fact, text, re.I) for fact in question["must_not"])


def read(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


async def ask(agent, question):
    chat, started = brief(agent, question["clip"], 0), time.monotonic()
    try:
        reply = await chat.ask(question["question"])
    except AgentProblem as problem:
        if "could not finish" not in str(problem) and "lost my train" not in str(problem):
            raise  # Gemini is busy or the limit is reached, which says nothing about the agents
        return {"text": str(problem), "seconds": time.monotonic() - started, "requests": chat.replies,
                "status": "no answer", "drafts": 0, "asked": []}
    return {"text": reply.text, "seconds": round(time.monotonic() - started, 1), "requests": reply.requests,
            "status": reply.status, "drafts": len(reply.drafts),
            "asked": [f"{s['tool']}: {s['inputs']['question']} -> {s['result']}" for s in reply.steps
                      if s["tool"].startswith("ask_")]}


async def run(questions, results):
    done = {(r["question"], r["who"]) for r in results}
    to_do = [q for q in questions if any((q["id"], who) not in done for who in NAMES)]
    if not to_do:
        return
    print(f"\n{len(to_do)} questions to go, about {len(to_do) * 0.7:.0f} minutes. The waits in between are for "
          "Gemini's free limit.\nYou can stop with Ctrl+C and carry on later.")
    used = []  # when each request was made
    async with Agent(server=mcp) as one, Team(server=mcp) as team:
        for place, question in enumerate(to_do, 1):
            print(f"\n[{place} of {len(to_do)}] {question['clip']}: {question['question']}", flush=True)
            # They take turns to go first, so neither always gets the busier moment
            for who in sorted(NAMES, reverse=question["id"] % 2 == 0):
                if (question["id"], who) in done:
                    continue
                while sum(time.monotonic() - t < 60 for t in used) > MOST_PER_MINUTE:
                    await asyncio.sleep(1)
                result = await ask(one if who == "one" else team, question)
                used += [time.monotonic()] * result["requests"]
                results.append({"question": question["id"], "who": who, **result})
                SAVED.parent.mkdir(exist_ok=True)
                SAVED.write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
                mark = "right" if is_right(question, result["text"]) else "WRONG"
                print(f"  {NAMES[who]}: {mark}, {result['seconds']:.1f}s, {result['requests']} request(s)", flush=True)


def show(questions, results):
    by_id = {q["id"]: q for q in questions}
    results = [r for r in results if r["question"] in by_id]
    both = {q for q in by_id if {r["who"] for r in results if r["question"] == q} == set(NAMES)}
    if not both:
        return print("There are no results yet.")
    rows = {who: [r for r in results if r["who"] == who and r["question"] in both] for who in NAMES}
    right = {who: [is_right(by_id[r["question"]], r["text"]) for r in rows[who]] for who in NAMES}

    print("\nAnswers marked wrong")
    for who in NAMES:
        for r, good in zip(rows[who], right[who]):
            if not good:
                q = by_id[r["question"]]
                print(f"  {q['id']}. {q['clip']}: {q['question']}\n     Right answer: {q['right']}")
                print(textwrap.fill(f"{NAMES[who]}: {r['text']}", 110, initial_indent=" " * 5, subsequent_indent=" " * 7))

    def line(name, value):
        print(f"  {name:<28}" + "".join(f"{str(value(who)):>16}" for who in NAMES))

    print(f"\n  {'':<28}" + "".join(f"{name:>16}" for name in NAMES.values()))
    line(f"Right, of {len(both)}", lambda who: sum(right[who]))
    for needs in ("timing", "scene", "both"):
        total = sum(by_id[q]["needs"] == needs for q in both)
        line(f"  {'needs both' if needs == 'both' else f'only {needs}'}, of {total}", lambda who: sum(
            good for r, good in zip(rows[who], right[who]) if by_id[r["question"]]["needs"] == needs))
    line("First draft had a mistake", lambda who: sum(r["drafts"] != 1 for r in rows[who]))
    line("Seconds, the middle one", lambda who: f"{statistics.median(r['seconds'] for r in rows[who]):.1f}")
    line("Requests for each question", lambda who: f"{statistics.mean(r['requests'] for r in rows[who]):.1f}")

    more = sum(right["team"]) - sum(right["one"])
    if len(both) < len(questions):
        print(f"\n{len(questions) - len(both)} questions are still to do, so there is no winner yet.")
    else:
        print(f"\nThe team has {more:+d} right answers. It needed at least +{NEEDED}, so "
              + ("the team wins." if more >= NEEDED else "we keep one agent."))


def main():
    sys.stdout.reconfigure(errors="replace")
    questions, results = read(QUESTIONS), read(SAVED)
    if "show" not in sys.argv:
        prepare_all()
        try:
            asyncio.run(run(questions, results))
        except KeyboardInterrupt:
            print("\nStopped. The results so far are saved.")
        except BaseException as error:
            while isinstance(error, BaseExceptionGroup):  # the MCP connection wraps problems in groups
                error = error.exceptions[0]
            if not isinstance(error, AgentProblem):
                raise
            print(f"\nStopped: {error}\nThe results so far are saved. Run this again later to carry on.")
    show(questions, results)


if __name__ == "__main__":
    main()
