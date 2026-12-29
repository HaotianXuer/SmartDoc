#!/usr/bin/env python3
"""Re-align the three block layers after a text repair.

The corpus keeps the same block in three places:

  papers/<doc>/blocks.jsonl   text + type + bbox + source   <- repair target
  papers/<doc>/sections.jsonl same blocks + section_path/role
  indexes/search.sqlite3      blocks table + blocks_fts     <- what retrieval reads

`fix_group_headers.py` rewrites `blocks.jsonl` and the sqlite row, but not
`sections.jsonl`. That file is what `build_search_index()` reads *first*
(`read_jsonl(sections.jsonl) or read_jsonl(blocks.jsonl)`), so the next index
rebuild would quietly restore the broken table headers the fix had removed.
Drift observed before this tool ran: 3 tables across 2 documents.

`blocks.jsonl` is the text authority; `sections.jsonl` supplies section
metadata. Empty-text blocks are *not* pushed into sqlite: the indexer skips them
(`if not text: continue`) and inserting them would add rows retrieval can never
return - OC-SORT alone has 15 such blocks, the corpus 47.

Idempotent: a second run reports zero drift.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

DEFAULT_CORPUS = Path("/home/user/agent/DSH/workspace/paperweave-trial")


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ap.add_argument("--doc", action="append", default=[])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", type=Path, default=Path("out/sync_layers.json"))
    ap.add_argument("--include-figures", action="store_true",
                    help="index figure blocks that have a vision description but no caption")
    ap.add_argument("--include-charts", action="store_true",
                    help="append cached chart readings ([chart] ...) to block text")
    args = ap.parse_args(argv)

    corpus = args.corpus
    figure_text = {}
    if args.include_figures:
        for path in sorted((corpus / "papers").glob("*/figure_text.jsonl")):
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    if (row.get("description") or "").strip():
                        figure_text[row["block_id"]] = row["description"].strip()

    chart_text = {}
    if args.include_charts:
        path = corpus / "chart_text.jsonl"
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    if (row.get("text") or "").strip():
                        chart_text[row["block_id"]] = row["text"].strip()

    targets = ([corpus / "papers" / d for d in args.doc] if args.doc
               else sorted((corpus / "papers").glob("doc_*")))
    conn = sqlite3.connect(corpus / "indexes" / "search.sqlite3")
    report = []

    for paper in targets:
        blocks = read_jsonl(paper / "blocks.jsonl")
        sections = read_jsonl(paper / "sections.jsonl")
        if not blocks:
            continue
        sec_by_id = {b["block_id"]: b for b in sections}

        merged: list[dict] = []
        text_drift = 0
        for block in blocks:
            old = sec_by_id.get(block["block_id"])
            row = dict(block)
            if old is not None:
                row["section_path"] = old.get("section_path") or block.get("section_path") or []
                row["section_role"] = (old.get("section_role")
                                       or block.get("section_role") or "unknown")
                if old.get("text") != block["text"]:
                    text_drift += 1
            else:
                row.setdefault("section_path", block.get("section_path") or [])
                row.setdefault("section_role", block.get("section_role") or "unknown")
            merged.append(row)
        orphan_sections = [b for b in sections if b["block_id"] not in
                          {x["block_id"] for x in blocks}]

        sqlite_drift = 0
        sqlite_new = 0
        skipped_empty = 0
        for block in blocks:
            # 44 of the 65 figure blocks in the six-paper corpus are crops with
            # no caption: their text is empty, so the indexer skips them and the
            # vision description that vlm_caption.py produced is unreachable by
            # retrieval. Writing the description in as the block's text makes
            # them searchable; the caption, when present, stays first.
            described = figure_text.get(block["block_id"])
            if described and "[visual]" not in (block.get("text") or ""):
                block = dict(block, text=(block.get("text") or "").strip()
                             + f"\n[visual] {described}")
            read = chart_text.get(block["block_id"])
            if read and "[chart]" not in (block.get("text") or ""):
                block = dict(block, text=(block.get("text") or "").strip()
                             + f"\n[chart] {read}")
            if not block["text"].strip():
                skipped_empty += 1
                continue
            row = conn.execute("select id, text from blocks where block_id=?",
                               (block["block_id"],)).fetchone()
            if row is None:
                sqlite_new += 1
                if args.dry_run:
                    continue
                conn.execute(
                    "insert into blocks(work_id, document_id, block_id, title, section, "
                    "page_index, text) values (?,?,?,?,?,?,?)",
                    (block.get("document_id", ""), block.get("document_id", ""),
                     block["block_id"], "", " > ".join(block.get("section_path") or []),
                     block.get("page_index", -1), block["text"]))
                new_id = conn.execute("select id from blocks where block_id=?",
                                      (block["block_id"],)).fetchone()[0]
                conn.execute("insert into blocks_fts(rowid, title, section, text) "
                             "select id, title, section, text from blocks where id=?",
                             (new_id,))
            elif row[1] != block["text"]:
                sqlite_drift += 1
                if args.dry_run:
                    continue
                conn.execute("update blocks set text=? where id=?", (block["text"], row[0]))
                conn.execute("delete from blocks_fts where rowid=?", (row[0],))
                conn.execute("insert into blocks_fts(rowid, title, section, text) "
                             "select id, title, section, text from blocks where id=?",
                             (row[0],))

        if not args.dry_run:
            (paper / "sections.jsonl").write_text(
                "".join(json.dumps(b, ensure_ascii=False) + "\n" for b in merged),
                encoding="utf-8")

        report.append({
            "document_id": paper.name,
            "blocks": len(blocks),
            "sections_before": len(sections),
            "sections_after": len(merged),
            "text_drift": text_drift,
            "sqlite_text_drift": sqlite_drift,
            "sqlite_missing": sqlite_new,
            "skipped_empty": skipped_empty,
            "orphan_sections": len(orphan_sections),
            "dry_run": args.dry_run,
        })

    if args.dry_run:
        conn.rollback()
    else:
        conn.commit()
    conn.close()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
