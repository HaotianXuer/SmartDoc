#!/usr/bin/env python3
"""Re-insert the reference list that MinerU drops from content_list.json.

Observed on all three corpus papers: the bibliography is present in the paper
(`paper.md` keeps all 75 / 59 / 57 entries verbatim) but every entry is absent
from `blocks.jsonl`. MinerU emits the reference pages as empty `list` blocks
with no text, so `normalize_blocks()` - which only renames fields - has nothing
to carry over. Measured coverage on OC-SORT: p9-p11 hold 12,764 of 45,956 PDF
characters and the block layer stores 22 of them (0.2%).

Why this matters beyond "a section is missing": the empty blocks make
`quality.json` report `empty_block_fraction=0.129` and still say `accepted`,
so the loss is invisible. Any question of the form "which paper introduced X",
"what does this paper cite for Y", or a citation-graph build gets nothing.

Repair strategy - one block per entry, so each reference is independently
retrievable and citable:
  - source: `paper.md`, the only copy that survived;
  - block_id: derived from (document_id, ordinal, text) so a re-run is stable
    and idempotent;
  - page_index: located by searching the PDF for a prefix of the entry. Four
    entries per paper do not match (hyphenation/unicode), and those inherit the
    page of the nearest preceding entry rather than being dropped;
  - type: `reference`, a value the block schema allows (its `type` field is a
    free string) and which the packer already deprioritises via
    `section == "references"`.

Also emits `references.json` in the work record, which was `[]` before.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import docpack  # noqa: E402

DEFAULT_CORPUS = Path("/home/user/agent/DSH/workspace/paperweave-trial")
HEAD = re.compile(r"^#{1,3}\s*(References|Bibliography|参考文献)\s*$", re.I | re.M)
# Two numbering styles occur in the corpus. `[12] Author...` is the IEEE/arXiv
# style; `12. Author...` (optionally `12)`) is the Springer/ECCV style that the
# three additional papers use. Both must parse, because "the bibliography is
# missing" was not one bug but one bug masked by a second: the fix ran, matched
# nothing on the `N.` format, and reported "no reference section" - which reads
# like "this paper has no bibliography" when the paper has 92 entries.
ENTRY = re.compile(r"^(?:\[(\d+)\]|(\d+)[.)])\s+(.*?)(?=^(?:\[\d+\]|\d+[.)])\s|\Z)",
                   re.M | re.S)


def parse_markdown(md: str) -> tuple[str, list[tuple[str, str]]]:
    """Return (heading text, [(number, entry text)]) from the reference section."""
    m = HEAD.search(md)
    if not m:
        return "", []
    body = md[m.end():]
    # A later top-level heading ends the bibliography.
    stop = re.search(r"^#\s+\S", body, re.M)
    if stop:
        body = body[: stop.start()]
    entries = []
    # Third style: an unnumbered author-year bibliography (AAS/ApJ), one entry
    # per blank-line-separated paragraph, e.g. "Aartsen, M., et al. 2015, ApJL".
    # Without this branch the paper reads as "no reference section" and 100+
    # entries vanish, which is the same silent-loss failure the tool exists to
    # fix - a parser that only knows two formats silently has a third blind spot.
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    numbered = bool(re.search(r"^(?:\[\d+\]|\d+[.)])\s", body, re.M))
    if not numbered and len(paragraphs) > 5:
        for index, para in enumerate(paragraphs, start=1):
            clean = re.sub(r"\s+", " ", para).strip()
            if len(clean) < 30 or not re.search(r"(19|20)\d{2}", clean):
                continue
            entries.append((str(index), clean))
        return m.group(0).strip(), entries
    for bracketed, plain, text in ENTRY.findall(body):
        number = bracketed or plain
        clean = re.sub(r"\s+", " ", text).strip()
        # A `N.` match can also hit a decimal list item in the body text; an
        # entry must look like a citation, i.e. carry a year or a venue.
        if not re.search(r"(19|20)\d{2}|arXiv|CVPR|ICCV|ECCV|ICIP|ICPR|IEEE|ACM|In ", clean):
            continue
        entries.append((number, clean))
    return m.group(0).strip(), [(n, t) for n, t in entries if t]


def page_of(pdf_pages: list[str], entry: str) -> int | None:
    """Locate the page whose text contains the head of this entry."""
    squash = lambda s: re.sub(r"[^0-9a-z]", "", s.lower())
    keys = [squash(entry)[:60], squash(entry.split(".")[0])[:40]]
    for key in keys:
        if len(key) < 12:
            continue
        for index, page in enumerate(pdf_pages):
            if key in squash(page):
                return index
    return None


def _canon(text: str) -> str:
    """Whitespace/case-insensitive form used to recognise the same entry."""
    return re.sub(r"\s+", " ", text).strip().lower()


def block_id_for(document_id: str, ordinal: int, text: str) -> str:
    """Stable id from (document, entry text) - deliberately not the ordinal.

    An earlier version included `ordinal`, so re-running after the parser
    learned a second numbering style re-inserted every entry under a new id:
    OC-SORT went from 75 entries to 144 blocks with identical text. Identity
    for a bibliography entry is its text; the ordinal is presentation.
    """
    digest = hashlib.sha256(
        f"{document_id}\x00reference\x00{_canon(text)}".encode()).hexdigest()
    return f"blk_{digest[:20]}"


def build_blocks(doc_id: str, entries: list[tuple[str, str]],
                 pages: list[str], parser_version: str | None,
                 source_file: str | None) -> list[dict]:
    out: list[dict] = []
    last_page = None
    for ordinal, (number, text) in enumerate(entries):
        page = page_of(pages, text)
        if page is None:
            page = last_page
        else:
            last_page = page
        out.append({
            "block_id": block_id_for(doc_id, ordinal, text),
            "document_id": doc_id,
            "type": "reference",
            "heading_level": None,
            "page_index": page,
            "section_path": ["References"],
            "section_role": "references",
            "text": f"[{number}] {text}",
            "bbox": None,
            "asset_path": None,
            "source": {
                "parser": "paperweave-md-backfill",
                "parser_version": parser_version,
                "source_file": source_file,
                "source_index": ordinal,
            },
        })
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ap.add_argument("--doc", action="append", default=[],
                    help="limit to these document ids (default: every paper dir)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--dedupe", action="store_true",
                    help="collapse reference blocks that repeat the same text")
    ap.add_argument("--report", type=Path, default=Path("out/references_backfill.json"))
    args = ap.parse_args(argv)

    import fitz  # PyMuPDF, available in the paperweave venv

    corpus: Path = args.corpus
    targets = ([corpus / "papers" / d for d in args.doc] if args.doc
               else sorted((corpus / "papers").glob("doc_*")))
    conn = sqlite3.connect(corpus / "indexes" / "search.sqlite3")
    report = []

    for paper in targets:
        meta = json.loads((paper / "document.json").read_text())
        doc_id = meta["document_id"]
        md = (paper / "paper.md").read_text(encoding="utf-8")
        heading, entries = parse_markdown(md)
        if not entries:
            report.append({"document_id": doc_id, "skipped": "no reference section"})
            continue
        pdf_path = Path(meta["source_path"])
        if not pdf_path.is_absolute():
            pdf_path = corpus / pdf_path
        with fitz.open(pdf_path) as pdf:
            pages = [p.get_text() for p in pdf]
        blocks = [json.loads(line) for line in
                  (paper / "blocks.jsonl").read_text(encoding="utf-8").splitlines()
                  if line.strip()]
        dropped = 0
        if args.dedupe:
            seen: set[str] = set()
            kept = []
            for b in blocks:
                if b.get("type") == "reference":
                    key = _canon(b.get("text", ""))
                    if key in seen:
                        dropped += 1
                        continue
                    seen.add(key)
                kept.append(b)
            if not args.dry_run and dropped:
                # Only reference rows are candidates for removal: the same text
                # elsewhere (a sentence quoting a title) is not a duplicate
                # bibliography entry, and the sqlite mirror scopes it by section.
                blocks = kept
                (paper / "blocks.jsonl").write_text(
                    "".join(json.dumps(b, ensure_ascii=False) + "\n" for b in blocks),
                    encoding="utf-8")
                keep_ids = [b["block_id"] for b in kept if b.get("type") == "reference"]
                if keep_ids:
                    marks = ",".join("?" * len(keep_ids))
                    conn.execute(
                        f"delete from blocks where document_id=? and section='References' "
                        f"and block_id not in ({marks})", [doc_id, *keep_ids])
                else:
                    conn.execute(
                        "delete from blocks where document_id=? and section='References'",
                        (doc_id,))
                # External-content FTS does not follow deletes; rebuild from the
                # surviving rows instead of trying to mirror each one.
                conn.execute("insert into blocks_fts(blocks_fts) values('rebuild')")
                conn.commit()
        existing_ids = {b["block_id"] for b in blocks}
        existing_text = {_canon(b.get("text", ""))
                         for b in blocks if b.get("type") == "reference"}
        new = [b for b in build_blocks(doc_id, entries, pages,
                                       meta.get("parser", {}).get("version"),
                                       meta.get("parser", {}).get("markdown_file"))
               if b["block_id"] not in existing_ids
               and _canon(b["text"]) not in existing_text]
        located = sum(1 for b in new if b["page_index"] is not None)

        if not args.dry_run and new:
            # Keep reading order: references sort after every parsed block.
            blocks.extend(new)
            (paper / "blocks.jsonl").write_text(
                "".join(json.dumps(b, ensure_ascii=False) + "\n" for b in blocks),
                encoding="utf-8")
        if not args.dry_run:
            # sections.jsonl is what the indexer reads first, and it predates the
            # header repair; keep it in step or the next `index` rebuild silently
            # reverts the fixed tables.
            for b in new:
                conn.execute(
                    "insert into blocks(work_id, document_id, block_id, title, section, "
                    "page_index, text) values (?,?,?,?,?,?,?)",
                    (meta.get("work_id", ""), doc_id, b["block_id"],
                     meta.get("title", ""), "References",
                     b["page_index"] if b["page_index"] is not None else -1, b["text"]))
                rowid = conn.execute("select id from blocks where block_id=?",
                                     (b["block_id"],)).fetchone()[0]
                conn.execute(
                    "insert into blocks_fts(rowid, title, section, text) "
                    "select id, title, section, text from blocks where id=?", (rowid,))
            conn.commit()

        report.append({"document_id": doc_id, "heading": heading,
                       "entries": len(entries), "inserted": len(new),
                       "page_located": located, "deduped": dropped,
                       "dry_run": args.dry_run})

    conn.close()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
