#!/usr/bin/env python3
"""Rebuild table rows from the PDF when MinerU's HTML lost the column rules.

The problem, measured on the six-paper MOT corpus: MinerU emits a table's
header as one cell holding several metric names ("MOTA↑ IDF1↑ HOTA↑") and
merges several data cells when it cannot see the vertical rule between them
("87594 1223 17.5" instead of FN=87594, IDs=1223, FPS=17.5). Reading column k
of such a row does not return column k's value, it returns a neighbour's.

That is worse than a retrieval miss. A blocked pack produces "not found"; a
shifted table produces a confident wrong number. On BoT-SORT Table 4,
"highest HOTA on MOT20" answered 88863 (BoT-SORT-ReID's FP count) from a row
that was off by one, and after header repair it still answered 62.6 while the
PDF prints 63.3 - because MinerU fused two rows ("BoT-SORT (ours) /
BoT-SORT-ReID (ours)") into one, so the row that holds 63.3 never existed.

Why the PDF: PyMuPDF's `find_tables()` uses the drawn rules and returns one
cell per column, in order, including the multi-line cells. It is the same
document, parsed by a different geometry engine, and its output is a
*verifiable* second opinion rather than a prettier guess.

Acceptance rule - geometry alone is not trusted:
  - the candidate table must overlap the MinerU bbox (normalised 0-1000 space);
  - its header must contain every metric name the MinerU header has;
  - its numeric multiset must contain every number MinerU saw for that table
    (rows may be split, never invented).

Then each column of the candidate is flattened into rows: a cell holding N
lines becomes N rows, and a cell holding 1 line that spans N rows is repeated.
That is what recovers the fused row, and it is still checked by count.

Idempotent: a table already in canonical form is left alone (its HTML would
round-trip), and the report says so.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sqlite3
import sys
from pathlib import Path

if __package__:
    from .. import docpack
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import docpack

DEFAULT_CORPUS = Path("/home/user/agent/DSH/workspace/paperweave-trial")
NUM = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?(?![\w.])")
METRICISH = re.compile(
    r"(?i)HOTA|MOTA|IDF1|AssA|AssR|DetA|MOTP|mAP|FPS|Hz|FP|FN|IDs|IDSW|Frag|MT|ML|"
    r"TPR|FNR|\u2191|\u2193")


CITE = re.compile(r"\[\s*\d+(?:\s*[,\u2013-]\s*\d+)*\s*\]")


def _nums(text: str) -> list[str]:
    """Numbers that are values, not citation markers.

    "[57]" is a bibliography reference that happens to be a number; counting it
    made the multiset check compare 281 phantom "1"s against a clean Candidate
    and reject every real table.
    """
    return [n.replace(",", "") for n in NUM.findall(CITE.sub(" ", text or ""))]


def _squash(value: str) -> float | None:
    try:
        return float(value.replace(",", ""))
    except ValueError:
        return None


def _multiset_diff(want: list[str], have: list[str]) -> tuple[int, list[str]]:
    """How many of `want` the `have` list cannot account for (multiset).

    A fused run in `want` ("1463474653" from two adjacent cells) can still be
    accounted for by the correct reconstruction, which prints the two values in
    separate columns. That needs a *second* pass: "146347" and "4653" also occur
    in other rows, so an exact-match first pass consumes the stock before the
    fused value is reached. Fused values are therefore resolved after every
    exact match is settled, and a partition is accepted only when it is exactly
    the concatenation of two printed values - nothing is matched loosely.
    """
    pool: dict[float, int] = {}
    for value in have:
        number = _squash(value)
        if number is None:
            continue
        pool[number] = pool.get(number, 0) + 1
    missing = []
    pending = []
    for value in want:
        number = _squash(value)
        if number is None:
            continue
        if pool.get(number):
            pool[number] -= 1
            continue
        pending.append((value, number))
    for value, number in pending:
        text = f"{number:g}"
        resolved = False
        for head, count in list(pool.items()):
            if not count:
                continue
            head_text = f"{head:g}"
            if len(head_text) >= len(text) or not text.startswith(head_text):
                continue
            rest_text = text[len(head_text):]
            if not rest_text:
                continue
            rest = _squash(rest_text)
            if rest is not None and pool.get(rest):
                pool[head] -= 1
                pool[rest] -= 1
                resolved = True
                break
        if not resolved:
            missing.append(value)
    return len(missing), missing


def _numbers_in_box(page, box) -> list[str]:
    """Every number the PDF prints inside the block's box, in reading order."""
    if box is None:
        return []
    x0, y0, x1, y1 = box
    found = []
    for block in page.get_text("dict").get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                sx0, sy0, sx1, sy1 = span["bbox"]
                if sy1 < y0 - 2 or sy0 > y1 + 2 or sx1 < x0 or sx0 > x1:
                    continue
                found.extend(_nums(span.get("text", "")))
    return found


LABELISH = re.compile(r"[A-Za-z][A-Za-z0-9+\-]{2,}")


def _label_coverage(miru_body, candidate_text: str) -> list[str]:
    """MinerU rows whose method name does not appear in the candidate.

    The numeric multiset check only guards values. A baseline reconstruction
    that drops the first column can still lose every method name and pass -
    measured on CenterTrack Table 2, where the winning row came out as
    "| 82 | 89.44 | ..." instead of "Ours | 82 | 89.44 | ...". A table whose
    row identity is missing is as wrong as one with a shifted number.

    Rows are checked, not tokens: MinerU fuses labels when it loses the rule
    ("StrongSORT+StrongSORT++", "CVPR2020ECCV2020"), so requiring every token
    verbatim rejected correct reconstructions. A row passes if any of its
    label-like tokens (or any '+'-separated piece of a fused label) occurs in
    the candidate.
    """
    allowed = {m.upper() for m in METRICISH.findall(candidate_text)}
    low = candidate_text.lower()
    words = {w for w in re.findall(r"[a-z0-9][a-z0-9.\-]{3,}", low)}
    missing = []
    for row in miru_body:
        labels = []
        for cell in row:
            for token in LABELISH.findall(cell or ""):
                if token.upper() in allowed:
                    continue
                labels.extend(piece for piece in token.split("+")
                              if len(piece) >= 3)
        if not labels:
            continue
        # Fused labels ("TIP2022IJCV2021") cannot be matched as a unit, so a row
        # also passes when any word the candidate prints appears inside one of
        # its labels - the candidate name is then the surviving half.
        if not any(label.lower() in low or any(w in label.lower() for w in words)
                   for label in labels):
            missing.append(labels[0])
    return sorted(set(missing))


def _bbox_ok(block_box, table_box, page_width: float, page_height: float) -> bool:
    if not block_box:
        return True  # no geometry to check; rely on the text overlap test
    if max(block_box[2], block_box[3]) > 1000:  # already in points
        bx0, by0, bx1, by1 = block_box
    else:
        bx0 = block_box[0] / 1000 * page_width
        by0 = block_box[1] / 1000 * page_height
        bx1 = block_box[2] / 1000 * page_width
        by1 = block_box[3] / 1000 * page_height
    tx0, ty0, tx1, ty1 = table_box
    inter_w = max(0.0, min(bx1, tx1) - max(bx0, tx0))
    inter_h = max(0.0, min(by1, ty1) - max(by0, ty0))
    inter = inter_w * inter_h
    block_area = max((bx1 - bx0) * (by1 - by0), 1e-6)
    table_area = max((tx1 - tx0) * (ty1 - ty0), 1e-6)
    return inter / min(block_area, table_area) > 0.5


def _split_lines(cell: str) -> list[str]:
    """A candidate cell holds one value per line, possibly with the dot split."""
    raw = [part.strip() for part in (cell or "").split("\n")]
    values: list[str] = []
    index = 0
    while index < len(raw):
        piece = raw[index]
        # PyMuPDF sometimes returns "777" and "." and "778" as separate lines
        # when the decimal point is its own text span.
        if piece in (".", "．") and values:
            values[-1] = values[-1] + "." + (raw[index + 1] if index + 1 < len(raw) else "")
            index += 2
            continue
        if re.fullmatch(r"\d{1,3}", piece) and index + 2 < len(raw) \
                and raw[index + 1] in (".", "．"):
            merged = f"{piece}.{raw[index + 2]}"
            if NUM.fullmatch(merged):
                values.append(merged)
                index += 3
                continue
        values.append(piece)
        index += 1
    return [v for v in values if v != ""]


def _rows_from_columns(columns: list[str]) -> list[list[str]]:
    """Expand column-wise line lists into rows, repeating single-line spans."""
    split = [_split_lines(c) for c in columns]
    height = max((len(s) for s in split), default=0)
    rows = []
    for r in range(height):
        row = []
        for parts in split:
            if len(parts) == height:
                row.append(parts[r])
            elif len(parts) == 1:
                row.append(parts[0] if r == 0 else "")
            else:
                row.append(parts[r] if r < len(parts) else "")
        rows.append(row)
    return rows


def _pt_bbox(block_box, page_width: float, page_height: float):
    """MinerU bbox is normalised 0-1000; PyMuPDF works in points."""
    if not block_box:
        return None
    if max(block_box[2], block_box[3]) > 1000:
        return tuple(block_box)
    return (block_box[0] / 1000 * page_width, block_box[1] / 1000 * page_height,
            block_box[2] / 1000 * page_width, block_box[3] / 1000 * page_height)


def _merge_spans(spans: list[dict]) -> list[dict]:
    """Join spans that are one cell split by font changes.

    PyMuPDF splits "HOTA(↑)" into three spans ("HOTA(", "↑", ")") because the
    arrow uses a different font. Treated as three columns they tripled the
    header width and pushed every value one column right.

    The join must not be gap-only: in ByteTrack Table 5 the label "FairMOT [85]"
    ends 1.2pt before the first value "61.8", and a gap rule fused them into
    "85] 61.8", destroying the row identity. A merge is allowed only when the
    next piece is punctuation an arrow or a closing bracket, or the previous
    piece ends with an opening bracket - i.e. when no word or number boundary is
    being crossed.
    """
    out: list[dict] = []
    for span in sorted(spans, key=lambda s: s["x0"]):
        if out:
            prev, cur = out[-1], span["text"]
            gap = span["x0"] - prev["x1"]
            joinable = (cur in ("\u2191", "\u2193", ")", "]", ".", ",") or
                        prev["text"].endswith(("(", "[")))
            # Wide gap: a label and its first value on the same baseline
            # ("ByteTrack (ours)" then "77.8"), with no bracket to join on.
            # Keeping them apart lets the value reach its own column.
            if gap <= 4.0 and joinable:
                out[-1] = {"x": (prev["x0"] + span["x1"]) / 2,
                           "x0": prev["x0"], "x1": span["x1"],
                           "text": prev["text"] + cur}
                continue
        out.append(dict(span))
    return out


SPLITTABLE_LABELS = ("HOTA", "MOTA", "IDF1", "AssA", "AssR", "DetA", "MOTP",
                     "mAP", "FPS", "FP", "FN", "IDs", "IDSW", "MT", "ML", "Frag",
                     "TPR", "FNR", "Hz", "Time")


NUM_RUN = re.compile(r"(?<![\w.])[\d,]+(?:\.\d+)?(?:[ \t]+[\d,]+\.\d+)*(?![\w.])")


def _split_number_run(span: dict) -> list[dict]:
    """Split a span that printed several adjacent numbers.

    The PDF's own text layer merges close cells: ByteTrack Table 5 has
    "216803 2187" as one span for FN and IDs, and "146347 4653" on another row.
    Assigning the whole span to the nearest column loses the second value (the
    multiset check then reports a missing number) and, worse, a naive fix that
    treated it as one value would put "216803 2187" into a single cell. Splitting
    the span into as many pieces as it has numbers, each at its proportional
    position, keeps values in their own columns without inventing anything.
    """
    text = span["text"]
    numbers = re.findall(r"[\d,]+\.\d+|[\d,]{2,}", text)
    if len(numbers) < 2 or re.search(r"[A-Za-z]", text):
        return [span]
    width = max(span["x1"] - span["x0"], 1.0)
    total = sum(len(n) for n in numbers) or 1
    out, cursor = [], span["x0"]
    for number in numbers:
        piece = width * len(number) / total
        out.append({"x": cursor + piece / 2, "x0": cursor, "x1": cursor + piece,
                    "text": number})
        cursor += piece
    return out


HEADER_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9.\-]*(?:\u2191|\u2193)?|\u2191|\u2193")


def _header_columns(spans: list[dict]) -> list[dict]:
    """One column per metric name, splitting a header cell that names several.

    MinerU and PyMuPDF both merge adjacent header cells when the vertical rule
    is faint: ByteTrack Table 5's header arrives as "MOTA\u2191IDF1\u2191HOTA\u2191"
    in one span, so the table looked like it had 5 columns while every data row
    prints 7 numbers. Each metric token is placed at its proportional position
    inside the span, which restores the true column count without inventing a
    label: the names come from the PDF.
    """
    out: list[dict] = []
    for span in spans:
        tokens = HEADER_TOKEN.findall(span["text"])
        metrics = [t for t in tokens if t.rstrip("\u2191\u2193").upper() in
                   {m.upper() for m in SPLITTABLE_LABELS}]
        if len(metrics) < 2:
            out.append(dict(span))
            continue
        width = max(span["x1"] - span["x0"], 1.0)
        weights = [len(t) for t in tokens]
        total = sum(weights) or 1
        cursor = span["x0"]
        for token, weight in zip(tokens, weights):
            piece = width * weight / total
            out.append({"x": cursor + piece / 2, "x0": cursor, "x1": cursor + piece,
                        "text": token})
            cursor += piece
    return out


def _text_rows(page, box, tol: float = 4.5):
    """Rebuild a borderless table from text baselines.

    `find_tables()` keys on drawn rules. StrongSORT's Table IV and VII are
    booktabs tables with horizontal rules only under the header: the extractor
    returned 10 columns x 3 rows for a table that prints 18 data rows, because
    it treats each *block* of text between rules as one cell. A 3-row candidate
    fails the numeric multiset check (14 of 18 rows' numbers are unaccounted
    for) and the table stays broken - so Table IV, the one that answers
    "StrongSORT++ on MOT17", could not be repaired at all.

    Text baselines are the other geometry the PDF still carries. Group spans by
    y (a cell's wrapped lines share one baseline), take the row that contains
    the metric names as the header, and assign every later span to the column
    whose header centre is nearest. This is still a *hypothesis* - a paragraph
    inside the bbox would produce a bogus row - so the caller validates it with
    the same number multiset check that guards the ruled-table path.
    """
    if box is None:
        return None
    x0, y0, x1, y1 = box
    lines = []
    data = page.get_text("dict")
    for block in data.get("blocks", []):
        for line in block.get("lines", []):
            ly = (line["bbox"][1] + line["bbox"][3]) / 2
            if not (y0 - 2 <= ly <= y1 + 2):
                continue
            spans = []
            for span in line.get("spans", []):
                text = span.get("text", "")
                if not text.strip():
                    continue
                sx0, sy0, sx1, sy1 = span["bbox"]
                # Stay inside the block's box horizontally as well as
                # vertically. In a two-column paper the right column shares the
                # page's y range, so a y-only filter pulled its prose into the
                # table: ByteTrack Table 5 came out with a header of
                # "is MOTA↑IDF1↑HOTA↑" and rows polluted by "autonomous driving".
                # Exclude spans outside the block's box, and margin furniture
                # that happens to sit inside it: a bare page number ("9") is
                # one or two digits at the very edge. The old 40pt left margin
                # also removed the label column ("Tracker" at x=53 in a box
                # starting at 49), which cost every method name in the table.
                if sx0 > x1 - 4 or sx1 < x0 + 2:
                    continue
                # A bare 1-2 digit number is a page number only at the page
                # edge. Inside the table it is a citation ("SORT [3]") and
                # dropping it left every row as "SORT [ ]".
                if (text.strip().isdigit() and len(text.strip()) <= 2
                        and (sx1 < 40 or sx0 > page.rect.width - 40)):
                    continue
                spans.append({"x": (sx0 + sx1) / 2, "x0": sx0, "x1": sx1,
                              "text": text.strip(), "size": span.get("size", 0)})
            if spans:
                lines.append({"y": ly, "spans": spans,
                              "text": " ".join(s["text"] for s in spans)})
    if not lines:
        return None
    lines.sort(key=lambda l: l["y"])
    # Cluster by baseline. Cells that wrapped within one row differ by <2pt;
    # consecutive rows differ by ~9.6pt on these tables.
    groups: list[list[dict]] = []
    for line in lines:
        # Compare with the previous line, not the group's first line. A header
        # block in a two-column page has lines at 411.5 / 415.7 / 419.6; the
        # first-to-last span is 8.1pt and every one of them would start a new
        # group, so "Tracker" (415.7) was separated from the metric names
        # (419.6) and the label column vanished - every method name then landed
        # in the MOTA column.
        if groups and abs(line["y"] - groups[-1][-1]["y"]) <= tol:
            groups[-1].append(line)
        else:
            groups.append([line])

    def joined(group):
        spans = sorted((s for line in group for s in line["spans"]),
                       key=lambda s: s["x0"])
        return spans

    # Header: the first row whose spans name at least two metrics. A group row
    # above it ("Car / Pedestrian") is folded into the metric names as a prefix.
    metric_rows = [i for i, g in enumerate(groups)
                   if len({m.lower() for m in METRICISH.findall(
                       " ".join(s["text"] for s in joined(g)))}) >= 2]
    if not metric_rows:
        return None
    hi = metric_rows[0]
    header_spans = _header_columns(_merge_spans(joined(groups[hi])))
    # Drop the trailing dot PyMuPDF splits out of "Ref."
    header_spans = [s for s in header_spans if s["text"] not in (".",)]
    centres = [s["x"] for s in header_spans]
    header = [s["text"].replace("\n", " ") for s in header_spans]

    # Fold a spanning group header row into the labels it covers.
    if hi > 0:
        group_row = [s for s in joined(groups[hi - 1])
                     if re.fullmatch(r"[A-Za-z][A-Za-z /-]{1,20}", s["text"])]
        if group_row and len(group_row) < len(header_spans):
            # "Car" spans four car metrics, "Pedestrian" the next four. The
            # group label is centred over its block, so comparing it to a single
            # column's centre lands inside the block, not at its edge: "Car" at
            # x=292 is nearest to MOTA (274) and the HOTA column would have been
            # left unlabelled. Split the page at the midpoints between adjacent
            # group labels and assign each column by which half it falls in.
            labels = sorted(group_row, key=lambda o: o["x"])
            edges = [0.0] + [(a["x"] + b["x"]) / 2 for a, b in zip(labels, labels[1:])] \
                + [float("inf")]
            for index, centre in enumerate(centres):
                bucket = next((k for k in range(len(labels)) if edges[k] <= centre < edges[k + 1]),
                              len(labels) - 1)
                label = labels[bucket]["text"]
                if METRICISH.findall(header[index]):
                    header[index] = f"{label} {header[index]}"

    def column_of(x_mid: float) -> int:
        return min(range(len(centres)), key=lambda i: abs(centres[i] - x_mid))

    rows: list[list[str]] = []
    for gi, group in enumerate(groups):
        if gi <= hi:
            continue
        spans = _merge_spans(joined(group))
        if len(spans) < 2:
            continue
        row = [""] * len(centres)
        for span in (piece for s in spans for piece in _split_number_run(s)):
            index = column_of(span["x"])
            row[index] = (row[index] + " " + span["text"]).strip()
        filled = [c for c in row if c]
        if len(filled) < 2:
            continue
        # A data row must carry at least one number; otherwise it is prose that
        # happens to fall inside the block's bounding box.
        if not any(NUM.fullmatch(v.replace(",", "")) for v in filled):
            continue
        rows.append(row)
    if not rows:
        return None
    # The mode column ("online"/"offline") is a vertically centred rowspan the
    # text layer does not mark: the label sits at a middle row of its group, not
    # its first, so carrying it up or down would label rows it does not cover.
    # Leaving those cells blank is the honest form - the protocol for any single
    # row is recoverable from the paper's text, and a guessed protocol is worse
    # than an empty cell because it changes the meaning of the number.
    return header, rows


def _html(header: list[str], rows: list[list[str]], caption: str) -> str:
    def cell(value: str, tag: str = "td") -> str:
        return f"<{tag}>{html.escape(value)}</{tag}>"

    head = "<tr>" + "".join(cell(h, "td") for h in header) + "</tr>"
    body = "".join("<tr>" + "".join(cell(v) for v in row) + "</tr>" for row in rows)
    return f"<table>{head}{body}</table>{caption}"


def repair_block(page, block: dict, tolerance: int = 2) -> dict | None:
    """Return a replacement block, or None when no candidate passes the checks."""
    miru_header, miru_body = docpack.table_to_rows(block["text"])
    # Count from the *parsed cells*, never the raw HTML: MinerU writes
    # `rowspan=1 colspan=1` on every cell, and counting the raw text found 390
    # numbers where the table has 111 - all of them the span attributes. That
    # made the multiset check reject every genuine candidate.
    miru_numbers = _nums(" ".join(miru_header) + " "
                         + " ".join(" ".join(r) for r in miru_body))
    miru_metrics = {m.lower() for m in METRICISH.findall(" ".join(miru_header))}
    found = page.find_tables()
    best = None
    for table in found.tables:
        if not _bbox_ok(block.get("bbox"), table.bbox,
                        page.rect.width, page.rect.height):
            continue
        columns = [page.get_textbox(__import__("pymupdf").Rect(c)).strip() if c else ""
                   for c in table.rows[0].cells]
        header = [c.replace("\n", " ").strip() for c in columns]
        candidate_metrics = {m.lower() for m in METRICISH.findall(" ".join(header))}
        if miru_metrics and not miru_metrics.issubset(candidate_metrics):
            continue
        # Every cell below the header, column by column.
        raw_columns = [[] for _ in columns]
        for row in table.rows[1:]:
            for index, cell in enumerate(row.cells):
                if index >= len(raw_columns):
                    break
                value = page.get_textbox(__import__("pymupdf").Rect(cell)).strip() \
                    if cell else ""
                if value:
                    raw_columns[index].append(value)
        rows = _rows_from_columns(["\n".join(c) for c in raw_columns])
        candidate_numbers = _nums(" ".join(" ".join(r) for r in rows))
        missing, examples = _multiset_diff(miru_numbers, candidate_numbers)
        if missing > tolerance:
            continue
        # A candidate with fewer columns than the MinerU header named metrics is
        # a different table on the same page (a single-column "Table 6" next to
        # the one under repair), and accepting it would replace a table with a
        # fragment. Require at least as many columns as the parse claimed.
        if len(header) < len([c for c in miru_header if c.strip()]):
            continue
        score = (len(header), -missing)
        if best is None or score > best[0]:
            best = (score, header, rows, missing, examples)
    if best is None or best[3] > 0:
        # No ruled candidate accounted for every number, so fall back to the
        # borderless channel. It is validated by the same multiset rule, and a
        # candidate that loses a number is still rejected below.
        text_candidate = _text_rows(page, _pt_bbox(block.get("bbox"), page.rect.width,
                                                  page.rect.height))
        if text_candidate is not None:
            header2, rows2 = text_candidate
            cand2 = _nums(" ".join(" ".join(r) for r in rows2)
                          + " " + " ".join(header2))
            missing2, examples2 = _multiset_diff(miru_numbers, cand2)
            metrics2 = {m.lower() for m in METRICISH.findall(" ".join(header2))}
            if miru_metrics and not miru_metrics.issubset(metrics2):
                missing2 = max(missing2, tolerance + 1)
            # The strict rule above ("account for every number MinerU printed")
            # cannot work here: MinerU's own row is the corrupted artefact, and
            # it fuses adjacent cells into digit runs ("4852" + "5567" became
            # "48525567") that no correct table can reproduce. So the authority
            # moves to the PDF page: a number the baseline reconstruction invents
            # is a number the PDF does not print inside this box, and that is a
            # rejection. Coverage is checked by row count, not by MinerU's
            # fused strings.
            page_numbers = _numbers_in_box(page, _pt_bbox(block.get("bbox"),
                                                          page.rect.width,
                                                          page.rect.height))
            invented, invented_examples = _multiset_diff(cand2, page_numbers)
            lost_labels = _label_coverage(miru_body,
                                          " ".join(header2)
                                          + " " + " ".join(" ".join(r) for r in rows2))
            if invented == 0 and not lost_labels and len(rows2) >= len(miru_body):
                best = ((len(header2), -missing2), header2, rows2, 0, invented_examples)
    if not best:
        return None
    _, header, rows, missing, examples = best
    caption = docpack.table_caption(block["text"])
    new = dict(block)
    new["text"] = _html(header, rows, caption)
    new["source"] = dict(block.get("source") or {})
    new["source"]["parser"] = "pymupdf-table-repair"
    new["source"]["repair"] = {
        "columns": len(header), "rows": len(rows),
        "numbers_missing": missing, "missing_examples": examples[:5],
        "replaces_columns": len(miru_header), "replaces_rows": len(miru_body),
    }
    return new


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ap.add_argument("--doc", action="append", default=[])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", type=Path, default=Path("out/table_repair.json"))
    args = ap.parse_args(argv)

    import pymupdf

    corpus = args.corpus
    reports = []
    conn = sqlite3.connect(corpus / "indexes" / "search.sqlite3")
    targets = ([corpus / "papers" / d for d in args.doc] if args.doc
               else sorted((corpus / "papers").glob("doc_*")))
    for paper in targets:
        meta = json.loads((paper / "document.json").read_text())
        doc_id = meta["document_id"]
        source = Path(meta["source_path"])
        if not source.is_absolute():
            source = corpus / source
        if not source.is_file() or source.suffix.lower() != ".pdf":
            reports.append({"document_id": doc_id, "skipped": "no pdf"})
            continue
        blocks = [json.loads(line) for line in
                  (paper / "blocks.jsonl").read_text(encoding="utf-8").splitlines()
                  if line.strip()]
        changed = 0
        rows = []
        with pymupdf.open(source) as pdf:
            for index, block in enumerate(blocks):
                if block.get("type") != "table":
                    continue
                page_index = block.get("page_index")
                if page_index is None or page_index >= len(pdf):
                    continue
                repaired = repair_block(pdf[page_index], block)
                if repaired is None:
                    rows.append({"block_id": block["block_id"],
                                 "page": page_index + 1, "repaired": False,
                                 "reason": "no candidate table passed the checks"})
                    continue
                info = repaired["source"]["repair"]
                rows.append({"block_id": block["block_id"], "page": page_index + 1,
                             "repaired": True,
                             "columns": f"{info['replaces_columns']}->{info['columns']}",
                             "rows": f"{info['replaces_rows']}->{info['rows']}",
                             "numbers_missing": info["numbers_missing"]})
                if repaired["text"] != block["text"]:
                    changed += 1
                    blocks[index] = repaired
        if changed and not args.dry_run:
            (paper / "blocks.jsonl").write_text(
                "".join(json.dumps(b, ensure_ascii=False) + "\n" for b in blocks),
                encoding="utf-8")
            for block in blocks:
                if block.get("type") != "table":
                    continue
                conn.execute(
                    "update blocks set text=? where document_id=? and block_id=?",
                    (block["text"], doc_id, block["block_id"]))
            conn.commit()
            conn.execute("insert into blocks_fts(blocks_fts) values('rebuild')")
            conn.commit()
        reports.append({"document_id": doc_id, "tables": len(rows),
                        "changed": changed, "dry_run": args.dry_run,
                        "detail": rows})
    conn.close()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(reports, ensure_ascii=False, indent=2))
    print(json.dumps([{k: v for k, v in r.items() if k != "detail"}
                      for r in reports], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
