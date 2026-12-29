#!/usr/bin/env python3
"""Recover multi-level table group headers that MinerU silently dropped.

Observed on OC-SORT Table 4. The PDF has a two-level header:

        Car                        Pedestrian
    Tracker HOTA MOTA AssA IDs Frag | HOTA MOTA AssA IDs Frag

MinerU emitted the first level as `<td colspan="4"></td><td colspan="5"></td>`:
empty text *and* spans summing to 10 across an 11-column body. The renderer
then flattened it into one header with two identical `HOTA` columns and no way
to tell which is the car number. A question about "KITTI car HOTA" gets
answered from the pedestrian column - confidently and wrongly.

The names are still on the page, so this repairs them from geometry. The bbox
in blocks.jsonl is in MinerU's own coordinate space (x up to 803 on a 612pt
page), so the table is located by its header words instead:

  1. find the line that carries the metric names (HOTA / MOTA / ...),
  2. read the text band directly above that line inside the same x extent,
  3. assign each band label to the columns from its x to the next label,
  4. prefix those header labels with the group name -> `Car HOTA`.

Qualified headers rather than restored colspans: the model reads a column name
with its group attached without reasoning about table topology, and a header
rewrite cannot desynchronise the column count the way a span rewrite can.

The rewrite is auditable (it reports before/after) and idempotent.
"""
from __future__ import annotations

import argparse
import bisect
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

METRIC = re.compile(r"^(?:HOTA|MOTA|IDF1|AssA|AssR|DetA|LocA|IDs|Frag|FP|FN|MT|ML|"
                    r"Recall|Precision|FPS|MOTP|IDSW|Rcll|Prcn)", re.I)


def html_rows(html: str) -> list[list[tuple[str, int]]]:
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        cells = []
        for attrs, body in re.findall(r"<t[dh]([^>]*)>(.*?)</t[dh]>", tr, re.S):
            span = re.search(r'colspan="(\d+)"', attrs)
            cells.append((re.sub(r"<[^>]+>", "", body).strip(),
                          int(span.group(1)) if span else 1))
        rows.append(cells)
    return rows


def flat(row: list[tuple[str, int]]) -> list[str]:
    return [text for text, span in row for _ in range(span)]


def needs_repair(html: str) -> bool:
    """A leading header row with an empty spanning cell lost a group name.

    Covers both the total-loss case (every span empty, and often the wrong span
    count too) and the partial case (three of five groups survive, two are
    blank). Anything the geometry pass cannot corroborate is left alone, so a
    false trigger costs a no-op rather than a rewrite.
    """
    rows = html_rows(html)
    if len(rows) < 3:
        return False
    first = rows[0]
    if not first:
        return False
    wide = [span for _, span in first if span > 1]
    if not wide:
        return False
    width = max(len(flat(r)) for r in rows)
    if all(text == "" for text, _ in first):
        return True
    # A partly-empty group row is only ambiguous when its spans still add up.
    # When they do not, the parser merged row labels into the band: not ours.
    if any(text == "" and span > 1 for text, span in first) and \
            sum(span for _, span in first) == width:
        # Row-label columns legitimately sit under a blank span; a group row
        # with real labels next to a blank one is the case worth repairing.
        return any(text for text, _ in first)
    return False


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _is_metric(text: str) -> bool:
    norm = _norm(text)
    return any(key in norm for key in
               ("hota", "mota", "idf1", "assa", "assr", "deta", "loca",
                "ids", "frag", "fps", "motp", "recall", "precision"))


def find_header_line(words, metric_names: list[str]) -> tuple[float, list[float]] | None:
    """x-centre of every word on the line that names the metric columns.

    PDF word baselines are not all identical for one visual line (a bold label
    can sit half a point lower), so lines are clustered with a tolerance rather
    than grouped by exact y.
    """
    ordered = sorted(words, key=lambda w: w[1])
    lines: list[list] = []
    for w in ordered:
        if lines and abs(w[1] - lines[-1][0][1]) <= 1.6:
            lines[-1].append(w)
        else:
            lines.append([w])
    want = {_norm(n) for n in metric_names if n}
    best = None
    for line in lines:
        line = sorted(line, key=lambda w: w[0])
        metrics = sum(1 for w in line if _is_metric(w[4]))
        exact = sum(1 for w in line if _norm(w[4]) in want)
        score = (min(exact, 3), metrics, -len(line))
        if best is None or score > best[0]:
            best = (score, line)
    if not best or best[0][1] < 3:
        return None
    line = best[1]
    return (line[0][1], [(w[0] + w[2]) / 2 for w in line])


def _group_for(column_centres: list[float], groups: list[tuple[float, str]],
               is_metric: list[bool]) -> list[str | None]:
    """Assign each metric column the group label whose centre is nearest.

    A group label is centred over the columns it spans, so its *centre* - not
    its left edge - decides membership: split at the midpoint between
    neighbouring labels. Leading row-label columns (Tracker, Method) belong to
    no group and are left alone.
    """
    borders = [(groups[i][0] + groups[i + 1][0]) / 2
               for i in range(len(groups) - 1)]
    out: list[str | None] = []
    for cx, metric in zip(column_centres, is_metric):
        if not metric:
            out.append(None)
            continue
        idx = bisect.bisect_right(borders, cx)
        out.append(groups[idx][1] if idx < len(groups) else None)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", type=Path, required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    corpus = args.corpus

    db = corpus / "indexes" / "search.sqlite3"
    conn = sqlite3.connect(db)
    records: dict[str, tuple[Path, dict]] = {}
    for path in sorted((corpus / "papers").glob("*/blocks.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                records[rec["block_id"]] = (path, rec)

    rows = conn.execute(
        "select block_id, document_id, page_index, text from blocks").fetchall()
    import pymupdf  # only the repair pass needs it; the predicates do not

    docs: dict[str, pymupdf.Document] = {}
    changed = []

    for block_id, doc_id, page_index, text in rows:
        if not text or "<table>" not in text or block_id not in records:
            continue
        if not needs_repair(text):
            continue
        path, rec = records[block_id]
        meta = json.loads((path.parent / "document.json").read_text())
        source = corpus / meta.get("source_path", "")
        if not source.exists():
            print(f"skip {block_id}: no source pdf")
            continue
        if doc_id not in docs:
            docs[doc_id] = pymupdf.open(source)
        page = docs[doc_id][page_index]

        table_rows = html_rows(text)
        width = max(len(flat(r)) for r in table_rows)
        metric_row = None
        for row in table_rows[1:]:
            cells = flat(row)
            if len(cells) == width and any(METRIC.match(c) for c in cells) \
                    and not any(re.fullmatch(r"[\d.,\-]+", c) for c in cells):
                metric_row = cells
                break
        if metric_row is None:
            print(f"skip {block_id}: no metric header row")
            continue

        found = find_header_line(page.get_text("words"), metric_row)
        if not found:
            print(f"skip {block_id}: header line not located on page")
            continue
        header_y, centres = found
        if len(centres) != width:
            print(f"skip {block_id}: {len(centres)} centres vs {width} columns")
            continue
        band = [w for w in page.get_text("words")
                if header_y - 18 < w[1] < header_y - 0.5]
        if not band:
            print(f"skip {block_id}: no band above header")
            continue
        if any(re.match(r"Table\s*\d", w[4]) for w in band):
            print(f"skip {block_id}: band is the caption, not group labels")
            continue
        if any(re.fullmatch(r"[\d.,%+\-−]+", w[4]) or
               "_" in w[4] and re.search(r"\d", w[4]) for w in band):
            print(f"skip {block_id}: band carries data, not labels")
            continue
        # Merge words that make up one label ("Const. Speed"), then keep only
        # labels wide enough to be a group name rather than stray text.
        band = sorted(band, key=lambda w: (w[1], w[0]))
        groups: list[tuple[float, str]] = []
        for w in band:
            if groups and abs(w[1] - groups[-1][2]) < 1.6 \
                    and w[0] - groups[-1][3] < 4:
                cx, text, y, right = groups.pop()
                groups.append(((cx * 2 + w[2]) / 3, text + " " + w[4], y, max(right, w[2])))
            else:
                groups.append(((w[0] + w[2]) / 2, w[4], w[1], w[2]))
        if len(groups) < 2:
            print(f"skip {block_id}: only {len(groups)} group label(s)")
            continue
        labels = [(g[0], g[1]) for g in groups]
        # A band whose labels are already in the header means the groups were
        # preserved and the empty spans belong to the row-label columns (the
        # survey tables: four blank trick columns, then MOT17 / MOT20 /
        # DanceTrack). Repairing those would invent groups, so skip.
        known = " ".join(_norm(c) for c in metric_row)
        if all(_norm(text) and _norm(text) in known for _, text in labels):
            print(f"skip {block_id}: group labels already present in header")
            continue
        assigned = _group_for(centres, labels, [_is_metric(m) for m in metric_row])
        if not any(assigned):
            print(f"skip {block_id}: no column landed in a group")
            continue

        merged = []
        for group, name in zip(assigned, metric_row):
            name = re.sub(r"\s+", " ", name).strip()
            if group and name and not name.lower().startswith(group.lower()):
                merged.append(f"{group} {name}")
            else:
                merged.append(name or (group or ""))
        if merged == metric_row:
            continue

        body = []
        for row in table_rows[1:]:
            cells = flat(row)
            cells += [""] * (width - len(cells))
            if cells[:width] == metric_row:
                continue
            body.append(cells[:width])
        html = ("<table><tr>" + "".join(f"<td>{c}</td>" for c in merged) + "</tr>"
                + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>"
                          for r in body)
                + "</table>")
        tail = text.split("</table>", 1)[1] if "</table>" in text else ""
        new_text = html + tail

        changed.append({"block_id": block_id, "page": page_index + 1,
                        "document": meta.get("title", doc_id)[:40],
                        "before": metric_row, "after": merged})
        if args.dry_run:
            continue
        rec["text"] = new_text
        siblings = sorted((v[1] for v in records.values() if v[0] == path),
                          key=lambda r: r.get("source", {}).get("source_index", 0))
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n"
                                for r in siblings), encoding="utf-8")
        conn.execute("update blocks set text=? where block_id=?", (new_text, block_id))
        # blocks_fts is an external-content index: it does not follow UPDATE.
        rowid = conn.execute("select id from blocks where block_id=?",
                             (block_id,)).fetchone()[0]
        conn.execute("delete from blocks_fts where rowid=?", (rowid,))
        conn.execute(
            "insert into blocks_fts(rowid, title, section, text) "
            "select id, title, section, text from blocks where block_id=?", (block_id,))
        conn.commit()

    print(json.dumps({"count": len(changed), "dry_run": args.dry_run,
                      "changed": changed}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
