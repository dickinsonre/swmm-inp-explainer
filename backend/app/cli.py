"""Command-line entry point: `swmm-explain path/to/model.inp`."""
from __future__ import annotations

import argparse
import json
import sys

from .explainer import explain
from .parser import parse_inp_file


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Explain a SWMM5 .inp file.")
    ap.add_argument("path", help="Path to the .inp file.")
    ap.add_argument("--json", action="store_true", help="Emit raw JSON.")
    ap.add_argument("--parse-only", action="store_true",
                    help="Only run the deterministic parser (no LLM call).")
    args = ap.parse_args(argv)

    parsed = parse_inp_file(args.path)
    if args.parse_only:
        print(json.dumps(parsed.to_dict(), indent=2, default=str))
        return 0

    result = explain(parsed)
    if args.json:
        print(json.dumps({"summary": parsed.summary(), "explanation": result},
                         indent=2, default=str))
        return 0

    print(f"# {args.path}\n")
    print(result.get("one_line_summary", ""))
    print()
    print(result.get("narrative", ""))
    print("\n## Key components")
    for c in result.get("key_components", []):
        print(f"  - {c['component']}: {c['count']} — {c['notes']}")
    flags = result.get("unusual_or_flagged", [])
    if flags:
        print("\n## Flagged")
        for f in flags:
            print(f"  [{f['severity'].upper()}] {f['issue']} @ {f['where']}")
            print(f"      → {f['why_it_matters']}")
    print("\n## Suggested next steps")
    for s in result.get("suggested_next_steps", []):
        print(f"  - {s}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
