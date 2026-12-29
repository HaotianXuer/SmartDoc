#!/usr/bin/env python3
"""Who stopped each figure: the caption gate, the crop, the model, or our parser?

Written because the first version of the report blamed "the model invented
values" for 21 figures without checking. Re-running the four suspicious cases
with their raw replies kept showed the opposite for two of them: the model
*had* read the points, and the parser threw them away
(`label: TransCenter: (58, 50)` and the log-axis form `(10^2, 10^-5)`).

The buckets are pipeline stages in the order they run, because that is the
question a count has to answer: which stage should be fixed next.

  text-gate       the caption/description decided "not a plot" before any call
  crop            the PNG does not contain the plotted area
  model-unreadable the crop is fine, the model answered 无法读取 for every row
  fabricated      the model replied, but with coordinates it did not see
                  (uniform ladder, placeholder, fitted parameter as a point)
  low-confidence  parsed, but a shape rule rejected it (duplicates, indices)
  contradicted    real-looking, but disagrees with this paper's own tables
  no-table-row    label prints in no table; agreement cannot be checked
  verified        every label agrees with the paper's tables

`parse` no longer exists as a bucket: the two regex bugs it stood for
(`label: Name: (x, y)` and `10^-5`) are fixed, and a re-parse of the same raw
replies moves 66->62 rows, all of them into the buckets above.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chart_read  # noqa: E402

# Verified by eye against the PNG in corpus-wide (each note says what was seen).
# Keys win over the automatic bucket: only a human looking at the crop can tell
# "the model guessed" from "the crop was empty".
EYEBALL = {
    "blk_9f668f1407b4a6b4d806":
        ("crop", "PNG is the x-axis edge + body text; the plotted area is above the crop"),
    "blk_23bce397179bb74f37a3":
        ("crop", "PNG is the x-axis edge + body text; cMOTA curve not visible"),
    "blk_12214f80ebe2b35ae3aa":
        ("contradicted", "spectrum curves; model reported fit-model names as "
                         "(10^2, 1e-5) points, which is the axis scale, not the data"),
    "blk_cb990f1f0028ad65abf8":
        ("contradicted", "SED crop: legend names are right, coordinates are the "
                         "axis ticks (10^2,10^-8 -> 10^3,10^-7), not the curve"),
    "blk_5bab81af401e84498d9e":
        ("contradicted", "SED crop: same axis-ticks-as-data pattern as the "
                         "figure above it; no table row matches"),
    "blk_4f4c6a78a32a907a9603":
        ("fabricated", "crop is a tracking photo + a tiny line plot; the model "
                       "returned (0,0),(1,0),(2,0)... i.e. pixel row order"),
    "blk_96debc861e1e4907820e":
        ("no-table-row", "corner plot of posteriors; every 'label' is a fitted "
                         "parameter, so no table row can confirm or refute it"),
    "blk_b7fc17a07ca692ac55d9":
        ("contradicted", "labels are right but x advances by exactly 2.0 for 9 "
                         "rows; FairMOT is at MOTA 61.8 and was read as 68"),
    "blk_c0a6eda9117cfc88800c":
        ("contradicted", "13 labels, 6 agree with the paper, 4 are off (SOTMOT "
                         "by 3.0 on MOTA); one bad cell voids the figure"),
    "blk_0ee384f7fd7ca2549755":
        ("text-gate", "description says 'histograms' and names a bottom panel; "
                      "the crop is a genuine 5-panel count-rate plot the gate skips"),
}


def lattice(points: list[dict]) -> str | None:
    xs = sorted({p["x"] for p in points})
    gaps = [round(b - a, 6) for a, b in zip(xs, xs[1:])]
    if len(gaps) >= 6 and len(set(gaps)) == 1 and gaps[0] > 0:
        return f"x is exactly uniform (step {gaps[0]}, {len(gaps)} gaps)"
    return None


def bucket(run_row: dict, verify_row: dict | None) -> tuple[str, str]:
    """One label per figure, in the order the failure happens in the pipeline.

    The question being answered is *where* a figure stopped, so the buckets are
    the stages, not the symptoms: the caption gate, the crop, the model's reply,
    our parser, and finally the paper's own tables.
    """
    if run_row.get("skipped"):
        return "text-gate", "skipped before any model call"
    if run_row.get("error"):
        return "crop", run_row["error"]
    if verify_row is not None:
        verdict = verify_row["verdict"]
        if verdict == "verified":
            return "verified", "all labels agree with the paper's tables"
        if verdict == "unverifiable":
            return "no-table-row", "labels print in no table of this paper"
        return "contradicted", "reading disagrees with the paper's own tables"
    answers = [t.get("reply", "") for t in (run_row.get("trail") or [])]
    if any(a.count("无法读取") >= 3 for a in answers):
        # The model said, in so many words, that it could not resolve the dots.
        # A follow-up prompt that produced an axis label instead does not turn
        # that into a fabrication: nothing was ever read.
        return "model-unreadable", "the reply is 无法读取 on every row"
    confidence = run_row.get("confidence") or ""
    points = len(run_row.get("points") or [])
    if points and any(k in confidence for k in
                      ("item indices", "uniform ramp", "identical y")):
        return "fabricated", confidence
    if points:
        return "low-confidence", confidence
    return "fabricated", confidence or "no parseable row"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", type=Path, default=Path("out/chart_read_v5.json"))
    ap.add_argument("--verify", type=Path, default=Path("out/chart_verify.json"))
    ap.add_argument("--out", type=Path, default=Path("out/chart_error_attribution.json"))
    args = ap.parse_args(argv)

    run = json.loads(args.run.read_text(encoding="utf-8"))
    verify = {r["block_id"]: r for r in
              json.loads(args.verify.read_text(encoding="utf-8"))["rows"]}
    order = ["text-gate", "crop", "model-unreadable", "fabricated",
             "low-confidence", "contradicted", "no-table-row", "verified"]
    rows, summary = [], {k: 0 for k in order}
    for r in run["rows"]:
        bid = r["block_id"]
        cause, why = bucket(r, verify.get(bid))
        if bid in EYEBALL:
            cause, why = EYEBALL[bid]
        rows.append({"block_id": bid, "document_id": r.get("document_id"),
                     "cause": cause, "why": why,
                     "uniform": lattice(r.get("points") or []),
                     "points": len(r.get("points") or []),
                     "indexed": len(r.get("indexed") or [])})
        summary[cause] = summary.get(cause, 0) + 1

    assert sum(summary.values()) == len(run["rows"]), (summary, len(run["rows"]))
    args.out.write_text(json.dumps({"total": len(rows), "summary": summary,
                                    "rows": rows},
                                   ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"total": len(rows), **summary}, ensure_ascii=False))
    for cause in order:
        picked = [r["block_id"][:14] for r in rows if r["cause"] == cause]
        if picked:
            print(f"  {cause:16} {len(picked):3d}  " + ", ".join(picked[:6]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
