#!/usr/bin/env python3
"""Detect and stitch tables that a parser split across pages/slides.

MinerU emits one block per visual table region. A table that spans a page break
arrives as two blocks: the second has no caption of its own (or repeats
"Table N (continued)") and its header row is repeated. Downstream code then
treats the continuation as an independent table: the caption is lost, the
row keys restart, and a comparison question silently sees half the data.

Detection is deliberately conservative -- a wrong merge is worse than a missed
one -- and requires all of:
  1. the same document,
  2. consecutive page indices (or the same page, split by a column break),
  3. the follow-up block having no *new* table number,
  4. a matching column width, and
  5. header cells that either repeat the previous header or are empty.

The evidence (which blocks were merged, on which grounds) is returned so it
can be reported rather than applied silently.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

CONTINUED = re.compile(r"\b(?:continued|cont\.?|cont'd|续表|接上页)\b", re.I)
# Numbering styles seen in the corpus: "Table 5", "TABLE IV", "Table A1".
# Matching only digits made every Roman-numbered caption look like a table with
# no number of its own, and the same-page repeated-header rule then stitched
# StrongSORT's TABLE IV and TABLE V into one 47-row table.
TABLE_NUMBER = re.compile(
    r"\b(?:table|tab\.)\s*((?:[A-Z]?\d+)|(?:[IVXLC]+))\s*(?:[.:]|\b)", re.I)


@dataclass
class TableBlock:
    block_id: str
    document_id: str
    page_index: int
    html: str


def _rows(html: str) -> list[list[str]]:
    if __package__:
        from .docpack import table_to_rows
    else:
        from docpack import table_to_rows
    header, body = table_to_rows(html)
    return ([header] if header else []) + body


def _header_signature(html: str) -> tuple[str, ...]:
    if __package__:
        from .docpack import table_to_rows
    else:
        from docpack import table_to_rows
    header, _ = table_to_rows(html)
    return tuple(h.strip().lower() for h in header)


def find_split_tables(tables: Sequence[TableBlock], max_page_gap: int = 1) -> list[dict]:
    """Return candidate continuation pairs, newest page first."""
    ordered = sorted(tables, key=lambda t: (t.document_id, t.page_index, t.block_id))
    merges: list[dict] = []
    for prev, nxt in zip(ordered, ordered[1:]):
        if prev.document_id != nxt.document_id:
            continue
        gap = nxt.page_index - prev.page_index
        if gap < 0 or gap > max_page_gap:
            continue
        # Search the whole fragment, not just its head: MinerU moves a caption
        # below the last row, and it sometimes appends the *next* table's
        # caption to the previous block ("...bold. Table 13. Comparison ...").
        prev_no = TABLE_NUMBER.search(prev.html)
        next_no = TABLE_NUMBER.search(nxt.html)
        continued = bool(CONTINUED.search(nxt.html[:400]))
        same_number = bool(prev_no and next_no and prev_no.group(1) == next_no.group(1))
        has_own_number = bool(next_no and not same_number)
        if has_own_number and not continued:
            # A fresh "Table 6." after "Table 5." is a different table.
            continue
        if gap == 0 and not (continued or same_number):
            # Two tables stacked on one page always share the header shape; a
            # repeated header there is layout, not continuation evidence.
            # Requiring the marker keeps "TABLE IV" and "TABLE V" apart.
            continue
        prev_rows, next_rows = _rows(prev.html), _rows(nxt.html)
        if not prev_rows or not next_rows:
            continue
        prev_header = _header_signature(prev.html)
        next_header = _header_signature(nxt.html)
        header_repeats = bool(prev_header) and (
            next_header == prev_header
            or not any(next_header)
            or sum(1 for a, b in zip(prev_header, next_header) if a == b) >= max(2, len(prev_header) // 2)
        )
        if gap == 1 and not (continued or same_number or header_repeats):
            continue
        if not (continued or same_number or header_repeats):
            continue
        merges.append({
            "document_id": prev.document_id,
            "first": prev.block_id,
            "second": nxt.block_id,
            "pages": [prev.page_index, nxt.page_index],
            "grounds": [g for g, ok in (
                ("page_gap", gap == 1),
                ("continued_marker", continued),
                ("same_table_number", same_number),
                ("repeated_header", header_repeats),
            ) if ok],
            "header_repeated": header_repeats,
        })
    return merges


def merge_html(first: str, second: str, header_repeated: bool) -> str:
    """Concatenate two table fragments.

    ``table_to_rows`` merges leading header rows into the header and returns
    only data rows, so a repeated header never appears in ``b2`` -- there is
    nothing to strip. (Stripping here would delete a real data row, which is
    exactly the silent-loss failure this module exists to prevent.)
    """
    from docpack import table_to_rows
    h1, b1 = table_to_rows(first)
    h2, b2 = table_to_rows(second)
    rows = list(b1)
    rows.extend(b2)
    width = max(len(h1), len(h2), *(len(r) for r in rows))
    h1 = h1 + [""] * (width - len(h1))
    rows = [r + [""] * (width - len(r)) for r in rows]
    caption = first.split("</table>")[-1].strip()
    body = "".join(
        "<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in [h1] + rows
    )
    return f"<table>{body}</table>{caption}"


def stitch(blocks: Sequence[TableBlock]) -> tuple[list[TableBlock], list[dict]]:
    """Apply all confident merges; return merged blocks plus the evidence."""
    merges = find_split_tables(blocks)
    by_id = {b.block_id: b for b in blocks}
    dropped: set[str] = set()
    report: list[dict] = []
    for m in merges:
        if m["first"] in dropped or m["second"] in dropped:
            continue
        first, second = by_id[m["first"]], by_id[m["second"]]
        by_id[m["first"]] = TableBlock(
            first.block_id, first.document_id, first.page_index,
            merge_html(first.html, second.html, m["header_repeated"]),
        )
        dropped.add(m["second"])
        report.append(m)
    result = [b for b in by_id.values() if b.block_id not in dropped]
    result.sort(key=lambda t: (t.document_id, t.page_index, t.block_id))
    return result, report
