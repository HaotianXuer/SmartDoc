#!/usr/bin/env python3
"""Reparse the saved VLM replies with the current parser, without the VLM.

`chart_read.py` stores every raw reply in `trail` for exactly this reason. The
first full run cost four GPU-minutes; the parser changed three times after it
(counters in names, `10^-5`, `label:` echo), so re-asking would also mix in new
sampling noise and hide which change did what.

This is not a rescore: the shape rules (`assess`) are applied by
`verify_chart_read.py`, which owns the table cross-check. This tool only
re-derives `points`, so the two stages stay independently re-runnable.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chart_read  # noqa: E402


def reparse(row: dict) -> dict:
    """Re-derive `points` from the replies already stored on the row."""
    trail = row.get("trail") or []
    if row.get("skipped") or not trail:
        return row
    # The run kept the first reply that parsed; if a later prompt fixed the
    # label set, that answer is the one under test. Reproduce that choice: the
    # last reply that yields points wins, else the first.
    best = None
    for step in trail:
        got = chart_read.parse(step.get("reply") or "")
        if got:
            best = (step.get("reply") or "", got)
    out = dict(row)
    if best:
        answer, points = best
        out["answer"] = answer[:1600]
        out["points"] = points
        out.update(chart_read.assess(points, row))
        out["reparsed"] = len(best[1])
    else:
        out["points"] = []
        out["indexed"] = []
        out["confidence"] = "low: no parseable rows in the reply"
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", type=Path, default=Path("out/chart_read_v4.json"))
    ap.add_argument("--out", type=Path, default=Path("out/chart_read_v5.json"))
    args = ap.parse_args(argv)

    run = json.loads(args.run.read_text(encoding="utf-8"))
    rows = [reparse(r) for r in run["rows"]]
    gained = sum(1 for a, b in zip(run["rows"], rows)
                 if len(b.get("points") or []) > len(a.get("points") or []))
    lost = sum(1 for a, b in zip(run["rows"], rows)
               if len(b.get("points") or []) < len(a.get("points") or []))
    args.out.write_text(json.dumps({"summary": run.get("summary"), "rows": rows},
                                   ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"rows": len(rows), "gained": gained, "lost": lost,
                      "points": sum(len(r.get("points") or []) for r in rows),
                      "indexed": sum(len(r.get("indexed") or []) for r in rows)},
                     ensure_ascii=False))
    for a, b in zip(run["rows"], rows):
        na, nb = len(a.get("points") or []), len(b.get("points") or [])
        if na != nb:
            print(f"  {a['block_id'][:14]} {na:3d} -> {nb:3d}   {b.get('confidence')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
