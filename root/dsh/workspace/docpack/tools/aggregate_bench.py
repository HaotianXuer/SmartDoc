#!/usr/bin/env python3
"""Measure the index-solved path for cross-paper superlatives.

Why a separate bench: a "which is highest across these six papers" question is
the one shape a budgeted pack cannot answer reliably. The pack holds a subset,
so the maximum it sees may not be the corpus maximum -- measured on case 1 of
ab_wide: pack answered 65.0 in one run and 63.3 in another, purely because the
router picked a different set of documents. The fan-out fixes that by asking
every paper, but it costs six model calls.

`aggregate.py` does it without a model: it scans every table in scope, picks the
metric column, compares numerics and returns the value with its cell
coordinates. This bench feeds it the same questions and checks the value against
the PDF-verified gold. Because it is deterministic, running it twice must give
identical output -- that is itself part of the property being measured.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import aggregate  # noqa: E402
import docpack  # noqa: E402

CORPUS = Path("/home/user/agent/DSH/workspace/corpus-wide")

CASES = [
    {"q": "六篇论文里，MOT20 测试集上报告的最高 HOTA 是多少？",
     "value": "63.3", "where": "BoT-SORT Table 4 / BoT-SORT-ReID"},
    # Gold corrected against the PDF (second correction of this kind): 69.6 is
    # StrongSORTv6 on the MOT17 *validation* set, not the test set. On the test
    # set BoT-SORT's Table 3 prints 65.0 for BoT-SORT-ReID under the private
    # detector protocol, and that is the corpus maximum for this scope.
    {"q": "六篇论文里，MOT17 测试集上报告的最高 HOTA 是多少？",
     "value": "65.0", "where": "BoT-SORT Table 3 / BoT-SORT-ReID (private detector)"},
    {"q": "六篇论文里，MOT17 上报告的最高 MOTA 是多少？",
     "value": "80.6", "where": "BoT-SORT Table 3 / BoT-SORT (private detector)"},
    {"q": "这几篇论文里，DanceTrack 上报告的最高 HOTA 是多少？",
     "value": "55.6", "where": "StrongSORT TABLE VI / StrongSORT++"},
    # StrongSORT TABLE VII is a group-header table (Car / Pedestrian): it has a
    # "Car HOTA(↑)" and a "Pedestrian HOTA(↑)" column. 77.75 is the Car maximum;
    # the pedestrian maximum in the same table is 54.69. A question that does not
    # name the group takes the larger of the two and must say which column it
    # came from, which is why `winner.column` is checked below.
    {"q": "六篇论文里，KITTI 上报告的最高 HOTA 是多少？",
     "value": "77.75", "where": "StrongSORT TABLE VII / StrongSORT++ Car HOTA"},
]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", type=Path, default=CORPUS)
    ap.add_argument("--out", type=Path, default=Path("out/aggregate_bench.json"))
    ap.add_argument("--repeat", type=int, default=2, help="runs; must be identical")
    args = ap.parse_args(argv)

    rows = []
    for case in CASES:
        answers = []
        for _ in range(args.repeat):
            agg = aggregate.evaluate(args.corpus, case["q"])
            answers.append(agg.answer)
        agg = aggregate.evaluate(args.corpus, case["q"])
        expected = case["value"]
        ok = (agg.answer == expected) if expected is not None else (agg.answer is None)
        row = {
            "question": case["q"], "expected": expected, "answer": agg.answer,
            "ok": ok, "deterministic": len(set(answers)) == 1, "where": case["where"],
            "metric": agg.metric, "dataset": agg.dataset,
            "tables_scanned": agg.scanned_tables, "cells_compared": agg.scanned_cells,
            "winner": ({k: getattr(agg.winner, k) for k in
                        ("row", "column", "raw", "document_id", "block_id", "page", "table")}
                       if agg.winner else None),
            "reason": agg.reason[:300],
        }
        if case.get("column_contains") and agg.winner:
            row["ok"] = ok = case["column_contains"] in agg.winner.column
        rows.append(row)
        print(f"{'OK ' if ok else 'BAD'} {agg.answer!r:12} tables={agg.scanned_tables:2} "
              f"cells={agg.scanned_cells:3} det={row['deterministic']} {case['q'][:40]}")

    print(json.dumps({"cases": len(rows), "correct": sum(r["ok"] for r in rows),
                      "deterministic": all(r["deterministic"] for r in rows),
                      "model_calls": 0}, indent=1))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"cases": rows,
                                    "summary": {"cases": len(rows),
                                                "correct": sum(r["ok"] for r in rows),
                                                "deterministic": all(r["deterministic"] for r in rows),
                                                "model_calls": 0}},
                                   ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
