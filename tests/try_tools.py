"""Try every Lrb-Lens tool through MCP, the way an AI app would:

  python -m tests.try_tools                         uses test_calm.mp4 and test_fight.mp4
  python -m tests.try_tools sots_035.mp4 test_calm.mp4
"""
import asyncio
import base64
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters


def timing(s):
    parts = ", ".join(f"{name} {percent}%" for name, percent in s["percent_of_frames"].items())
    return f"{s['drawings']} drawings, {s['drawings_per_second']} per second ({parts})"


async def main(first, second):
    server = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).resolve().parent.parent / "server.py")])
    async with Client(server) as client:

        async def ask(name, **inputs):
            print(f"\n> {name}({', '.join(f'{k}={v!r}' for k, v in inputs.items())})", flush=True)
            answer = await client.call_tool(name, inputs)
            if answer.is_error:
                print("  Message:", answer.content[0].text.split(": ", 1)[-1])
                return None
            return answer

        listed = await client.list_tools()
        print("Connected. The server offers:", ", ".join(t.name for t in listed.tools))

        print("\nMeasuring a new clip can take a minute. After that it is remembered.")
        answer = await ask("analyze_clip", clip=first)
        if not answer:
            return
        report = answer.structured_content
        print(f"  {report['seconds']} seconds: {timing(report)}")
        for s in report["shots"]:
            print(f"  shot {s['shot']}: frames {s['start_frame']}-{s['end_frame']}, {timing(s)}")
        for note in report["notes"]:
            print("  Note:", note)

        if answer := await ask("get_shot", clip=first, shot=1):
            sections = answer.structured_content["sections"]
            for s in sections[:5]:
                print(f"  frames {s['start_frame']}-{s['end_frame']}: {s['timing']} ({s['drawings']} drawings)")
            if len(sections) > 5:
                print(f"  ...and {len(sections) - 5} more sections")

        if answer := await ask("find_moments", clip=first, timing="hold"):
            found = answer.structured_content
            print(f"  {found['found']} found")
            for m in found["longest_first"][:3]:
                print(f"  frames {m['start_frame']}-{m['end_frame']} ({m['frames']} frames)")

        if answer := await ask("compare_shots", clip=first, shot_a=1, shot_b=1, other_clip=second):
            result = answer.structured_content
            print(f"  a, {result['a']['clip']}: {timing(result['a'])}")
            print(f"  b, {result['b']['clip']}: {timing(result['b'])}")
            print(f"  more drawings per second: {result['more_drawings_per_second']}")

        if answer := await ask("get_frame", clip=first, frame=30):
            words, picture = answer.content
            Path("results").mkdir(exist_ok=True)
            Path("results/frame.jpg").write_bytes(base64.b64decode(picture.data))
            print(" ", words.text)
            print("  Saved the picture as results/frame.jpg")

        print("\nNow two wrong requests on purpose. Each should give a clear message, not a crash.")
        await ask("analyze_clip", clip="naruto.mp4")
        await ask("get_shot", clip=first, shot=99)
        print("\nDone.")


if __name__ == "__main__":
    names = sys.argv[1:3]
    asyncio.run(main(names[0] if names else "test_calm.mp4", names[1] if len(names) > 1 else "test_fight.mp4"))
