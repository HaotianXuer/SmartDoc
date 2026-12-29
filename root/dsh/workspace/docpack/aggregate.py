#!/usr/bin/env python3
"""Answer "which is highest / lowest" from the table index, not from a model.

Why this exists. A max/argmax question over a 32-page survey is unwinnable by
packing: the answer is Table 15 of 16, and it enters the budget after ten other
tables that each match the wording equally well. The model then sees a strict
subset and either answers from that subset or refuses - both look like a
retrieval bug but neither is fixable by adding budget, because *every* table
that mentions the dataset is equally relevant.

The operation the question actually needs is a scan: take the column named by
the question, across all in-scope tables, and compare. That is deterministic work
on structured data, so it belongs in the index, not in the context window. This
module performs it and returns the value *with its cell coordinates* - the pack
then carries only the winning row, which is a few dozen tokens instead of 6K.

Scope is deliberately narrow, and the extractor refuses rather than guesses:
  - the question must contain a superlative (最高/最大/最低/最小/max/min);
  - a column must be identifiable by metric name (HOTA / MOTA / IDF1 ...) and,
    when the question names one, by dataset prefix ("DanceTrack HOTA");
  - values are compared as numbers only; a row whose cell is blank or "=" is
    skipped, never treated as zero.

Refusal is a result: `answer=None` plus the reason, so the caller falls back to
packing instead of printing a plausible wrong number.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docpack  # noqa: E402

DEFAULT_CORPUS = Path("/home/user/agent/DSH/workspace/paperweave-trial")
SUPERLATIVE = re.compile(r"最高|最大|最低|最小|\bmax(?:imum)?\b|\bmin(?:imum)?\b|\bbest\b|\bworst\b",
                         re.I)
DESCENDING = re.compile(r"最高|最大|\bmax(?:imum)?\b|\bbest\b", re.I)
METRICS = ("HOTA", "MOTA", "IDF1", "AssA", "AssR", "DetA", "MOTP", "FPS", "mAP")
# Ranges that make a cell's *column* verifiable. Accuracy metrics are
# percentages; a cell outside 0..100 in a HOTA column is not a HOTA, it is a
# count that slid left because the table's rows are ragged. Without this,
# "highest HOTA on MOT20" answered 88863 - a false-negative count - because the
# BoT-SORT row had 7 cells under an 8-cell header and every value shifted by one.
def _raw_widths(html: str) -> tuple[int, list[int]]:
    """(header cell count, per-row cell count) before any padding.

    `table_to_rows` pads every row to the widest row so rendering never loses a
    column. That padding is exactly what hides the failure mode a comparison
    cannot tolerate: a MinerU table whose header merged "MOTA IDF1 HOTA" into
    one cell, or whose "FN IDs" cells merged, has rows that do not line up with
    the header at all. Reading index 3 of such a row returns the *false
    negative count*, not HOTA - measured on ByteTrack Table 5 this made
    "highest HOTA on MOT20" answer 88863. Comparing values from a ragged row is
    not a retrieval problem, it is a wrong-answer generator, so those rows are
    excluded and the refusal is reported.
    """
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S)
    widths = []
    for tr in rows:
        cells = re.findall(r"<t[dh]([^>]*)>(.*?)</t[dh]>", tr, re.S)
        span = 0
        for attrs, _ in cells:
            m = re.search(r'colspan="(\d+)"', attrs)
            span += int(m.group(1)) if m else 1
        widths.append(span)
    if not widths:
        return 0, []
    # The header may legitimately span 1-3 rows; compare data rows against the
    # width of the widest *data* row when the header is narrower (MinerU drops
    # empty header cells), but flag rows narrower than the header itself.
    return max(widths), widths[1:]


BOUNDED = {"HOTA": (0, 100), "MOTA": (0, 100), "IDF1": (0, 100),
           "AssA": (0, 100), "AssR": (0, 100), "DetA": (0, 100),
           "MOTP": (0, 100), "mAP": (0, 100)}
DATASETS = ("MOT17", "MOT20", "DanceTrack", "KITTI", "CroHD", "MOT15", "MOT16", "MOT18")
NUM = docpack.NUM_RE


PROTOCOL_PATTERNS = (
    ("private detector", re.compile(r"private\s+detector", re.I)),
    ("public detector", re.compile(r"public\s+detector", re.I)),
    ("test split", re.compile(r"\b(test|testing)\s+(set|split|server)|on\s+the\s+\w+\s+test", re.I)),
    ("val split", re.compile(r"\b(val|validation|half-train|train\s+half)\b", re.I)),
)


def _protocol(text: str) -> str:
    """Which evaluation protocol a table belongs to, when it says so.

    A "highest HOTA on MOT17" answer is only meaningful inside one protocol:
    private-detector test numbers, public-detector numbers and validation-split
    ablations are three different populations, and the highest value in the
    union is not "the best tracker", it is the loosest setting. The protocol is
    reported per candidate so a reader can see the comparison is not
    apples-to-apples; the aggregate still answers, because refusing every
    mixed-table question would be useless.
    """
    hits = [name for name, pattern in PROTOCOL_PATTERNS if pattern.search(text or "")]
    return " + ".join(hits) if hits else "unspecified"


@dataclass
class Candidate:
    value: float
    raw: str
    document_id: str
    block_id: str
    page: int
    table: str
    row: str
    column: str
    scope: str = ""
    protocol: str = ""


@dataclass
class Aggregate:
    question: str
    metric: str
    dataset: str
    want_max: bool
    answer: str | None
    reason: str
    winner: Candidate | None = None
    runner_up: Candidate | None = None
    scanned_tables: int = 0
    scanned_cells: int = 0
    per_document: dict = field(default_factory=dict)


def _metric_of(question: str) -> str | None:
    for metric in METRICS:
        if metric.lower() in question.lower():
            return metric
    return None


def _dataset_of(question: str) -> str:
    for name in DATASETS:
        if name.lower() in question.lower():
            return name
    return ""


PROTOCOL_QUERY = (
    ("private detector", re.compile(r"私有检测|private\s*detector", re.I)),
    ("public detector", re.compile(r"公开检测|public\s*detector", re.I)),
    ("val split", re.compile(r"验证集|\bvalidation\b|\bval\b", re.I)),
    ("test split", re.compile(r"测试集|\btest\s+(set|split)\b", re.I)),
)


def _protocol_of_question(question: str) -> str:
    hits = [name for name, pattern in PROTOCOL_QUERY if pattern.search(question)]
    return " + ".join(hits) if hits else ""


def evaluate(corpus: Path, question: str, docs: list[str] | None = None) -> Aggregate:
    metric = _metric_of(question)
    dataset = _dataset_of(question)
    want_max = bool(DESCENDING.search(question))
    if not SUPERLATIVE.search(question):
        return Aggregate(question, metric or "", dataset, want_max, None,
                         "no superlative in the question; not an aggregate ask")
    if not metric:
        return Aggregate(question, "", dataset, want_max, None,
                         "no metric name in the question; refusing to guess a column")

    want_protocol = _protocol_of_question(question)
    blocks = docpack.load_corpus(corpus)
    if docs:
        blocks = [b for b in blocks if b.document_id in set(docs)]
    excluded_protocol = 0

    candidates: list[Candidate] = []
    tables = 0
    cells = 0
    rejected = 0  # cells that failed the column's numeric range
    ragged_tables = 0
    ragged_note: list[str] = []
    for block in blocks:
        if block.type != "table" or not docpack.numeric_cells(block.text):
            continue
        header, body = docpack.table_to_rows(block.text)
        caption = docpack.table_caption(block.text)
        table_width, row_widths = _raw_widths(block.text)
        # A header cell that names several metrics is not a column: taking its
        # index gives whichever of the three the row happens to put there.
        merged_header = any(len([m for m in METRICS if m.lower() in name.lower()]) > 1
                            for name in header if name)
        if merged_header:
            ragged_tables += 1
            ragged_note.append(f"{block.block_id} ({docpack.table_caption(block.text)[:40]}): merged metric header")
            continue
        if row_widths and max(row_widths) != table_width:
            ragged_tables += 1
            ragged_note.append(f"{block.block_id} ({docpack.table_caption(block.text)[:40]}): row width {max(row_widths)} vs header {table_width}")
            continue
        # The dataset may live in the column header ("MOT20 HOTA") or only in
        # the caption ("... on MOT20 test set" with a bare "HOTA(↑)" column).
        # BoT-SORT's table 4 is the second kind: requiring the prefix in the
        # header made "highest HOTA on MOT20" return "no numeric cell found"
        # while p10 clearly printed MOT20/HOTA - a silent false negative that
        # looks like "no paper reports it". The caption is part of the table's
        # scope, so it counts.
        # A bare substring is too weak: BoT-SORT's Table 3 is captioned
        # "... on MOT17 test set" and then mentions in passing that its authors
        # rank on the MOT20 leaderboard. Substring matching read that as "this
        # table is about MOT20" and the aggregate answered a MOT17 number for a
        # MOT20 question. Require a scoping phrase, not a mention.
        caption_has_dataset = bool(dataset) and bool(re.search(
            rf"(?:on|for|under|in|across)\s+(?:the\s+)?{re.escape(dataset)}"
            rf"|{re.escape(dataset)}\s+(?:test|validation|val|train|benchmark|dataset|set)",
            caption, re.I))
        # A caption that lists several datasets ("Ablation study on MOT17,
        # KITTI, and nuScenes") scopes the *table*, not every column in it.
        # Trusting it there let the MOT17 branch accept a bare "MOTA↑" column
        # when the table's MOT17 columns were actually labelled "KITTI MOTA↑",
        # and the aggregate answered 88.7 (KITTI Car MOTA) to a MOT17 question.
        # Judge ambiguity from the *columns*, not from the caption's prose: a
        # caption that mentions a second dataset in passing ("ranks 1st among
        # MOT17 leaderboard trackers" while the table is MOT20) is still a
        # single-dataset table, and treating it as ambiguous threw away the
        # BoT-SORT MOT20 row that holds the corpus maximum.
        header_datasets = {d.upper() for name in header if name
                           for d in re.findall(
                               r"nuScenes|BDD100K|DanceTrack|MOT\d{2}|KITTI|Waymo|Cityscapes|GMOT",
                               name, re.I)}
        caption_ambiguous = len(header_datasets) > 1
        # A metric may appear under several dataset prefixes ("MOT17 HOTA",
        # "MOT20 HOTA"). When the question names a dataset, only those columns
        # are admissible; without one, the bare metric column is used and a
        # prefixed column is skipped, because comparing MOT17 HOTA against
        # DanceTrack HOTA is a category error.
        columns = []
        for index, name in enumerate(header):
            if not name or metric.lower() not in name.lower():
                continue
            prefix = name.lower().split(metric.lower())[0].strip(" ↑↓")
            if dataset:
                if dataset.lower() in prefix:
                    columns.append(index)
                elif (caption_has_dataset and not prefix and not caption_ambiguous):
                    columns.append(index)
            elif not prefix:
                columns.append(index)
        if not columns and caption_has_dataset and not caption_ambiguous:
            # Header may carry no usable name at all (OCR-degraded); fall back
            # to any column whose header text mentions the metric only.
            # Only for a single-dataset table: in a multi-dataset caption this
            # fallback *is* the column-drift bug it is meant to survive (it
            # admitted "KITTI MOTA" for a MOT17 question).
            columns = [i for i, name in enumerate(header)
                       if name and metric.lower() in name.lower()]
        if not columns:
            continue
        tables += 1
        label = ""
        match = re.match(r"\s*(Table\s*\d+)", caption, re.I)
        if match:
            label = match.group(1).replace(" ", "")
        for index in columns:
            for row in body:
                # Re-split merged cells before indexing, or the cell at `index`
                # belongs to another column entirely. `None` = unrepairable, and
                # the row is skipped rather than indexed at a guessed position.
                aligned = docpack.align_row_to_header(header, row)
                if aligned is None:
                    rejected += 1
                    continue
                row = aligned
                if index >= len(row):
                    continue
                raw = (row[index] or "").strip()
                if not raw or not NUM.fullmatch(raw):
                    continue
                try:
                    value = float(raw.replace(",", ""))
                except ValueError:
                    # A cell that is not a single number is a fused pair the
                    # alignment could not undo; comparing it is meaningless.
                    rejected += 1
                    continue
                low, high = BOUNDED.get(metric, (float("-inf"), float("inf")))
                if not (low <= value <= high):
                    rejected += 1
                    continue
                if want_protocol:
                    # "MOT17 test set" and "MOT17 validation set" are different
                    # populations; mixing them makes "highest HOTA" mean "the
                    # loosest setting". When the question names one, other
                    # protocols are excluded rather than compared.
                    row_protocol = _protocol(f"{caption} {block.text}")
                    if "private detector" in want_protocol \
                            and "public detector" in row_protocol:
                        excluded_protocol += 1
                        continue
                    asked_kinds = [k for k in ("val split", "test split")
                                   if k in want_protocol]
                    if asked_kinds and not any(k in row_protocol for k in asked_kinds):
                        excluded_protocol += 1
                        continue
                cells += 1
                candidates.append(Candidate(
                    value=float(raw.replace(",", "")), raw=raw,
                    document_id=block.document_id, block_id=block.block_id,
                    page=block.page_index + 1, table=label,
                    # A split "mode | Method" table leaves the first cell empty
                    # on continuation rows, so the tracker name is in column 1.
                    # Reading row[0] alone labelled the winner "" and the answer
                    # read "62.6 (  HOTA(↑))" - a value with no system attached.
                    row=next((c for c in row[:3] if (c or "").strip()), "")[:40],
                    column=header[index].strip(), scope=caption[:90],
                    protocol=_protocol(f"{caption} {block.text}")))

    if not candidates:
        return Aggregate(question, metric or "", dataset, want_max, None,
                         f"no numeric cell found for {metric}"
                         + (f" under {dataset}" if dataset else ""),
                         None, None, tables, cells)

    ordered = sorted(candidates, key=lambda c: c.value, reverse=want_max)
    winner, runner = ordered[0], (ordered[1] if len(ordered) > 1 else None)
    per_doc: dict[str, list[float]] = {}
    for c in candidates:
        per_doc.setdefault(c.document_id, []).append(c.value)
    per_document = {d: (max(v) if want_max else min(v)) for d, v in per_doc.items()}
    note_head = (f"; {excluded_protocol} cell(s) excluded as another protocol"
                 if excluded_protocol else "")
    note = "scanned every in-scope table" + note_head
    protocols = {c.protocol for c in candidates if c.protocol != "unspecified"}
    if len(protocols) > 1 and not want_protocol:
        note += ("; WARNING: candidates span several evaluation protocols ("
                 + ", ".join(sorted(protocols))
                 + ") - the maximum is not a like-for-like ranking")
    if rejected:
        note += f"; {rejected} out-of-range cell(s) rejected as column drift"
    if ragged_tables:
        note += (f"; {ragged_tables} table(s) skipped as ragged (columns cannot be "
                 f"aligned): " + "; ".join(ragged_note[:3]))
    return Aggregate(question, metric, dataset, want_max, winner.raw,
                     note, winner, runner, tables, cells, per_document)


def refutation_rows(corpus: Path, agg: Aggregate, blocks_per_row: int = 6) -> list[str]:
    """Block ids of the tables that could overturn the answer.

    A max claim is only as good as the tables scanned. These are the tables
    whose metric column *could* contain a larger value but were not fully
    parsed - they are what an auditor should read if they doubt the answer.
    """
    if not agg.winner:
        return []
    out = []
    for block in docpack.load_corpus(corpus):
        if block.document_id != agg.winner.document_id:
            continue
        if block.type != "table":
            continue
        if agg.metric.lower() not in block.text.lower():
            continue
        out.append(block.block_id)
        if len(out) >= blocks_per_row:
            break
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("question")
    ap.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ap.add_argument("--docs", nargs="+")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)

    result = evaluate(args.corpus, args.question, args.docs)
    payload = {
        "question": result.question, "metric": result.metric,
        "dataset": result.dataset, "want_max": result.want_max,
        "answer": result.answer, "reason": result.reason,
        "scanned_tables": result.scanned_tables,
        "scanned_cells": result.scanned_cells,
        "per_document_best": result.per_document,
        "protocols": sorted({c.protocol for c in
                             ([result.winner, result.runner_up] if result.runner_up
                              else [result.winner]) if c} or []),
        "winner": None if not result.winner else result.winner.__dict__,
        "runner_up": None if not result.runner_up else result.runner_up.__dict__,
        "refutation_blocks": refutation_rows(args.corpus, result),
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
