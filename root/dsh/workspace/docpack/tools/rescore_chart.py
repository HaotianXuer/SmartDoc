#!/usr/bin/env python3
"""Re-apply the chart-reading rules to a saved run, without calling the VLM.

The rules in `chart_read.py` (is this a plot? are the coordinates item
indices? do two panels' points interleave?) are cheap text checks, and they
changed several times while the first full run was being evaluated. Re-reading
65 charts would cost ~4 minutes of GPU per iteration and would make the
threshold work depend on sampling noise; re-scoring the saved answers keeps
the comparison exact.

Writes `<corpus>/chart_text.jsonl` - the file `docindex`/`sync_layers` read to
put chart numbers into the index.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import chart_read  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", type=Path, default=Path("out/chart_read_wide.json"))
    ap.add_argument("--corpus", type=Path,
                    default=Path("/home/user/agent/DSH/workspace/corpus-wide"))
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--report", type=Path, default=Path("out/chart_rescore.json"))
    args = ap.parse_args(argv)

    out = args.out or (args.corpus / "chart_text.jsonl")
    run = json.loads(args.run.read_text(encoding="utf-8"))
    rows, kept, dropped = [], [], []
    for row in run["rows"]:
        if not chart_read.looks_like_plot(row.get("description", ""), row.get("caption", "")):
            dropped.append({"block_id": row["block_id"],
                            "why": "not a plot per description",
                            "points_discarded": len(row.get("points") or [])})
            continue
        verdict = chart_read.assess(row.get("points") or [], row)
        if not verdict["indexed"]:
            dropped.append({"block_id": row["block_id"], "why": verdict["confidence"],
                            "points_discarded": len(row.get("points") or [])})
            continue
        kept.append({
            "block_id": row["block_id"],
            "document_id": row["document_id"],
            "asset": row["asset"],
            "units": "",
            "points": verdict["indexed"],
            # `~` is load-bearing: these are gridline reads, and against the
            # paper's own tables they are off by up to 1.7 (mean 0.33). Without
            # the marker a model will quote "78" as if it were a table cell.
            "text": "读自图中坐标轴，约 ±1.5：" + "; ".join(
                f"{p['name']}≈({p['x']:g}, {p['y']:g})" for p in verdict["indexed"]),
        })
        rows.append(verdict)
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in kept),
                   encoding="utf-8")
    report = {"kept": len(kept), "dropped": len(dropped),
              "points": sum(len(k["points"]) for k in kept),
              "dropped_detail": dropped}
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=1),
                           encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("kept", "dropped", "points")},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
