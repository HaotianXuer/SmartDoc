#!/usr/bin/env python3
"""Document-specific context packing + consistency audit for PaperWeave corpora.

Commands:
  pack   -- build a budgeted evidence pack for a question, keeping every
            numeric/condition-bearing block verbatim and citing each one by
            (document_id, block_id, page).
  audit  -- compare numeric facts across full text, a wider pack and the
            budgeted pack, and report fidelity / coverage / agreement.
  plan   -- split one long document into reading batches that cover it exactly.
  fetch  -- resolve citations back to source blocks, e.g. after compaction.

The audit is model-agnostic: it compares extracted facts, so it works offline
and never depends on a model's self-report.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Sequence

DEFAULT_CORPUS = Path("/home/user/agent/DSH/workspace/paperweave-trial")
DEFAULT_TOKENIZER = "/home/user/agent/models/Qwen3.5-35B-A3B"

STOP = set("""a an the of for and or to in on at by with from as is are was were be been
this that these those we our it its their they them than then which who whom whose
what when where why how does do did can could should would may might not no yes
into over under between among more most less least very also such using used use
""".split())

METRIC_WORD = re.compile(
    r"(?i)\b(HOTA|MOTA|IDF1|AssA|AssR|FPS|IoU|IDs|Frag|FP|FN|threshold|accuracy|"
    r"performance|faster|slower|higher|lower|improve[sd]?|decrease[sd]?|increase[sd]?)\b"
)
NUM_RE = re.compile(r"(?<![\w.])[-+]?\d+(?:[.,]\d+)*(?:%|×10\^\{?[-\d]+\}?)?")
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\[])")
# Numeric bracket groups that are purely citation lists, e.g. "[12, 13-15]".
CITATION_RE = re.compile(r"\[\s*\d+(?:\s*[,\u2013-]\s*\d+)*\s*\]")


# --------------------------------------------------------------------------- io
@dataclass
class Block:
    block_id: str
    document_id: str
    work_id: str
    title: str
    section: str
    page_index: int  # 0-based, PDF physical page
    text: str
    type: str = "text"
    # Figure/table crop on disk, relative to the corpus (None when unavailable).
    asset: str | None = None

    @property
    def page(self) -> int:
        return self.page_index + 1

    @property
    def cite(self) -> str:
        return f"{self.document_id}:{self.block_id}:p{self.page}"


def load_figure_text(corpus: Path) -> dict[str, str]:
    """Vision descriptions produced by vlm_caption.py, keyed by block_id."""
    out: dict[str, str] = {}
    for path in sorted((corpus / "papers").glob("*/figure_text.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            text = (row.get("description") or "").strip()
            if text:
                out[row["block_id"]] = text
    return out


def load_chart_text(corpus: Path) -> dict[str, str]:
    """Chart readings produced by tools/chart_read.py, keyed by block_id.

    A chart's numbers are not in its caption and not in its vision description
    ("the x-axis is FPS, the y-axis is MOTA"), so a text-only pack cannot answer
    "what is ByteTrack's MOTA in this plot". Reading each chart once and storing
    the points as text makes those numbers retrievable by ordinary BM25/dense
    search - no image in the query, no VLM at query time.

    Only high-confidence readings are written by `tools/rescore_chart.py`;
    a low-confidence read is kept in the report, not in the index, because a
    wrong number in a searchable block is worse than a missing one.
    """
    path = corpus / "chart_text.jsonl"
    if not path.exists():
        return {}
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        text = (row.get("text") or "").strip()
        if text:
            out[row["block_id"]] = text
    return out


def load_corpus(corpus: Path) -> list[Block]:
    db = corpus / "indexes" / "search.sqlite3"
    if not db.exists():
        raise SystemExit(f"no search index at {db}")
    order: dict[str, dict] = {}
    for path in sorted((corpus / "papers").glob("*/blocks.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            raw = json.loads(line)
            order[raw["block_id"]] = raw
    figure_text = load_figure_text(corpus)
    chart_text = load_chart_text(corpus)
    blocks: list[Block] = []
    with sqlite3.connect(db) as conn:
        rows = conn.execute(
            "select work_id, document_id, block_id, title, section, page_index, text "
            "from blocks order by page_index, id"
        )
        for work_id, doc_id, block_id, title, section, page, text in rows:
            raw = order.get(block_id, {})
            if block_id in figure_text and "[visual]" not in text:
                # A caption says what the figure is *about*; the description says
                # what it *shows*. Keeping both makes the block answerable and
                # keeps the caption verbatim for citation.
                # Guarded against double-append: 44 figure blocks have no caption
                # at all, and for those sync_layers writes the description into
                # the block text so they can be indexed at all. Without the guard
                # those blocks would carry the description twice.
                text = f"{text}\n[visual] {figure_text[block_id]}"
            if block_id in chart_text and "[chart]" not in text:
                # Same guard as [visual]: sync_layers may already have written
                # the reading into the sqlite row, and the pack must not carry
                # the points twice.
                text = f"{text}\n[chart] {chart_text[block_id]}"
            blocks.append(
                Block(
                    block_id=block_id,
                    document_id=doc_id,
                    work_id=work_id,
                    title=title or "",
                    section=section or "unknown",
                    page_index=int(page),
                    text=text or "",
                    type=raw.get("type", "text"),
                    asset=raw.get("asset_path"),
                )
            )
    return stitch_split_tables(blocks)


def stitch_split_tables(blocks: list[Block]) -> list[Block]:
    """Join table fragments a parser split across a page or column break.

    Merging happens at load time so every consumer (pack, audit, fetch) sees
    the same rows. The merge is conservative and reports its grounds; a wrong
    merge would be worse than a missed one, so ambiguous pairs stay separate.
    """
    import tables as _tables

    table_blocks = [
        _tables.TableBlock(b.block_id, b.document_id, b.page_index, b.text)
        for b in blocks if b.type == "table"
    ]
    if len(table_blocks) < 2:
        return blocks
    merged, report = _tables.stitch(table_blocks)
    if not report:
        return blocks
    merged_text = {m.block_id: m.html for m in merged}
    absorbed = {r["second"] for r in report}
    out: list[Block] = []
    for b in blocks:
        if b.block_id in absorbed:
            continue
        if b.type == "table" and b.block_id in merged_text:
            b = Block(b.block_id, b.document_id, b.work_id, b.title, b.section,
                      b.page_index, merged_text[b.block_id], b.type, b.asset)
        out.append(b)
    return out


# --------------------------------------------------------------------- tokens
class Counter:
    """Exact Qwen token count when the tokenizer is available, else chars/3."""

    def __init__(self, model_dir: str | None = DEFAULT_TOKENIZER):
        self.tok = None
        self.mode = "chars/3"
        if model_dir and Path(model_dir).exists():
            try:
                from transformers import AutoTokenizer

                self.tok = AutoTokenizer.from_pretrained(model_dir, trust_remote_code=True)
                self.mode = f"tokenizer:{Path(model_dir).name}"
            except Exception as exc:  # pragma: no cover - offline fallback
                print(f"[warn] tokenizer unavailable ({exc}); using chars/3", file=sys.stderr)

    def __call__(self, text: str) -> int:
        if self.tok is not None:
            return len(self.tok(text, add_special_tokens=False).input_ids)
        return max(1, len(text) // 3)


# ----------------------------------------------------------------------- tables
def numeric_cells_in_row(row: Sequence[str]) -> bool:
    """A row is treated as data when half of its cells carry numbers."""
    filled = [c for c in row if c]
    if not filled:
        return False
    return sum(1 for c in filled if NUM_RE.fullmatch(c)) * 2 >= len(filled)


def table_to_rows(html: str) -> tuple[list[str], list[list[str]]]:
    """Flatten an HTML table into (headers, rows); colspan cells are repeated."""
    rows: list[list[str]] = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        cells: list[str] = []
        # MinerU emits <th> for header rows of office documents while its PDF
        # path emits <td> everywhere; accepting only <td> silently dropped the
        # whole header and shifted every column by one.
        for attrs, body in re.findall(r"<t[dh]([^>]*)>(.*?)</t[dh]>", tr, re.S):
            m = re.search(r'colspan="(\d+)"', attrs)
            span = int(m.group(1)) if m else 1
            value = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", body)).strip()
            cells.extend([value] * span)
        rows.append(cells)
    if not rows:
        return [], []
    # A leading group-header row can be narrower than the data rows (colspan
    # cells are already expanded but the groups need not cover every column).
    # Pad everything to the true width first, otherwise render_table truncates
    # the last columns and numbers silently disappear.
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]

    # Merge leading header rows into one. A second row joins the header only
    # when it carries no numbers and the header still has holes to fill, e.g.
    # an empty spanning row above the real "HOTA | MOTA | ..." labels.
    header = rows[0][:]
    n_head = 1
    for row in rows[1:]:
        if n_head >= 3 or numeric_cells_in_row(row):
            break
        if all(c for c in header):
            break
        header = [f"{a} {b}".strip() if b and b not in a else (a or b)
                  for a, b in zip(header, row)]
        n_head += 1
    header = split_merged_header(header)
    return header, rows[n_head:]


SPLITTABLE_METRICS = ("HOTA", "MOTA", "IDF1", "AssA", "AssR", "DetA", "MOTP",
                      "mAP", "FPS", "FP", "FN", "IDs", "IDSW", "MT", "ML", "Frag")


def split_merged_header(header: list[str]) -> list[str]:
    """Split a header cell that holds several metric names into separate columns.

    MinerU drops the vertical rules inside a header band: ByteTrack's table 5
    header is one cell containing "MOTA\u2191 IDF1\u2191 HOTA\u2191", so the parsed
    header has 6 cells where the table has 8 columns and every row is off by
    two. The cells still name the metrics in column order, so the split is not
    a guess about values - only about labels - and is applied only when the
    tokens are recognised metric names. "MOT17 MOTA" is *not* split, because
    that is one column with a dataset prefix.
    """
    out: list[str] = []
    pending_placeholders = 0
    for name in header:
        if not name.strip() and pending_placeholders:
            # MinerU emits one empty <td> per column the merged header covered;
            # those placeholders are now redundant because the split restored
            # the real columns. Consume them instead of letting them shift
            # every later label right.
            pending_placeholders -= 1
            continue
        pending_placeholders = 0
        tokens = name.split()
        if len(tokens) < 2:
            out.append(name)
            continue
        merged = [t for t in tokens if t.strip("\u2191\u2193() ") in SPLITTABLE_METRICS]
        if len(merged) < 2:
            out.append(name)
            continue
        before = len(out)
        group: list[str] = []
        for token in tokens:
            bare = token.strip("()\u2191\u2193 ")
            if bare in SPLITTABLE_METRICS and group:
                out.append(" ".join(group))
                group = [token]
            elif bare in SPLITTABLE_METRICS:
                out.append(token)
                group = []
            else:
                group.append(token)
        if group:
            out.append(" ".join(group))
        pending_placeholders = (len(out) - before) - 1
    return out


def table_caption(html: str) -> str:
    tail = html.split("</table>")[-1]
    return re.sub(r"\s+", " ", tail).strip()


def numeric_cells(text: str) -> list[str]:
    return NUM_RE.findall(text)


COUNT_NUM = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?(?![\w.])")
# Metric columns whose values are bounded percentages. Used only to test whether
# an alignment hypothesis is numerically plausible - never to invent a value.
BOUNDED_METRICS = {"HOTA", "MOTA", "IDF1", "AssA", "AssR", "DetA", "MOTP", "mAP"}


CITE_BRACKET = re.compile(r"\[\s*\d+(?:\s*[,\u2013-]\s*\d+)*\s*\]")
# Header words that mark a column as holding a number. Everything else
# ("Tracker", "Method", "Backbone") is a label column and must be left alone.
NUMERIC_HEADER = re.compile(
    r"(?i)HOTA|MOTA|IDF1|AssA|AssR|DetA|MOTP|mAP|FPS|Hz|Time|FP|FN|IDS|IDSW|Frag|"
    r"MT|ML|TPR|FNR|\u2191|\u2193|\u00b1|%|speed")


def _counts_in(cell: str) -> list[str]:
    """Numbers in a cell, ignoring citation markers such as "[83]"."""
    return COUNT_NUM.findall(CITE_BRACKET.sub(" ", cell))


def numeric_columns(header: list[str]) -> list[int]:
    return [i for i, name in enumerate(header) if name and NUMERIC_HEADER.search(name)]


def align_row_to_header(header: list[str], row: list[str]) -> list[str] | None:
    """Re-split a row whose merged cells swallowed column boundaries.

    MinerU merges cells whenever its layout model loses a vertical rule:
    ByteTrack Table 5 comes out as ``['ByteTrack (ours)', '77.8', '75.2',
    '61.3', '26249', '87594 1223 17.5', '']`` - FN, IDs and FPS crammed into one
    string with later columns empty. Reading index 3 as HOTA then answers with
    a false-positive count, which is how an "exact" aggregate produced 88863
    for "highest HOTA on MOT20".

    Reconstruction takes the header's numeric columns as the target shape and
    assigns the row's numbers to them in order, leaving label columns intact.
    That is admissible only when the counts agree exactly (numbers == numeric
    columns); otherwise None is returned and callers must refuse the row.
    Guessing a split is exactly how a 77.8 turns into a 88863.

    Numbers inside "[83]" are citations, not values, and are excluded - the
    first attempt counted them and shifted every row by one.
    """
    if not header:
        return None
    cols = numeric_columns(header)
    if not cols:
        return None
    cells = (row + [""] * len(header))[: len(header)]
    counts = [_counts_in(cell) for cell in cells]
    # Digits glued to letters are labels, not values: "ECCV2020" is a venue and
    # year, and treating its 2020 as a countable number both inflated the row's
    # number count and looked like an unreadable fusion. Only a bare numeric
    # token that COUNT_NUM could not parse ("34.037.7") is a real fusion.
    glued = re.compile(r"(?<![\d.])[^\s]*[A-Za-z][^\s]*\d[^\s]*(?![\d.])")
    stripped = [glued.sub(" ", CITE_BRACKET.sub(" ", cell)) for cell in cells]
    if any(re.search(r"\d", cell) and not got
           for cell, got in zip(stripped, counts)):
        return None
    # Two values fused without even a space: "34.037.7" (MOTA 34.0, FPS 37.7).
    # The pattern is a number, a dot, then another number's integer part.
    if any(re.fullmatch(r"\d+\.\d+\.\d+", n) and len(n) >= 7
           for c in counts for n in c):
        return None
    if any(len(n) >= 8 and "," not in n for c in counts for n in c):
        # A digit run this long is two adjacent counts fused by a lost boundary
        # ("1463474653" = FN 146347 + IDs 4653). It is one token, so no count
        # comparison can detect it, and trusting it silently fills one column
        # with another column's number.
        return None
    if all(len(c) <= 1 for c in counts):
        # No cell swallowed a boundary, so the parse's own positions stand even
        # when the row is sparse ("HOTA" left empty because the paper left it
        # empty). Sparse is not the same as shifted and must not be "repaired".
        return cells
    numbers = [n for cell in cells for n in _counts_in(cell)]
    if len(numbers) != len(cols):
        return None
    out = ["" for _ in header]
    for index in range(len(header)):
        if index not in cols:
            out[index] = cells[index]
    for index, value in zip(cols, numbers):
        out[index] = value
    return out


# ------------------------------------------------------------------------ pack
def render_table(block: Block) -> str:
    """Keep every cell verbatim, drop HTML weight, and pin the table caption."""
    caption = table_caption(block.text)
    header, body = table_to_rows(block.text)
    label = ""
    m = re.match(r"(Table\s*\d+)\.?", caption, re.I)
    if m:
        label = m.group(1)
    lines = [caption] if caption else []
    if header:
        lines.append("| " + " | ".join(header) + " |")
        lines.append("|" + "|".join("---" for _ in header) + "|")
        for row in body:
            aligned = align_row_to_header(header, row)
            # `None` means the row cannot be re-split without guessing, so the
            # parse is kept verbatim: a visibly merged cell is honest, an
            # invented boundary is not.
            cells = (aligned if aligned is not None
                     else (row + [""] * len(header))[: len(header)])
            lines.append("| " + " | ".join(cells) + " |")
    else:
        lines.append(block.text.strip())
    return "\n".join(lines)


@dataclass
class PackItem:
    block: Block
    reason: str
    score: float

    def render(self) -> str:
        body = render_table(self.block) if self.block.type == "table" else self.block.text.strip()
        if self.block.asset and self.block.type in ("image", "chart"):
            # A caption alone cannot answer "what does the chart show"; the
            # pack has to name the crop so a multimodal request can attach it.
            body = f"{body}\n[image: {self.block.asset}]"
        return f"[{self.block.cite}] ({self.block.section})\n{body}"


@dataclass
class Pack:
    question: str
    budget: int
    counter_name: str
    items: list[PackItem] = field(default_factory=list)
    dropped: int = 0
    # Deterministic facts the index settled before any model saw the pack, e.g.
    # {"aggregate": "HOTA/MOT20 max = 63.3 (Table4 BoT-SORT-ReID HOTA↑ ...)"}.
    # Kept out of `text` so the pack still measures pure evidence tokens, but
    # available to the caller who wants to answer without a generation.
    notes: dict = field(default_factory=dict)

    @property
    def text(self) -> str:
        return "\n\n".join(item.render() for item in self.items)



def _relevance_terms(question: str) -> set[str]:
    terms = {k.lower() for k in _keywords(question)}
    terms.update(t for t in re.findall(r"[A-Za-z][A-Za-z0-9\-]+", question) if len(t) > 2)
    return terms


def _keywords(question: str) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9.\-]+|\d+(?:\.\d+)?", question)
    return [w for w in words if w.lower() not in STOP and (len(w) > 2 or w.isdigit())]


_GENERIC_QUERY = {"hota", "mota", "idf1", "assa", "deta", "paper", "table",
                  "tracking", "tracker", "multi", "object", "results", "result",
                  "test", "dataset", "benchmark", "method", "methods"}


def _ft_query(keywords: Sequence[str]) -> str:
    # FTS5 boolean OR of quoted terms; quotes keep dot/hyphen tokens literal.
    return " OR ".join(f'"{k}"' for k in dict.fromkeys(keywords))


def _fts_hits(conn: sqlite3.Connection, query: str, limit: int = 40) -> dict[str, float]:
    if not query:
        return {}
    try:
        rows = conn.execute(
            "select b.block_id, bm25(blocks_fts) from blocks_fts "
            "join blocks b on b.id = blocks_fts.rowid "
            "where blocks_fts match ? order by bm25(blocks_fts) limit ?",
            (query, limit),
        ).fetchall()
    except sqlite3.OperationalError:
        return {}
    return {bid: -score for bid, score in rows}  # larger is better


def _discriminative(terms: Sequence[str], blocks: Sequence[Block],
                    max_ratio: float = 0.08, limit: int = 16) -> list[str]:
    """Drop rewritten terms that occur in too many in-scope blocks to discriminate.

    The local model answers with a topic list, not a query: half of it is the
    paper's own subject ("multi-object", "tracking", "model"), which appears on
    every page. Those terms have near-zero IDF and would otherwise drown the two
    or three words that actually narrow the search.
    """
    if not terms or not blocks:
        return list(terms)
    total = sum(1 for b in blocks if b.text.strip()) or 1
    kept: list[str] = []
    for term in terms:
        low = term.lower()
        hits = sum(1 for b in blocks if low in b.text.lower())
        if hits / total <= max_ratio:
            kept.append(term)
        if len(kept) >= limit:
            break
    # Dataset and metric names are few-token, high-signal, and often absent from
    # a specific paper, so they pass the ratio test cheaply; the cap must be wide
    # enough not to truncate them off the tail of the model's list.
    return kept


def _mentions_figure(question: str, caption: str) -> bool:
    """True when the question points at the same figure number as the caption."""
    asked = re.findall(r"(?:图|圖|figure|fig\.?)\s*([0-9]+)", question, re.I)
    if not asked:
        return False
    shown = re.findall(r"(?:图|圖|figure|fig\.?)\s*([0-9]+)", caption[:200], re.I)
    return bool(set(asked) & set(shown))


def _shares_chart_label(question: str, text: str) -> bool:
    """True when the question names a legend label printed in the chart reading.

    Labels are the part of a chart reading that is searchable by a human
    question: `ByteTrack=(30, 80)`. A label must be at least 3 characters and
    must not be a common metric word, or every chart would match.
    """
    reading = text.split("[chart]", 1)[-1]
    labels = {m.group(1).strip() for m in
              re.finditer(r"([^;≈=]+)[≈=]\([-\d.]+, *[-\d.]+\)", reading)}
    wanted = {lab.lower() for lab in labels
              if len(lab) >= 3 and lab.lower() not in _GENERIC_CHART_WORDS}
    if not wanted:
        return False
    low = question.lower()
    return any(lab in low for lab in wanted)


_GENERIC_CHART_WORDS = {"ours", "other", "method", "tracker", "result", "figure",
                        "plot", "value", "name", "series", "o", "the"}


def build_pack(
    corpus: Path,
    question: str,
    budget: int,
    counter: Counter,
    must_number: bool = True,
    docs: Sequence[str] | None = None,
    retrieval: str = "hybrid",
    rewrite: bool = True,
    lexical_weight: float = 1.0,
    dense_weight: float = 1.0,
) -> Pack:
    """Build a budgeted evidence pack.

    ``docs`` limits the corpus to the documents the question is actually about.
    Page numbers repeat across documents, so both page scoping and neighbour
    lookups must be keyed by (document_id, page_index), never by page alone.
    ``rewrite`` adds LLM-proposed English search terms for a Chinese question;
    it only widens recall, since pack text and numbers still come from source.
    """
    # The dense cache lives per corpus, not per question scope. Building it from
    # a doc-filtered list shrank the cache to that subset and every later
    # question scored against 101 blocks instead of 496. Encode the full corpus
    # once, then restrict *hits* to the requested documents.
    every_block = load_corpus(corpus)
    blocks = every_block
    if docs:
        wanted = {d for d in docs}
        blocks = [b for b in blocks if b.document_id in wanted]
    by_id = {b.block_id: b for b in blocks}
    import hybrid as _hybrid

    extra, english_query = _hybrid.expand_query(question)
    # The glossary is a closed vocabulary; the local model covers what it missed.
    # These terms only ever enter the query, never the rendered pack.
    import rewrite as _rewrite
    # A rewrite is a recall-only aid for the *fused* ranking. Measured on the
    # 29-table benchmark it lifted hybrid recall 26->27/29 and median rank 10->7,
    # but dropped pure BM25 27->26: an OR-query of extra terms only adds noise
    # when there is no dense side to arbitrate. So gate it to hybrid.
    use_rewrite = rewrite and retrieval == "hybrid"
    llm_terms = _rewrite.rewrite(question, corpus) if use_rewrite else []
    # The frequency filter exists because an OR-query of common words dilutes the
    # lexical ranking. The embedding side has the opposite tolerance: every term
    # is averaged into one vector, so a common word costs little and a *rare*
    # correct word ("evaluation" when the ask is "怎么评估") is decisive. Applying
    # the filter to both sides dropped exactly those words and cost a question.
    # So: dense gets the full rewrite, lexical gets the discriminative half.
    #
    english_query = " ".join([english_query] + llm_terms)
    lex_terms = _discriminative(llm_terms, blocks) if llm_terms else []
    kw = list(dict.fromkeys(_keywords(question) + _hybrid._keywords_en(extra) + lex_terms))
    conn = sqlite3.connect(corpus / "indexes" / "search.sqlite3")
    lexical = _fts_hits(conn, _ft_query(kw))
    conn.close()

    lexical = {bid: sc for bid, sc in lexical.items() if bid in by_id}
    dense: dict[str, float] = {}
    if retrieval in ("dense", "hybrid"):
        # The dense index is cached on disk and rebuilt only when the corpus grows.
        idx = _hybrid.ensure_dense_index(corpus, every_block)
        dense = {bid: sc for bid, sc in idx.search(english_query, k=40).items() if bid in by_id}

    if retrieval == "bm25":
        hits = lexical
    elif retrieval == "dense":
        hits = dense
    else:
        hits = _hybrid.rrf_fuse([lexical, dense],
                                 weights=(lexical_weight, dense_weight))

    # A rare term that co-occurs with the ask is a stronger anchor than BM25
    # density, and tables are exactly where it fails: "CrowdTrack HOTA in the
    # StrongSORT MOT17 table" put Table IV at rank 120 of 299 because
    # "CrowdTrack" appears once in a 4.7KB table and many times across the
    # paper's intro and ablations, and BM25 divides by length. The question's
    # own rare words do not need a length norm - a block either prints them or
    # it does not - so blocks containing *all* of the rarest query terms are
    # admitted alongside the fused ranking. This is a conjunctive OR-arm, not a
    # replacement: recall can only grow, and the admission tier below still
    # decides which evidence survives the budget.
    rare_terms = [t for t in kw if re.fullmatch(r"[A-Za-z][A-Za-z0-9.\-]{2,}", t)
                  and t.lower() not in _GENERIC_QUERY]
    rare_terms.sort(key=lambda t: sum(1 for b in blocks if t.lower() in b.text.lower()))
    rare_terms = [t for t in rare_terms
                  if sum(1 for b in blocks if t.lower() in b.text.lower()) <= 3][:3]
    if rare_terms:
        conjunct = [b for b in blocks
                    if all(t.lower() in b.text.lower() for t in rare_terms)]
        if conjunct:
            # Rank-to-score conversion keeps this on the same scale as the fused
            # list: the best conjunctive hit is placed just above the median
            # fused hit, so it enters the pack but does not outrank an exact
            # number or table-name anchor.
            base = sorted(hits.values())[len(hits) // 2] if hits else 0.0
            for offset, block in enumerate(conjunct[:8]):
                hits[block.block_id] = max(hits.get(block.block_id, 0.0),
                                           base + 0.001 * (8 - offset))

    # Sections touched by the top hits become "neighbourhoods" that add context.
    # FTS searches the whole index, so a doc-scoped pack still sees hits from
    # other documents. Drop those before deriving page/section neighbourhoods.
    ranked = sorted(
        ((bid, score) for bid, score in hits.items() if bid in by_id),
        key=lambda kv: kv[1], reverse=True,
    )
    # A question that names a table number ("Table 5 分别是哪方面的实验") has
    # already told us which block it wants. Retrieval cannot honour that across
    # documents: the same number exists in every paper that has five tables, and
    # the fused score prefers whichever document the other terms happen to match,
    # so the second paper's Table 5 never entered the pack. Anchor every
    # in-scope table carrying that number instead of hoping it ranks.
    wanted_tables = set(re.findall(r"(?:[Tt]able|表)\s*(\d+)", question))
    # "OC-SORT 论文和 Survey 论文" names two specific papers; anchor tables only
    # in those. "三篇论文" means every paper. Titles are matched on their
    # distinctive words, not on the id, because a user never types the id.
    named_docs: set[str] = set()
    short_titles = {b.document_id: b.title for b in blocks if b.title}
    qlow = question.lower()
    # Names a user can plausibly type: the full title (including the subtitle
    # after the colon - "Survey and Experiments" is how people refer to that
    # paper) plus the source filename. Generic words are dropped because every
    # title here contains them.
    generic = {"multi", "object", "tracking", "bench", "benchmark", "paper",
               "towards", "robust", "rethinking", "experiments", "experiment"}
    scores: dict[str, int] = {}
    for doc_id, title in short_titles.items():
        tokens = {t for t in re.split(r"[^a-z0-9]+", title.lower())
                  if len(t) >= 4 and t not in generic}
        scores[doc_id] = sum(1 for t in tokens if t in qlow)
    best = max(scores.values(), default=0)
    if best:
        named_docs = {d for d, sc in scores.items() if sc == best}
    every_doc = bool(re.search(r"三篇|两篇|所有论文|全部论文|各篇|每篇", question))
    # A question spans documents when it names several, or asks about all of
    # them. "分别" alone does not count: "HOTA、MOTA 分别是多少" is one table.
    multi_doc = every_doc or len(named_docs) >= 2

    # A value the question prints ("76.54", "121") is a stronger anchor than any
    # term: it is not a word, so BM25 cannot stem it and every numeric table
    # embeds alike, yet equality against the number index is exact. Without this
    # anchor the block that prints the value ranks wherever its surrounding
    # prose happens to land.
    number_anchors: set[str] = set()
    _asked_values: list[str] = []
    if not docs:
        try:
            import docindex as _docindex
            for hit in _docindex.lookup_numbers(corpus, question):
                number_anchors.add(hit["block_id"])
                if hit["value"] not in _asked_values:
                    _asked_values.append(hit["value"])
        except Exception:  # a missing numbers index must not break packing
            number_anchors = set()

    # Route before packing when the caller did not scope the question and the
    # corpus is wide enough that "cover every document" stops fitting. The card
    # line is ~80 tokens per document, so routing 30 papers costs 2.4K against a
    # 8K pack; the alternative (selecting blocks from all 30) spends the budget
    # on whichever paper matches the wording best and silently drops the rest.
    routed: list[str] = []
    if not docs and len({b.document_id for b in blocks}) > 3:
        try:
            import docindex as _docindex
            cards = _docindex.load_cards(corpus)
            if cards:
                terms = list(dict.fromkeys(
                    _keywords(question) + _hybrid._keywords_en(extra) + llm_terms))
                named = {h["document_id"] for h in
                         _docindex.lookup_numbers(corpus, question)}
                scored = []
                for doc_id, card in cards.items():
                    sc, matched = _docindex.score_card(
                        dict(card, _asked=named if doc_id in named else ()),
                        question, terms)
                    if doc_id in named:
                        sc += 8.0
                    scored.append((doc_id, sc))
                scored.sort(key=lambda kv: kv[1], reverse=True)
                # Keep a document only if it is competitive with the best one.
                # "Score > 0" kept 5 of 6 papers on a question whose only real
                # discriminator was one number: every MOT paper mentions HOTA
                # and MOT20, so every MOT paper scored > 0 and routing spent
                # prompt tokens (and pack budget) without removing anything.
                # The margin is relative because card scores are not calibrated
                # across corpora; 0.6 keeps a second paper that is clearly in
                # the running while dropping ones that only share vocabulary.
                best = scored[0][1] if scored else 0.0
                keep = [d for d, sc in scored
                        if sc > 0 and sc >= 0.6 * best][:6] or [scored[0][0]]
                routed = keep
                # A positive card score is weak evidence. When the best document
                # clears only a fraction of what a decisive document would score
                # (a numeric hit alone is +8, a named dataset +3), the route is
                # a guess: "which paper uses GRB data" scores 0.5 on the only
                # relevant paper, and taking it at face value sent the whole
                # pack to a paper that does not mention GRBs. Below this floor
                # the router abstains and the corpus stays whole, so block
                # retrieval - which sees the actual words - decides.
                if best >= 2.0:
                    blocks = [b for b in blocks if b.document_id in set(keep)]
                    by_id = {b.block_id: b for b in blocks}
                else:
                    routed = []
        except Exception:
            routed = []

    # A superlative question ("MOT20 测试集上报告的最高 HOTA") has no lexical
    # handle: every MOT table that mentions MOT20 and HOTA scores alike, so the
    # winner enters the budget only by luck of ordering. On the six-paper corpus
    # BoT-SORT Table 4 (the corpus maximum, 63.3) lost to its own Table 3 (MOT17)
    # eight times out of eight, and the model then answered 65.0 - the MOT17
    # value - with full confidence. The comparison is deterministic work on
    # structured data, so the index solves it and the pack carries the winning
    # table as an anchor. `aggregate` refuses when the ask is not an aggregate,
    # so this adds nothing on ordinary questions.
    aggregate_anchor: set[str] = set()
    aggregate_note = ""
    if True:
        try:
            import aggregate as _aggregate
            # Scope the scan to the caller's documents. A fan-out worker must
            # report *its own* paper's extreme value, not the corpus winner's -
            # the judge does the comparison. Evaluating corpus-wide inside a
            # one-document pack anchored a table that document does not contain
            # (the anchor is dropped as out of scope) and left the worker with
            # prose that mentions the dataset but never prints the number.
            _agg = _aggregate.evaluate(corpus, question,
                                       list(docs) if docs else None)
            if _agg.answer is not None and _agg.winner is not None:
                aggregate_anchor = {_agg.winner.block_id}
                aggregate_note = (
                    f"aggregate: {_agg.metric}{('/' + _agg.dataset) if _agg.dataset else ''}"
                    f" {'max' if _agg.want_max else 'min'} = {_agg.answer}"
                    f" ({_agg.winner.table} {_agg.winner.row} {_agg.winner.column},"
                    f" {_agg.winner.document_id[-6:]}:p{_agg.winner.page})")
        except Exception:
            aggregate_anchor = set()

    named_tables: set[str] = set()
    if wanted_tables:
        for b in blocks:
            if b.type != "table":
                continue
            cap = table_caption(b.text)
            m = re.match(r"\s*(?:Table|表)\s*(\d+)", cap, re.I)
            if not m or m.group(1) not in wanted_tables:
                continue
            # In-scope documents are already narrowed by `blocks`, so "not
            # named" means "the only paper under consideration".
            if every_doc or not named_docs or b.document_id in named_docs:
                named_tables.add(b.block_id)

    # `ranked` was computed before routing and still names blocks in documents
    # the router dropped; indexing `by_id` with those ids raised KeyError on the
    # first >5-document question. Filter to the surviving scope.
    in_scope = [(bid, sc) for bid, sc in ranked if bid in by_id]
    hot_sections = {(by_id[bid].document_id, by_id[bid].section) for bid, _ in in_scope[:6]}
    hot_pages = {(by_id[bid].document_id, by_id[bid].page_index) for bid, _ in in_scope[:4]}

    items: list[PackItem] = []
    for b in blocks:
        if not b.text.strip():
            continue
        score = hits.get(b.block_id, 0.0)
        reason = None
        names_figure = (
            b.type in ("image", "chart")
            and "[visual]" in b.text
            and _mentions_figure(question, b.text)
        )
        if not names_figure and "[chart]" in b.text:
            # The question does not have to say "Figure 3": asking "what is
            # ByteTrack's MOTA in the plot" names a *label inside the plot*.
            # The reading is the only place that number exists, so when the
            # question shares a legend label with the reading, pin the block.
            # Without this the chart block never competes with the tables that
            # repeat the same tracker names, and the pack answers from a table
            # that may be a different dataset.
            names_figure = _shares_chart_label(question, b.text)
        if b.block_id in aggregate_anchor:
            # The index already decided this table holds the extreme value.
            reason = "aggregate-anchor"
        elif b.block_id in number_anchors:
            # The question prints this value; the block prints it too. Rank it
            # above retrieved prose but below an explicitly named table/figure,
            # because those are the user pointing at a specific object.
            reason = "number-anchor"
        elif b.block_id in named_tables:
            reason = "table-name-anchor"
        elif names_figure:
            # A named figure is the only place its content exists. Take it
            # regardless of rank: FTS/dense score captions near zero because a
            # caption shares almost no tokens with a question about its content.
            reason = "figure-anchor"
        elif score > 0:
            reason = "retrieved"
        elif (b.document_id, b.section) in hot_sections:
            reason = "section-context"
        elif (b.document_id, b.page_index) in hot_pages:
            reason = "page-context"
        elif (
            must_number
            and b.type == "table"
            and numeric_cells(b.text)
            and ((b.document_id, b.page_index) in hot_pages
                 or (b.document_id, b.section) in hot_sections)
        ):
            reason = "table-anchor"
        elif must_number and b.type == "table" and numeric_cells(b.text):
            # Every in-scope numeric table is a candidate at the lowest useful
            # priority. On a tight budget it is simply dropped; when the budget
            # has room, a comparison question gets the complete table set
            # instead of only the pages retrieval happened to surface.
            reason = "table-catalog"
        if reason:
            items.append(PackItem(b, reason, score))

    # Ranking inside a tier uses the fused retrieval score, plus a lexical
    # tie-break. The tie-break only counts terms that can actually occur in the
    # source: a Chinese question's own words never appear in an English paper,
    # so counting them scored every block zero and silently fell back to page
    # order, letting low-value context crowd out the table the question asked for.
    query_terms = [t.lower() for t in kw if re.fullmatch(r"[A-Za-z0-9.\-]+", t)]

    def term_hits(text: str) -> int:
        low = text.lower()
        return sum(1 for t in query_terms if t in low)

    def priority(item: PackItem) -> tuple:
        b = item.block
        # A figure the question names by number outranks everything: its
        # content exists nowhere else, while retrieved prose is interchangeable
        # context that the rest of the pack already covers.
        tier = {"aggregate-anchor": -3,
                "number-anchor": -2, "figure-anchor": -1, "table-name-anchor": -1,
                "retrieved": 0, "table-anchor": 1,
                "page-context": 2, "section-context": 3, "table-catalog": 3}[item.reason]
        # Tables and metric tables carry the numbers a numeric question needs.
        if b.type == "table" and numeric_cells(b.text):
            tier -= 1
        asked_hits = sum(1 for v in _asked_values if v in b.text)
        # Page furniture is noise. Figures are not: a block with a vision
        # description carries real content ("this diagram has CMC / ORU / OCM"),
        # and a figure the question points at is the only place that content
        # exists. Only penalize figures that still have nothing but a caption.
        if b.type in ("page_number", "header", "page_footnote", "list"):
            tier += 2
        elif b.type in ("image", "chart") and "[visual]" not in b.text:
            tier += 2
        elif b.type in ("image", "chart") and score <= 0:
            tier += 1
        if (b.section or "").strip().lower() in ("references", "bibliography") \
                or b.type == "reference":
            is_reference = True
        else:
            is_reference = False
        if is_reference and not asked_hits:
            # A reference list is a lookup target ("who introduced SORT"), never
            # evidence for a topical question. Adding 191 reference blocks made
            # them win the lexical race and crowd out tables (261 of 8K tokens
            # on a MOT20 question). They stay retrievable, below every
            # substantive tier - unless the question prints a value that
            # appears inside that reference (a year, an arXiv id).
            tier += 8
        if not b.text.strip():
            tier += 10
        # Multi-document questions lose to single-document ones under a plain
        # global sort: the document that matches the wording best fills the
        # budget and the other never appears, so "Table 5 in paper A and paper
        # B" gets one table and a confident half-answer. Round-robin across the
        # documents the question actually touches, ranked within each.
        # Within a tier, a block that prints an asked-for number must come
        # before prose that merely matches the wording: on "which paper reports
        # 69.62", the retrieved tier filled the budget with the other paper's
        # introduction while the only two tables printing the value sat behind
        # them. `number_hits` is 0 for everything else, so this changes nothing
        # on questions that name no value.
        return (tier, -asked_hits, -term_hits(b.text), -item.score,
                b.page_index + 0.0 * len(b.document_id))

    items.sort(key=priority)

    def interleave(sequence: list[PackItem]) -> list[PackItem]:
        """Take one item per document in turn, best-ranked first.

        Only used when the request spans documents. A single-document request
        keeps its pure rank order, because there the ordering is the signal.
        """
        touched = {it.block.document_id for it in sequence}
        if len(touched) < 2 or not multi_doc:
            return sequence
        # Round-robin only over the documents the question names; an unnamed
        # document still contributes through the normal retrieved tier.
        focus = named_docs & touched or touched
        buckets: dict[str, list[PackItem]] = {d: [] for d in sorted(focus)}
        others: list[PackItem] = []
        for it in sequence:
            (buckets[it.block.document_id] if it.block.document_id in buckets
             else others).append(it)
        out: list[PackItem] = []
        cursor = 0
        longest = max(len(b) for b in buckets.values())
        for cursor in range(longest):
            for doc in sorted(buckets):
                bucket = buckets[doc]
                if cursor < len(bucket):
                    out.append(bucket[cursor])
        return out + others

    if multi_doc:
        # Two-phase admission for cross-document questions. Round-robin alone
        # still lets one paper's four cheapest table fragments into the budget
        # before another paper gets its single decisive table, because cost is
        # not part of the ordering. Phase 1 admits only the best item per
        # document (so every paper named is represented by its strongest
        # evidence); phase 2 admits the rest in ranked order with what is left.
        first: list[PackItem] = []
        seen_docs: set[str] = set()
        rest: list[PackItem] = []
        for item in items:
            doc_id = item.block.document_id
            if doc_id not in seen_docs and item.reason in (
                    "aggregate-anchor", "number-anchor", "table-name-anchor",
                    "retrieved", "table-anchor"):
                seen_docs.add(doc_id)
                first.append(item)
            else:
                rest.append(item)
        items = first + interleave(rest)

    pack = Pack(question=question, budget=budget, counter_name=counter.mode)
    if aggregate_note:
        pack.notes["aggregate"] = aggregate_note
    used = counter(f"Question: {question}\n")
    kept: list[PackItem] = []
    # Admission with eviction, not first-fit. First-fit made the budget a race
    # that cheap prose always wins: on "CrowdTrack's HOTA in the StrongSORT
    # MOT17 table", 900 tokens of introductions and citations were admitted
    # first and StrongSORT Table IV (1,531 tokens, the only block that answers)
    # did not fit. Two criteria kept failing for that reason and looked like
    # retrieval bugs. A later, higher-priority item may now displace the
    # lowest-priority tail already admitted; the evicted items stay in `items`
    # and can come back later if budget remains, so nothing is lost that a
    # plain first-fit pass would have kept.
    for index, item in enumerate(items):
        cost = counter(item.render() + "\n\n")
        if used + cost <= budget:
            kept.append(item)
            used += cost
            continue
        if item.reason in ("aggregate-anchor", "number-anchor", "figure-anchor",
                           "table-name-anchor"):
            # These were placed by the index or by the question itself; dropping
            # them silently is what produced a confident wrong number before.
            # Admit them even when they overflow, then evict cheaper context.
            evictable_first = [(k, counter(it.render() + "\n\n")) for k, it in enumerate(kept)
                               if it.reason not in ("aggregate-anchor", "number-anchor",
                                                    "figure-anchor", "table-name-anchor")]
            need = cost - (budget - used)
            freed = 0
            drop = set()
            for k, c in reversed(evictable_first):
                drop.add(k)
                freed += c
                if freed >= need:
                    break
            if freed >= need:
                kept = [it for k, it in enumerate(kept) if k not in drop]
                used = counter(f"Question: {question}\n") + sum(
                    counter(it.render() + "\n\n") for it in kept)
                kept.append(item)
                used += cost
                continue
            pack.dropped += 1
            continue
        if item.reason in ("table-catalog", "page-context", "section-context") \
                or item.block.type in ("page_number", "header", "page_footnote"):
            pack.dropped += 1
            continue
        evictable = [(k, counter(it.render() + "\n\n")) for k, it in enumerate(kept)
                     if it.reason in ("retrieved", "table-catalog", "page-context",
                                      "section-context", "table-anchor")
                     and it.block.type != "table"]
        if item.block.type == "table":
            evictable = [(k, c) for k, c in evictable if True]
        room = budget - (used - sum(c for _, c in evictable))
        if any(c >= cost for _, c in evictable) or room >= cost:
            freed = 0
            drop = set()
            for k, c in reversed(evictable):
                drop.add(k)
                freed += c
                if used - freed + cost <= budget:
                    break
            kept = [it for k, it in enumerate(kept) if k not in drop]
            used = counter(f"Question: {question}\n") + sum(
                counter(it.render() + "\n\n") for it in kept)
            kept.append(item)
            used += cost
            continue
        pack.dropped += 1
    # Preserve reading order inside the pack.
    kept.sort(key=lambda it: (it.block.document_id, it.block.page_index))
    pack.items = kept
    return pack


# ----------------------------------------------------------------------- audit
@dataclass
class Claim:
    """A numeric fact pinned to a table cell or a prose sentence."""
    value: str
    key: tuple[str, ...]
    block_id: str
    page: int
    row: str
    # Caption + column headers, used to decide whether this cell can answer
    # the question at all (a DanceTrack ablation cannot answer an MOT20 ask).
    scope: str = ""


def _norm_num(raw: str) -> str:
    return raw.replace(",", "").replace(" ", "").strip()


def _split_chunks(text: str):
    """Yield (cite, section, body) chunks from a rendered docpack."""
    head_re = re.compile(r"^\[([^\]]+)\] \(([^)]+)\)\n", re.M)
    parts = head_re.split(text)
    # parts = [pre, cite, section, body, cite, section, body, ...]
    for i in range(1, len(parts) - 2, 3):
        yield parts[i], parts[i + 1], parts[i + 2]


def _table_facts(caption: str, header: list[str], body: list[list[str]],
                 doc_id: str = "") -> list[Claim]:
    label = ""
    m = re.match(r"(Table\s*\d+)", caption, re.I)
    if m:
        label = m.group(1).lower().replace(" ", "")
    # Second header row sometimes holds the metric names; table_to_rows merges it,
    # but guard for leftovers where header cells are empty.
    dataset = ""
    # Prefer the "<something>-test/-val" token that names the benchmark split.
    split = re.search(r"\b([A-Za-z][\w]*(?:-[\w]+)*-(?:test|val))\b", caption, re.I)
    plain = re.search(r"(?:on|of|in)\s+([A-Za-z][\w\-]+)", caption)
    if split:
        dataset = split.group(1)
    elif plain and plain.group(1).lower() not in ("the", "our", "a", "an"):
        dataset = plain.group(1)
    if not dataset or dataset.lower() in ("on", "of", "in"):
        # Column headers often carry the split, e.g. "MOT17-val | DanceTrack-val".
        cols = " ".join(c for c in header if c)
        split = re.search(r"\b([A-Za-z][\w]*(?:-[\w]+)*-(?:test|val))\b", cols, re.I)
        dataset = split.group(1) if split else dataset
    facts: list[Claim] = []
    context = " ".join([caption, " ".join(c for c in header if c)])
    for r, row in enumerate(body):
        row_label = row[0].strip() if row else ""
        if not row_label:
            continue
        for j, cell in enumerate(row[1:], start=1):
            col = header[j].strip() if j < len(header) else f"col{j}"
            if col and header[:j].count(col):
                # Table 4 prints "HOTA | MOTA | ..." twice (pedestrian block,
                # then car block). Without an ordinal both facts share a key and
                # the second silently overwrites the first.
                col = f"{col}#{header[:j].count(col) + 1}"
            # A wider table row can hold several numbers in one cell and the
            # header may be blank or repeated; the ordinal keeps them distinct
            # instead of letting setdefault() silently drop all but the first.
            # Flattened colspans leave several columns with an empty header, so
            # the column ordinal is part of the identity as well.
            shown = col if col else f"col{j}"
            for k, value in enumerate(numeric_cells(cell)):
                suffix = f"[{k}]" if k else ""
                facts.append(
                    Claim(
                        value=_norm_num(value),
                        key=("table", doc_id, label, dataset.lower(), row_label.lower(),
                             r, j, k),
                        block_id="",
                        page=0,
                        row=f"{label or 'table'} | {dataset} | {row_label} | {shown}{suffix}",
                        scope=context,
                    )
                )
    return facts


def extract_claims(text: str, question: str = "") -> list[Claim]:
    """Pull numeric facts from rendered evidence, keyed by table cell or sentence."""
    out: list[Claim] = []
    for cite, section, body in _split_chunks(text):
        try:
            doc_id, block_id, pg = cite.rsplit(":", 2)
            page = int(pg.lstrip("p"))
        except ValueError:
            doc_id, block_id, page = "", cite, 0
        lines = body.splitlines()
        caption = ""
        table_rows: list[list[str]] = []
        prose: list[str] = []
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("|"):
                cells = [c.strip() for c in stripped.strip("|").split("|")]
                if all(re.fullmatch(r"-{2,}", c or "-") for c in cells):
                    continue
                table_rows.append(cells)
            elif stripped.lower().startswith("table") and not table_rows:
                caption = stripped
            else:
                prose.append(stripped)
        if len(table_rows) >= 2:
            header, body = table_rows[0], table_rows[1:]
            facts = _table_facts(caption, header, body, doc_id)
            for fact in facts:
                fact.block_id, fact.page = block_id, page
            out.extend(facts)
        for paragraph in prose:
            if not paragraph or re.match(r"^Table\s*\d+\.", paragraph):
                continue
            # Citation markers ("[43]", "[3, 12-17]") are not measurements; leaving
            # them in makes every reference number look like a dropped fact.
            paragraph = CITATION_RE.sub(" ", paragraph)
            for sentence in SENT_SPLIT.split(paragraph):
                # Bare numbers in "5.1." or "Table 6" are references, not evidence.
                if not METRIC_WORD.search(sentence):
                    continue
                for k, value in enumerate(numeric_cells(sentence)):
                    out.append(
                        Claim(
                            value=_norm_num(value),
                            key=("prose", doc_id, sentence.strip().lower(), k),
                            block_id=block_id,
                            page=page,
                            row=sentence.strip(),
                        )
                    )
    return out


def claim_index(text: str) -> dict[tuple, Claim]:
    idx: dict[tuple, Claim] = {}
    for claim in extract_claims(text):
        idx.setdefault(claim.key, claim)
    return idx


def diff_claims(full: str, packed: str, question: str = "") -> dict:
    """Compare numeric facts that survive compaction, keyed by table/row/column."""
    a, b = claim_index(full), claim_index(packed)
    missing = [a[k] for k in a.keys() - b.keys()]
    changed = [
        (a[k], b[k])
        for k in a.keys() & b.keys()
        if a[k].value != b[k].value
    ]
    missing_tables = [c for c in missing if c.key[0] == "table"]
    # A dropped prose sentence only counts as a regression when it answers the
    # question; off-topic sentences are exactly what compaction is meant to drop.
    relevant = _relevance_terms(question) or {"__none__"}

    def on_topic(claim: Claim) -> bool:
        if claim.key[0] != "table":
            return any(term in claim.row.lower() for term in relevant)
        # Tables are relevant when the question's terms show up in the caption,
        # the column headers or the row label -- not merely because the table
        # happens to live in the same paper.
        low = f"{claim.row} {claim.scope}".lower()
        return any(term in low for term in relevant)

    missing_relevant = [c for c in missing if on_topic(c)]
    missing_tables_relevant = [c for c in missing_tables if on_topic(c)]
    return {
        "full_facts": len(a),
        "packed_facts": len(b),
        "table_facts": {"full": sum(1 for c in a.values() if c.key[0] == "table"),
                        "packed": sum(1 for c in b.values() if c.key[0] == "table")},
        "table_missing_count": len(missing_tables),
        "missing_count": len(missing),
        "missing_relevant_count": len(missing_relevant),
        "table_missing_relevant_count": len(missing_tables_relevant),
        "relevant_tables_consistent": not missing_tables_relevant,
        "missing": [
            {"row": c.row, "value": c.value, "cite": f"{c.block_id}:p{c.page}"}
            for c in missing[:15]
        ],
        "changed_relevant_count": len([1 for o, n in changed if o.key[0] == "table" or on_topic(o)]),
        "changed_count": len(changed),
        "changed": [
            {"row": old.row, "full": old.value, "packed": new.value}
            for old, new in changed[:15]
        ],
        "consistent": not missing_relevant and not [1 for o, n in changed if on_topic(o)],
        "tables_consistent": not missing_tables and not [1 for o, n in changed if o.key[0] == "table"],
    }


def table_coverage(blocks: Sequence[Block], pack: Pack) -> dict:
    """Which in-scope tables never entered the pack, and why the pack is partial."""
    in_scope = [b for b in blocks if b.type == "table" and numeric_cells(b.text)]
    kept_ids = {item.block.block_id for item in pack.items}
    included = [b for b in in_scope if b.block_id in kept_ids]
    omitted = [b for b in in_scope if b.block_id not in kept_ids]
    return {
        "tables_in_scope": len(in_scope),
        "tables_in_pack": len(included),
        "tables_omitted": len(omitted),
        "coverage": round(len(included) / len(in_scope), 4) if in_scope else 1.0,
        "omitted_tables": [
            {"cite": b.cite, "caption": table_caption(b.text)[:90], "numbers": len(numeric_cells(b.text))}
            for b in omitted[:20]
        ],
        "complete": not omitted,
    }


def table_fidelity(pack: Pack) -> dict:
    """Every table that did enter the pack must keep all of its numeric cells.

    Compares the facts parsed straight from the source block with the facts
    parsed from the exact text placed in the pack, so colspan flattening or a
    truncated row is caught rather than masked by an aggregate count.
    """
    broken: list[dict] = []
    checked = 0
    for item in pack.items:
        block = item.block
        if block.type != "table":
            continue
        caption = table_caption(block.text)
        header, body = table_to_rows(block.text)
        src = _table_facts(caption, header, body, block.document_id)
        dst = [c for c in extract_claims(item.render()) if c.key[0] == "table"]
        checked += 1
        src_multiset = sorted(c.value for c in src)
        dst_multiset = sorted(c.value for c in dst)
        if src_multiset != dst_multiset:
            missing = list(src_multiset)
            for v in dst_multiset:
                if v in missing:
                    missing.remove(v)
            broken.append({
                "cite": block.cite,
                "caption": caption[:90],
                "source_numbers": len(src_multiset),
                "packed_numbers": len(dst_multiset),
                "lost": missing[:8],
            })
    return {
        "tables_checked": checked,
        "tables_broken": len(broken),
        "intact": not broken,
        "broken": broken,
    }


def find_reversals(full: str, packed: str) -> list[str]:
    """Flag a-vs-b table comparisons whose sign flips between contexts."""
    def pairs(text: str) -> dict[tuple[str, str], float]:
        out: dict[tuple[str, str], float] = {}
        for cite, section, body in _split_chunks(text):
            for line in body.splitlines():
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                nums: list[tuple[str, float]] = []
                for cell in cells:
                    m = re.fullmatch(r"[-+]?\d+(?:\.\d+)?", cell.replace(",", ""))
                    if m:
                        nums.append(("", float(cell.replace(",", ""))))
                for i in range(len(nums) - 1):
                    out.setdefault((cells[0].lower(), f"col{i}"), nums[i][1] - nums[i + 1][1])
        return out

    left, right = pairs(full), pairs(packed)
    issues: list[str] = []
    for key in left.keys() & right.keys():
        if left[key] * right[key] < 0:
            issues.append(f"{key[0]}/{key[1]}: {left[key]:+.3f} -> {right[key]:+.3f}")
    return issues


# ------------------------------------------------------------------------ main
def cmd_pack(args: argparse.Namespace) -> None:
    counter = Counter(args.tokenizer)
    pack = build_pack(Path(args.corpus), args.question, args.budget, counter,
                      docs=args.docs, retrieval=args.retrieval)
    text = pack.text
    tokens = counter(text)
    out = Path(args.out) if args.out else None
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    meta = {
        "question": pack.question,
        "budget_tokens": pack.budget,
        "pack_tokens": tokens,
        "counter": pack.counter_name,
        "blocks_kept": len(pack.items),
        "blocks_dropped": pack.dropped,
        "citations": [item.block.cite for item in pack.items],
        "reasons": {r: sum(1 for i in pack.items if i.reason == r) for r in
                    ("retrieved", "table-anchor", "table-catalog", "figure-anchor",
                     "page-context", "section-context")},
    }
    print(json.dumps(meta, indent=2, ensure_ascii=False))
    if out:
        print(f"wrote {out} ({tokens} tokens)", file=sys.stderr)


def cmd_audit(args: argparse.Namespace) -> None:
    counter = Counter(args.tokenizer)
    corpus = Path(args.corpus)
    blocks = load_corpus(corpus)
    if args.docs:
        wanted = set(args.docs)
        blocks = [b for b in blocks if b.document_id in wanted]
        unknown = wanted - {b.document_id for b in blocks}
        if unknown:
            raise SystemExit(f"no such document(s): {', '.join(sorted(unknown))}")
    # Render the "full" context through the same table normaliser so the only
    # difference being audited is which blocks survive, not their formatting.
    full = "\n\n".join(
        f"[{b.cite}] ({b.section})\n"
        + (render_table(b) if b.type == "table" else b.text.strip())
        for b in blocks
        if b.text.strip()
    )
    full_tokens = counter(full)
    pack = build_pack(corpus, args.question, args.budget, counter, docs=args.docs,
                      retrieval=args.retrieval)
    # Budgeted = pack; compacted = pack at 2x budget (the "compress only when needed" step).
    wide = build_pack(corpus, args.question, args.budget * args.wide_factor, counter,
                      docs=args.docs, retrieval=args.retrieval)
    pack_blocks = [i.block for i in pack.items]
    report = {
        "question": args.question,
        "counter": counter.mode,
        "full": {"tokens": full_tokens, "blocks": sum(1 for b in blocks if b.text.strip())},
        "compact": {"tokens": counter(wide.text), "blocks": len(wide.items)},
        "pack": {"tokens": counter(pack.text), "blocks": len(pack.items), "budget": pack.budget},
        "fits_full_in_budget": full_tokens <= args.budget,
        "compression_ratio": round(counter(pack.text) / full_tokens, 4),
        "pack_vs_full": diff_claims(full, pack.text, args.question),
        "pack_vs_compact": diff_claims(wide.text, pack.text, args.question),
        "fidelity": table_fidelity(pack),
        "coverage": table_coverage(blocks, pack),
        "documents": sorted({b.document_id for b in blocks}),
        "citations": [i.block.cite for i in pack.items],
    }
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


def cmd_plan(args: argparse.Namespace) -> None:
    """Split a long document into reading batches that together cover it exactly.

    Coverage is reported, not assumed: every block with text must land in one
    and only one batch, and the batches' union must equal the full document.
    """
    counter = Counter(args.tokenizer)
    blocks = [b for b in load_corpus(Path(args.corpus))
              if b.document_id == args.doc and b.text.strip()]
    if not blocks:
        raise SystemExit(f"no blocks for document {args.doc}")
    batches: list[dict] = []
    cur: list[Block] = []
    used = 0
    for b in blocks:
        cost = counter(f"[{b.cite}] ({b.section})\n" + b.text.strip() + "\n\n")
        if cur and used + cost > args.batch_tokens:
            batches.append({"blocks": cur, "tokens": used})
            cur, used = [], 0
        cur.append(b)
        used += cost
    if cur:
        batches.append({"blocks": cur, "tokens": used})

    planned = [b for batch in batches for b in batch["blocks"]]
    readable = {b.block_id for b in planned}
    expected = {b.block_id for b in blocks}
    pages = sorted({(b.page_index + 1) for b in blocks})
    report = {
        "document": args.doc,
        "full": {"blocks": len(blocks), "tokens": counter(
            "\n\n".join(f"[{b.cite}] ({b.section})\n" + b.text.strip() for b in blocks))},
        "batch_tokens": args.batch_tokens,
        "batches": [
            {
                "index": i,
                "tokens": batch["tokens"],
                "blocks": len(batch["blocks"]),
                "pages": [batch["blocks"][0].page_index + 1, batch["blocks"][-1].page_index + 1],
                "cites": [b.cite for b in batch["blocks"]],
            }
            for i, batch in enumerate(batches, start=1)
        ],
        "coverage": {
            "blocks_expected": len(expected),
            "blocks_planned": len(planned),
            "blocks_unique": len(readable),
            "pages": pages,
            "duplicated_blocks": len(planned) - len(readable),
            "missing_blocks": sorted(expected - readable),
            "complete": readable == expected,
        },
    }
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


def cmd_fetch(args: argparse.Namespace) -> None:
    """Resolve citations back to exact source text, e.g. after compaction."""
    blocks = load_corpus(Path(args.corpus))
    by_cite = {b.cite: b for b in blocks}
    by_id = {b.block_id: b for b in blocks}
    found, missing = [], []
    for ref in args.cites:
        if ref.count(":") >= 2:
            block = by_cite.get(ref)
        else:
            block = by_id.get(ref)
        if block is None:
            missing.append(ref)
            continue
        found.append({
            "cite": block.cite,
            "section": block.section,
            "page": block.page,
            "type": block.type,
            "text": render_table(block) if block.type == "table" else block.text.strip(),
        })
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps({"blocks": found, "missing": missing},
                                             indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"found": len(found), "missing": missing,
                      "blocks": found if args.show else []}, indent=2, ensure_ascii=False))
    if missing:
        raise SystemExit(2)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", default=str(DEFAULT_CORPUS))
    ap.add_argument("--tokenizer", default=DEFAULT_TOKENIZER, help="HF tokenizer dir; '' to use chars/3")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("pack", help="build a budgeted evidence pack")
    p.add_argument("question")
    p.add_argument("--budget", type=int, default=8000)
    p.add_argument("--docs", nargs="+", help="limit the pack to these document ids")
    p.add_argument("--retrieval", choices=("hybrid", "bm25", "dense"), default="hybrid",
                   help="hybrid (default): BM25 + multilingual dense; bm25: lexical only")
    p.add_argument("--out")
    p.set_defaults(func=cmd_pack)

    a = sub.add_parser("audit", help="compare full/compact/budgeted contexts")
    a.add_argument("question")
    a.add_argument("--budget", type=int, default=8000)
    a.add_argument("--wide-factor", type=int, default=3)
    a.add_argument("--docs", nargs="+", help="limit the baseline to these document ids")
    a.add_argument("--retrieval", choices=("hybrid", "bm25", "dense"), default="hybrid")
    a.add_argument("--out")
    a.set_defaults(func=cmd_audit)

    pl = sub.add_parser("plan", help="split one document into complete reading batches")
    pl.add_argument("doc")
    pl.add_argument("--batch-tokens", type=int, default=8000)
    pl.add_argument("--out")
    pl.set_defaults(func=cmd_plan)

    f = sub.add_parser("fetch", help="resolve citations back to source text")
    f.add_argument("cites", nargs="+")
    f.add_argument("--show", action="store_true")
    f.add_argument("--out")
    f.set_defaults(func=cmd_fetch)

    args = ap.parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
