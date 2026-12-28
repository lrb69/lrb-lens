"""Find the animation timing of a clip:  python analyze.py clips/sots_029.mp4

Uses your trained network, or the hand-written rules if you add --rules.
Saves the details in the results folder.
"""
import json
import sys
from pathlib import Path

from lens.timing import analyze


def main():
    names = [a for a in sys.argv[1:] if a != "--rules"]
    if len(names) != 1 or not Path(names[0]).exists():
        sys.exit(__doc__)
    path = Path(names[0])
    print(f"Analyzing {path.name}...")
    report = analyze(path, use_rules="--rules" in sys.argv)
    frames, sections = report["frames"], report["sections"]

    print("Decided by:", {"network": "your trained network", "rules": "hand-written rules"}[report["decided_by"]])
    print(f"\n{len(report['new_drawings']) + 1} drawings in {frames / report['fps']:.1f} seconds\n")
    share = {}
    for s in sections:
        share[s["timing"]] = share.get(s["timing"], 0) + s["end_frame"] - s["start_frame"] + 1
    for name, count in sorted(share.items(), key=lambda x: -x[1]):
        print(f"  {name:<8}{count / frames:>5.0%}")
    print("\nLongest sections:")
    for s in sorted(sections, key=lambda s: s["start_frame"] - s["end_frame"])[:6]:
        print(f"  frames {s['start_frame']}-{s['end_frame']}: {s['timing']} ({s['drawings']} drawings)")

    target = Path("results") / f"{path.stem}.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved {target}")


if __name__ == "__main__":
    main()
