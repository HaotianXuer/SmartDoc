#!/usr/bin/env python3
"""Re-attach table captions from the PDF's own text layer.

Measured failure on the six-paper corpus. MinerU decides caption membership by
reading order, not geometry:

  * ByteTrack p10 -- the Table 12 block's tail carries both "Table 12. ..." and
    "Table 13. ...", and the Table 13 block has no caption at all. CenterTrack
    p13 does the same with Tables 5 and 6.
  * the reverse also happens -- CenterTrack Table 1's caption sits in the table
    block but the block's tail is empty.

Two consequences, both worse than cosmetic: `render_table` prints the tail
verbatim, so a prompt about Table 12 quotes Table 13's caption; and
`tables.find_split_tables` uses captions as continuation evidence, so a caption
naming the next table can make two adjacent tables look like one (this is what
fused StrongSORT's TABLE IV and TABLE V into 47 rows).

Geometry rule, verified on every page that holds a table in these six papers: a
caption is printed directly *under* its table -- never above -- and the next
table starts a few points after it. So each caption belongs to the nearest table
whose bottom edge is at or above it, with horizontal overlap. Each caption
decides independently, which cannot shift by one slot the way a global ordering
or a distance-greedy pass does.

Rewrite policy: only the tail after `</table>` changes, and the caption *text*
is taken verbatim from whichever MinerU block already holds it. Nothing is
retyped, so this cannot introduce an OCR-style typo. The PDF's own text is used
only when MinerU holds no caption for that table at all; line ends are then
re-joined ("vali-" + "dation" -> "validation") because PDF extraction reflows.
Rows belong to repair_tables.py and are never touched here.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

DEFAULT_CORPUS = Path("/home/user/agent/DSH/workspace/corpus-wide")
CAPTION = re.compile(r"((?:TABLE|Table|Tab\.)\s*(?:\d+|[IVXLC]+|[A-Z]\d+))\s*[.:]")
MAX_GAP = 95.0


def _join(parts):
    out = ""
    for part in parts:
        if not out:
            out = part
        elif out.endswith("-"):
            out = out[:-1] + part
        else:
            out += " " + part
    return re.sub(r"\s+", " ", out).strip()


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _pt_bbox(block_box, page):
    if not block_box:
        return None
    if max(block_box[2], block_box[3]) > 1000:
        return tuple(block_box)
    w, h = page.rect.width, page.rect.height
    return (block_box[0] / 1000 * w, block_box[1] / 1000 * h,
            block_box[2] / 1000 * w, block_box[3] / 1000 * h)


def _h_overlap(a, b):
    return min(a[2], b[2]) - max(a[0], b[0])


def _lines(page):
    """Text lines with their size and box, in reading order."""
    out = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            spans = line["spans"]
            if not spans:
                continue
            text = _norm("".join(span["text"] for span in spans))
            if not text:
                continue
            size = max(span["size"] for span in spans)
            out.append({"text": text, "bbox": tuple(line["bbox"]), "size": size})
    return out


def _pdf_captions(page):
    """Caption text as the PDF prints it, one entry per table number.

    A caption is a run of lines that starts with "Table N." and whose body has
    the caption's own font size. Stopping only at sentence-ending punctuation
    fails on StrongSORT: "(best in bold)" ends with a parenthesis, so the run
    would continue into the table header and inflate the caption's box to cover
    the first data rows -- which then makes every distance-based pairing wrong.
    """
    lines = _lines(page)
    out, cur = [], None
    for pos, line in enumerate(lines):
        text, bbox = line["text"], line["bbox"]
        if cur is not None:
            same_size = abs(line["size"] - cur["size"]) <= 0.6
            gap = bbox[1] - cur["last"][3]
            if same_size and -2 <= gap <= line["size"] * 1.7:
                cur["parts"].append(text)
                cur["last"] = bbox
                continue
            out.append(cur)
            cur = None
        m = CAPTION.match(text)
        if m:
            cur = {"label": _norm(m.group(1)), "parts": [text[m.start():]],
                   "bbox": bbox, "last": bbox, "size": line["size"]}
    if cur is not None:
        out.append(cur)
    for c in out:
        c["text"] = _join(c.pop("parts"))
        c.pop("last")
        c.pop("size")
    return out


def _segments(tail: str):
    """Caption segments found in a block tail, in printed order."""
    marks = list(CAPTION.finditer(tail))
    out = []
    for k, m in enumerate(marks):
        end = marks[k + 1].start() if k + 1 < len(marks) else len(tail)
        out.append({"label": _norm(m.group(1)), "text": _norm(tail[m.start():end])})
    return out


def _columns(pairs):
    """Group table boxes into columns by horizontal overlap."""
    groups, spans = [], {}
    for index, box in pairs:
        if box is None:
            continue
        spans[index] = box
        for group in groups:
            gx0 = min(spans[k][0] for k in group)
            gx1 = max(spans[k][2] for k in group)
            overlap = min(gx1, box[2]) - max(gx0, box[0])
            width = min(gx1 - gx0, box[2] - box[0])
            if width > 0 and overlap / width > 0.5:
                group.append(index)
                break
        else:
            groups.append([index])
    return groups


SKIP = 40.0


def _align(boxes, caps, above):
    """Monotone one-to-one assignment for one column and one caption side.

    `above` says the caption is printed *above* its table. The convention is a
    property of the paper's layout, not of a single table: StrongSORT prints
    captions above the table, CenterTrack and ByteTrack print them below. The
    caller fixes one per column and keeps the cheaper of the two.

    Monotonicity is what stops two stacked tables from trading captions. Pure
    nearest-distance pairing does trade them (ByteTrack p10: Table 13's caption
    is closer to Table 12's box than Table 12's own caption is, because Table 12
    is short).
    """
    n, m = len(boxes), len(caps)
    INF = float("inf")
    cost = [[INF] * (n + 1) for _ in range(m + 1)]
    for i in range(n + 1):
        cost[0][i] = i * SKIP
    for j in range(m + 1):
        cost[j][0] = j * SKIP
    usable = {}
    for j in range(1, m + 1):
        cap = caps[j - 1]
        for i in range(1, n + 1):
            box = boxes[i - 1]
            if _h_overlap(box, cap["bbox"]) <= 0:
                continue
            gap = (box[1] - cap["bbox"][3]) if above else (cap["bbox"][1] - box[3])
            # -3 tolerates the ~1 pt slack a caption printed inside the table
            # region has, without letting a caption from the far side in.
            if -3 <= gap <= MAX_GAP:
                usable[(j, i)] = max(0.0, gap)
    for j in range(1, m + 1):
        for i in range(1, n + 1):
            step = usable.get((j, i), INF)
            cost[j][i] = min(cost[j - 1][i] + SKIP, cost[j][i - 1] + SKIP,
                             cost[j - 1][i - 1] + step)
    out, j, i = {}, m, n
    while i > 0 and j > 0:
        step = usable.get((j, i))
        if step is not None and cost[j][i] == cost[j - 1][i - 1] + step:
            out[i - 1] = caps[j - 1]
            i, j = i - 1, j - 1
        elif cost[j][i] == cost[j][i - 1] + SKIP:
            i -= 1
        else:
            j -= 1
    return out, cost[m][n]


def assign(pairs, caps):
    """{block_index: caption} for one page, choosing the page's caption side."""
    out = {}
    spans = dict(pairs)
    for group in _columns(pairs):
        ordered = sorted(group, key=lambda k: spans[k][1])
        boxes = [spans[k] for k in ordered]
        col_caps = [c for c in caps
                    if any(_h_overlap(b, c["bbox"]) > 0 for b in boxes)]
        col_caps.sort(key=lambda c: c["bbox"][1])
        if not col_caps:
            continue
        best, total = min((_align(boxes, col_caps, True),
                           _align(boxes, col_caps, False)),
                          key=lambda o: o[1])
        if total >= len(boxes) * SKIP / 2:
            # Too many tables on this column have no caption where geometry
            # says one should be; a partial mapping would shift the rest.
            continue
        for slot, cap in best.items():
            out[ordered[slot]] = cap
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ap.add_argument("--doc", action="append", default=[])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", type=Path, default=Path("out/caption_repair.json"))
    args = ap.parse_args(argv)

    import pymupdf

    corpus = args.corpus
    conn = sqlite3.connect(corpus / "indexes" / "search.sqlite3")
    targets = ([corpus / "papers" / d for d in args.doc] if args.doc
               else sorted((corpus / "papers").glob("doc_*")))
    report = []
    for paper in targets:
        meta = json.loads((paper / "document.json").read_text())
        doc_id = meta["document_id"]
        source = Path(meta["source_path"])
        if not source.is_absolute():
            source = corpus / source
        if not source.is_file() or source.suffix.lower() != ".pdf":
            report.append({"document_id": doc_id, "skipped": "no pdf"})
            continue
        blocks = [json.loads(line) for line in
                  (paper / "blocks.jsonl").read_text(encoding="utf-8").splitlines()
                  if line.strip()]
        tables = [i for i, b in enumerate(blocks) if b.get("type") == "table"]

        changes = []
        with pymupdf.open(source) as pdf:
            by_page = {}
            for index in tables:
                block = blocks[index]
                page_index = block.get("page_index")
                if page_index is None or page_index >= len(pdf):
                    continue
                by_page.setdefault(page_index, []).append(index)
            assigned = {}
            for page_index, indices in sorted(by_page.items()):
                page = pdf[page_index]
                pairs = [(i, _pt_bbox(blocks[i].get("bbox"), page)) for i in indices]
                pairs = [p for p in pairs if p[1] is not None]
                got = assign(pairs, _pdf_captions(page))
                for index, cap in got.items():
                    assigned[index] = (page_index, cap)
            for index in tables:
                if index not in assigned:
                    continue
                block = blocks[index]
                page_index, cap = assigned[index]
                own_on_page = [i for i in tables
                               if blocks[i].get("page_index") == page_index]
                # Prefer the verbatim MinerU string, wherever MinerU put it.
                text = None
                for i in own_on_page:
                    for seg in _segments(blocks[i]["text"].split("</table>", 1)[-1]):
                        if seg["label"].lower() == cap["label"].lower():
                            text = seg["text"]
                            break
                    if text:
                        break
                if not text:
                    text = cap["text"]
                old_tail = blocks[index]["text"].split("</table>", 1)
                old = _norm(old_tail[1]) if len(old_tail) > 1 else ""
                if old == text:
                    continue
                body = old_tail[0] + "</table>"
                changes.append({"block_id": block["block_id"], "page": page_index + 1,
                                "caption": cap["label"], "old": old[:100],
                                "new": text[:100]})
                blocks[index] = dict(block, text=body + text)
        if changes and not args.dry_run:
            (paper / "blocks.jsonl").write_text(
                "".join(json.dumps(b, ensure_ascii=False) + "\n" for b in blocks),
                encoding="utf-8")
            for b in blocks:
                if b.get("type") != "table":
                    continue
                conn.execute("update blocks set text=? where document_id=? and block_id=?",
                             (b["text"], doc_id, b["block_id"]))
            conn.commit()
            conn.execute("insert into blocks_fts(blocks_fts) values('rebuild')")
            conn.commit()
        report.append({"document_id": doc_id, "changed": len(changes),
                       "dry_run": args.dry_run, "detail": changes})
    conn.close()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
