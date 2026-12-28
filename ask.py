"""Ask Lrb-Lens about a clip:

  python ask.py                                          chat, with follow-up questions
  python ask.py "Why does the punch in fight1 feel fast?"  one question
"""
import asyncio
import sys
import textwrap

from lens.agent import Agent, AgentProblem


def show_step(name, inputs):
    print(f"  > {name}({', '.join(f'{k}={v!r}' for k, v in inputs.items())})", flush=True)


def show_wait(seconds):
    print(f"  Gemini asked us to slow down. Trying again in {seconds} seconds...", flush=True)


async def answer(agent, question):
    try:
        reply = await agent.ask(question, show_step, show_wait)
        lines = [textwrap.fill(line, 76) for line in f"Lrb-Lens: {reply.text}".splitlines()]
        print("\n" + "\n".join(lines) + "\n")
        fixed = f" (rewritten {len(reply.drafts) - 1}x)" if len(reply.drafts) > 1 else ""
        if reply.status == "checked":
            count = len(reply.claims)
            print(f"  [Checked] {count} {'fact matches' if count == 1 else 'facts match'} the measurements{fixed}")
        elif reply.status == "warning":
            print("  [Warning] Some of this could not be confirmed:")
            for problem in reply.problems:
                print(textwrap.fill(problem, 72, initial_indent="    - ", subsequent_indent="      "))
        print(f"  ({reply.requests} Gemini requests used)\n", flush=True)
    except AgentProblem as problem:
        print(f"\n{problem}\n", flush=True)


async def main(question):
    async with Agent() as agent:
        if question:
            return await answer(agent, question)
        print('Lrb-Lens. Ask about a clip, or type "quit". A new clip can take a minute to measure.\n')
        while True:
            try:
                question = input("You: ").strip()
            except EOFError:
                return
            if question.lower() in ("quit", "exit", "q"):
                return
            if question:
                await answer(agent, question)


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    try:
        asyncio.run(main(" ".join(sys.argv[1:]).strip()))
    except AgentProblem as problem:
        sys.exit(str(problem))
    except KeyboardInterrupt:
        print("\nStopped.")
