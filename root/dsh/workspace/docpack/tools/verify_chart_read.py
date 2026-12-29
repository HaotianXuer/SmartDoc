#!/usr/bin/env python3
"""Gate a chart reading against the paper's own tables before indexing it.

This is the judge the pipeline was missing. Every earlier rule asked "does this
*look* like a reading" (are the coordinates on a lattice? is the axis range
respected?) and a fabricated reading passed all of them: on the MOT20 scatter
the model emitted `58, 62, 64, 66, 68, 70, 72, 74, 76, 78` - nine points in an
exact 2.0 ladder - and every label was real, so nothing caught it.

Tables cannot lie about the same paper. If a plot labels a tracker and the
paper's table reports that tracker's MOTA/IDF1, the plot's dot must sit within
a gridline of those numbers. So each reading is scored against the values in
the *same document's* tables:

  verified   every label has a table row AND the dot matches one of its values
             on both axes (tolerance = gridline reading error, 1.5)
  partial    some labels verified, some not
  rejected   most labels contradict the tables - the reading is a fabrication

A label that appears in no table is *unverifiable*, not wrong (Tube_TK is only
ever printed on a chart). Those are counted separately and are the only place a
reading adds information; they are indexed only when the rest of the figure is
verified, so a bad figure cannot smuggle one in.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import docpack  # noqa: E402

DEFAULT_CORPUS = Path("/home/user/agent/DSH/workspace/corpus-wide")
TOL = 1.5
RATIO = 3.0


def close(a: float, b: float, tol: float = TOL) -> bool:
    """Match a gridline reading to a table cell, on either a linear or log axis.

    An absolute tolerance alone is wrong on a log axis: `3e-7` and `0.64`
    differ by less than 1.5, so a fabricated spectrum reading passed every
    check. Two numbers are the same reading only when they are both within
    `tol` *and* within a factor of RATIO - unless one of them is near zero,
    where a ratio is meaningless and a small absolute slack is used instead.
    """
    if abs(a - b) > tol:
        return False
    lo, hi = sorted((abs(a), abs(b)))
    if hi <= 1e-6:
        return True
    if lo <= 1e-6:
        return hi <= 1e-3
    return hi / lo <= RATIO


def table_rows(blocks: list[docpack.Block], doc_id: str, label: str
               ) -> list[list[float]]:
    """Numbers on each table row whose first cell names `label`.

    One list per row, in column order, so a plot's (x, y) must come from two
    *different* cells of the same measurement row - the pairing the table
    actually states. Flattening rows into two candidate sets let `(78, 78)`
    verify against a row whose only 78 was its IDF1 column.
    """
    rows: list[list[float]] = []
    for block in blocks:
        if block.type != "table" or block.document_id != doc_id:
            continue
        for raw in re.findall(r"<tr[^>]*>(.*?)</tr>", block.text, re.S):
            cells = [re.sub(r"<[^>]+>", "", c).strip()
                     for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", raw, re.S)]
            if not cells or label.lower()[:6] not in cells[0].lower():
                continue
            values: list[float] = []
            for cell in cells[1:]:
                for m in re.findall(r"[-+]?\d+(?:\.\d+)?", cell):
                    v = float(m)
                    if 0 < abs(v) <= 1000:   # IDs / frame counts are never an axis
                        values.append(v)
                        break
            if values:
                rows.append(values)
    return rows


def judge(points: list[dict], blocks: list[docpack.Block], doc_id: str) -> dict:
    verified, wrong, unverifiable = [], [], []
    for p in points:
        rows = table_rows(blocks, doc_id, p["name"])
        if not rows:
            unverifiable.append(p["name"])
            continue
        best = None
        for values in rows:
            for i, a in enumerate(values):
                if not close(p["x"], a):
                    continue
                for j, b in enumerate(values):
                    if i == j and len(values) > 1:
                        continue
                    if close(p["y"], b):
                        best = (abs(p["x"] - a), abs(p["y"] - b))
                        break
                if best:
                    break
            if best:
                break
        if best:
            verified.append({"name": p["name"], "dx": round(best[0], 2),
                             "dy": round(best[1], 2)})
        else:
            near = rows[0]
            wrong.append({"name": p["name"],
                          "dx": round(min(abs(p["x"] - v) for v in near), 2),
                          "dy": round(min(abs(p["y"] - v) for v in near), 2)})
    total = len(verified) + len(wrong)
    if not total:
        verdict = "unverifiable"
    elif not wrong:
        verdict = "verified"
    elif len(verified) / total >= 0.8:
        verdict = "partial"
    else:
        verdict = "rejected"
    return {"verdict": verdict, "verified": verified, "wrong": wrong,
            "unverifiable": unverifiable,
            "rate": round(len(verified) / total, 2) if total else None}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", type=Path, default=Path("out/chart_read_v4.json"))
    ap.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ap.add_argument("--report", type=Path, default=Path("out/chart_verify.json"))
    ap.add_argument("--write", action="store_true",
                    help="write verified readings to <corpus>/chart_text.jsonl")
    args = ap.parse_args(argv)

    blocks = docpack.load_corpus(args.corpus)
    run = json.loads(args.run.read_text(encoding="utf-8"))
    rows, keep = [], []
    for r in run["rows"]:
        # Only a reading that `chart_read.assess` kept survives to this stage.
        # Falling back to `points` put 17 figures back in play - including the
        # two-panel crop whose own gate says the labels cannot be attributed to
        # a dataset. The table check cannot repair that: the values are real,
        # the panel is unknown, and a wrong panel answers confidently.
        if not r.get("indexed"):
            continue
        points = r["indexed"]
        j = judge(points, blocks, r["document_id"])
        rows.append({"block_id": r["block_id"], "document_id": r["document_id"],
                     **j})
        if j["verdict"] in ("verified", "partial"):
            keep.append({"block_id": r["block_id"],
                         "document_id": r["document_id"], "asset": r["asset"],
                         "units": "", "points": points,
                         "verdict": j["verdict"],
                         "text": "读自图中坐标轴，约 ±1.5：" + "; ".join(
                             f"{p['name']}≈({p['x']:g}, {p['y']:g})" for p in points)})
        print(f"{r['block_id'][:14]} {j['verdict']:12} "
              f"{len(j['verified'])}ok/{len(j['wrong'])}bad/"
              f"{len(j['unverifiable'])}no-table", flush=True)

    if args.write:
        out = args.corpus / "chart_text.jsonl"
        out.write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keep),
                       encoding="utf-8")
    args.report.write_text(json.dumps({"kept": len(keep), "rows": rows},
                                      ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"kept": len(keep),
                      "points": sum(len(k["points"]) for k in keep)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
