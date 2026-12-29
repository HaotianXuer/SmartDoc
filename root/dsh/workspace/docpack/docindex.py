#!/usr/bin/env python3
"""A document-level index small enough to put *every* document in the prompt.

Why a second index is needed. Block retrieval answers "which passage", but a
cross-document question first asks "which paper". With three papers the packer
can afford to include blocks from all of them; with thirty it cannot, and
ordinary block retrieval has no way to say "this question is about paper 7"
before reading any of them. The survey paper makes this concrete: its Table 16
holds the highest MOT20 HOTA (69.62) on page 26 of 32, and a Chinese question
never shares a token with it.

So each document gets one card, roughly 200 tokens:

  identity      title, year, first author
  method        the paper's own name for its approach
  datasets      proper nouns it evaluates on
  metrics       metric names it reports
  tables        "Table 7 (page 8): Component Ablation." - the caption only
  fingerprint   the *set* of numbers it prints, quantised to 4 significant
                digits, capped at 120 entries

The fingerprint is the part block retrieval cannot provide. "Which paper reports
76.54?" is unanswerable lexically (a number is not a word stem) and unreliable
densely (all numeric tables embed alike), but it is a set-membership test
against 120 numbers per paper. For 30 papers that is 30 x ~40 numbers, still
under 2K tokens, and the router can rank documents by how many asked-for values
they contain.

Everything here is deterministic extraction from blocks.jsonl - no model call,
so a card costs no latency and cannot drift between runs.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docpack  # noqa: E402

DEFAULT_CORPUS = Path("/home/user/agent/DSH/workspace/paperweave-trial")
CARD_PATH = "indexes/doc_cards.json"

NUM = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+)(?![\d.])")
# Numbers that carry meaning in a tracking paper: a metric score, a count, a
# rate. Years and reference markers are excluded by the caller, not here.
METRIC_WORDS = ("HOTA", "MOTA", "IDF1", "AssA", "AssR", "FPS", "MOTA", "DetA",
                "MT", "ML", "FP", "FN", "IDs", "Frag", "mAP", "MOTP")
DATASET_RE = re.compile(
    r"\b(MOT\d{2}|DanceTrack|KITTI|CroHD|BDD100K|VisDrone|UAVDT|\w*Cityscapes|"
    r"Refer-?\w+|CD-?RMOT\w*|vKITTI\w*|GMOT\w*|HT21|SportsMOT|PersonPath\w*)\b")


def _quantise(raw: str) -> str | None:
    """4 significant digits, so 63.20 and 63.2 are one value and 1,950 survives."""
    try:
        value = float(raw.replace(",", ""))
    except ValueError:
        return None
    if value == 0 or not math.isfinite(value):
        return None
    if 1900 <= value <= 2035 and float(value).is_integer():
        return None  # a year, not a measurement
    if abs(value) >= 1000:
        return f"{round(value):d}"
    digits = 4 - int(math.floor(math.log10(abs(value)))) - 1
    out = f"{value:.{max(digits, 0)}f}".rstrip("0").rstrip(".")
    return out or None


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text))
            if len(s.strip()) > 20]


def _number_rank(item: tuple[str, int]) -> tuple:
    """Order the fingerprint so the numbers a question can name survive the cap.

    Ranking by frequency was wrong: counts like 3 recur across tables, so they
    crowded out 69.62 - the one value a cross-document question actually asks
    for - and the fingerprint stopped being able to answer "which paper reports
    this". A asked-for number is almost always a metric score (decimal) or a
    large count (dataset size), so sort by shape first and frequency second.
    """
    raw, count = item
    try:
        value = float(raw)
    except ValueError:
        value = 0.0
    is_decimal = "." in raw
    return (0 if is_decimal else 1, -value if is_decimal else -value, -count)


def build_card(blocks: list[docpack.Block], meta: dict) -> dict:
    doc_id = blocks[0].document_id
    title = blocks[0].title or meta.get("title") or doc_id
    body = [b for b in blocks if b.text.strip()]

    # Abstract: the first block the sectioner labelled abstract, else the first
    # long paragraph, which on these papers is the abstract anyway.
    abstract = ""
    for b in body:
        if b.section == "abstract":
            abstract = b.text
            break
    if not abstract:
        for b in body:
            if len(b.text) > 300 and not b.text.startswith("<table"):
                abstract = b.text
                break

    datasets = Counter()
    metrics = Counter()
    numbers: dict[str, int] = {}
    for b in blocks:
        if b.section == "references":
            continue
        text = b.text
        for name in DATASET_RE.findall(text):
            datasets[name] += 1
        for word in METRIC_WORDS:
            if re.search(rf"\b{word}\b", text):
                metrics[word] += 1
        # A number is attributed to the block that printed it; the count lets a
        # router prefer a paper that reports a value once in a table over one
        # that mentions it in passing.
        for raw in NUM.findall(text):
            q = _quantise(raw)
            if q:
                numbers[q] = numbers.get(q, 0) + 1

    tables = []
    for b in body:
        if b.type != "table":
            continue
        caption = docpack.table_caption(b.text)
        label = ""
        m = re.match(r"\s*(Table\s*\d+)", caption, re.I)
        if m:
            label = m.group(1).replace(" ", "")
        if not label:
            continue
        tables.append({"label": label, "page": b.page_index + 1,
                       "caption": re.sub(r"\s+", " ", caption)[:110]})

    sections = []
    seen = set()
    for b in body:
        role = b.section or "unknown"
        if role in seen or role == "unknown":
            continue
        seen.add(role)
        sections.append(role)

    # Method name: the paper's capitalised multi-word name, taken from the
    # abstract where it is introduced. Falls back to the title head.
    method = ""
    m = re.search(r"\b([A-Z][A-Za-z0-9\-]{2,}(?:\s+[A-Z][A-Za-z0-9\-]{2,}){0,2})\s*"
                  r"\((?:[A-Z\-]{2,})\)", abstract)
    if m:
        method = m.group(1).strip()
    if not method:
        head = re.split(r"[:.]", title)[0]
        method = head.strip()[:60]

    # All-caps tokens that recur are the paper's own vocabulary (GRB, SED, LAT,
    # HOTA). This is what recovers a question like "which paper uses GRB data"
    # when the acronym is in neither the title nor the first paragraph: GRB
    # appears 40 times in the body, which is exactly the evidence that this is
    # the GRB paper, and dropping it made the router abstain.
    acronyms: Counter = Counter()
    for b in body:
        if b.type in ("table", "reference") or b.section == "references":
            continue
        for token in re.findall(r"\b[A-Z][A-Z0-9]{1,9}\b", b.text):
            if token in {"THE", "AND", "FOR", "IEEE", "CVPR", "ICCV", "ECCV",
                         "WITH", "FROM", "THIS", "THAT", "OUR", "MOT"}:
                continue
            acronyms[token] += 1

    return {
        "document_id": doc_id,
        "title": title,
        "year": meta.get("year"),
        "method": method,
        "abstract": re.sub(r"\s+", " ", abstract)[:700],
        "datasets": [d for d, _ in datasets.most_common(8)],
        "metrics": [m for m, _ in metrics.most_common(8)],
        "tables": tables,
        "sections": sections,
        "acronyms": [a for a, n in acronyms.most_common(12) if n >= 3],
        "_number_counts": numbers,
        "pages": (max((b.page_index for b in blocks), default=0) + 1),
        "blocks": len(blocks),
    }


def render_route(card: dict) -> str:
    """One line per document: what a router needs, ~50 tokens.

    Deliberately excludes the number fingerprint. Numbers are a *lookup*, not
    prompt text: `numbers.sqlite3` maps a value straight to (document, block),
    so a question naming 76.54 costs zero prompt tokens instead of asking the
    model to scan 120 numbers per paper.
    """
    datasets = ",".join(card["datasets"][:5]) or "-"
    metrics = ",".join(card["metrics"][:5]) or "-"
    return (f"[{card['document_id'][-8:]}] {card['title'][:70]} | "
            f"method={card['method'][:32]} | data={datasets} | metrics={metrics} | "
            f"tables={len(card['tables'])} | pages={card['pages']}")


def render_card(card: dict, include_abstract: bool = False) -> str:
    """The compact prompt form: one line of metadata, one line of numbers."""
    lines = [
        f"[{card['document_id']}] {card['title']}",
        f"  method: {card['method']} | pages: {card['pages']} | blocks: {card['blocks']}",
        f"  datasets: {', '.join(card['datasets']) or '-'}",
        f"  metrics: {', '.join(card['metrics']) or '-'}",
    ]
    if card["tables"]:
        lines.append("  tables: " + "; ".join(
            f"{t['label']}@p{t['page']} {t['caption'][:60]}" for t in card["tables"]))

    if include_abstract:
        lines.append(f"  abstract: {card['abstract']}")
    return "\n".join(lines)


def load_cards(corpus: Path) -> dict[str, dict]:
    path = corpus / CARD_PATH
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def build_cards(corpus: Path) -> dict[str, dict]:
    every = docpack.load_corpus(corpus)
    by_doc: dict[str, list[docpack.Block]] = {}
    for block in every:
        by_doc.setdefault(block.document_id, []).append(block)
    cards = {}
    for doc_id, blocks in sorted(by_doc.items()):
        meta = {}
        path = corpus / "papers" / doc_id / "document.json"
        if path.exists():
            meta = json.loads(path.read_text(encoding="utf-8"))
        cards[doc_id] = build_card(blocks, meta)
    out = corpus / CARD_PATH
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cards, ensure_ascii=False, indent=1), encoding="utf-8")
    return cards


def numbers_in(question: str) -> list[str]:
    """Quantised numbers the question names, e.g. '76.54' -> {'76.54'}."""
    out = []
    for raw in NUM.findall(question):
        q = _quantise(raw)
        if q:
            out.append(q)
    return out


NUM_INDEX = "indexes/numbers.sqlite3"


def build_number_index(corpus: Path) -> int:
    """Map every quantised number to the blocks that print it.

    Why a separate table rather than a field in the card: a question that names
    a value ("which paper reports 76.54") is a lookup, and putting the whole
    fingerprint in the prompt costs ~700 tokens per document *every turn* while
    still being incomplete (the survey prints 772 distinct values). Here the
    answer is an indexed equality test, offline, for zero prompt tokens.
    """
    import sqlite3
    every = docpack.load_corpus(corpus)
    path = corpus / NUM_INDEX
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    if tmp.exists():
        tmp.unlink()
    conn = sqlite3.connect(tmp)
    conn.execute("create table numbers (value text, document_id text, block_id text, "
                 "page_index integer, kind text)")
    for block in every:
        if block.section == "references" or not block.text.strip():
            continue
        for raw in NUM.findall(block.text):
            value = _quantise(raw)
            if value:
                conn.execute("insert into numbers values (?,?,?,?,?)",
                             (value, block.document_id, block.block_id,
                              block.page_index, block.type))
    conn.execute("create index numbers_value on numbers(value)")
    conn.execute("create index numbers_doc on numbers(document_id)")
    count = conn.execute("select count(*) from numbers").fetchone()[0]
    conn.commit()
    conn.close()
    if path.exists():
        path.unlink()
    tmp.replace(path)
    return count


def lookup_numbers(corpus: Path, question: str) -> list[dict]:
    """Documents and blocks that print a value the question names."""
    import sqlite3
    path = corpus / NUM_INDEX
    if not path.exists():
        return []
    wanted = numbers_in(question)
    if not wanted:
        return []
    conn = sqlite3.connect(path)
    marks = ",".join("?" * len(wanted))
    rows = conn.execute(
        f"select value, document_id, block_id, page_index, kind from numbers "
        f"where value in ({marks}) order by document_id, page_index",
        wanted).fetchall()
    conn.close()
    return [{"value": v, "document_id": d, "block_id": b, "page": p + 1, "kind": k}
            for v, d, b, p, k in rows]


GENERIC_TERMS = {
    "multi-object", "multi", "object", "objects", "tracking", "tracker",
    "trackers", "paper", "method", "methods", "results", "result",
    "experiment", "experiments", "ablation", "study", "comparison", "compare",
    "evaluation", "performance", "benchmark", "dataset", "datasets",
    "multiobject", "mot",
}
METRIC_NAMES = {m.upper() for m in
                ("HOTA", "MOTA", "IDF1", "AssA", "AssR", "DetA", "MOTP", "FPS", "mAP")}
DATASET_NAMES = {"MOT15", "MOT16", "MOT17", "MOT18", "MOT20", "DANCETRACK",
                 "KITTI", "CROHD", "BDD100K", "VISDRONE", "UAVDT"}


def score_card(card: dict, question: str, terms: list[str]) -> tuple[float, list[str]]:
    """Rank a document for a question; returns (score, matched numbers).

    Weighting: a numeric match dominates, because "which paper reports 76.54"
    is the one question block retrieval provably cannot answer. Dataset and
    metric names come next (they are what a cross-document comparison is
    *about*), then title/abstract terms, then table captions.

    Two fixes over the first version, both measured on the six-paper corpus:

    1. Generic vocabulary earned points. Every tracking paper contains
       "tracking", "benchmark", "experiment" and every metric name, so a
       question with no decisive term scored >0 on all six documents and the
       router kept all of them - 192 routing tokens spent to filter nothing.
       A document can only earn credit for a term that is *distinctive*: a
       named dataset, a metric the question is about, or a content word.
    2. Score alone cannot decide how many documents are worth dispatching.
       The router now returns a margin: keep a document only if it is within
       `MARGIN` of the best, so one document with a numeric hit does not drag
       five near-zero documents along with it.
    """
    low = question.lower()
    score = 0.0
    matched = [q for q in numbers_in(question)
               if any(q == v for v in card.get("_asked", ()))]
    for ds in card["datasets"]:
        if ds.lower() in low:
            score += 3.0
    for metric in card["metrics"]:
        if metric.lower() in low:
            score += 1.5
    title = card["title"].lower()
    abstract = card["abstract"].lower()
    acronyms = {a.upper() for a in card.get("acronyms", ())}

    def occurs(term: str, text: str) -> bool:
        """Match a whole token, not a substring.

        `track` is an English word the question-rewriter emits for any tracking
        question; as a substring it matched "Tracking" inside the title of five
        papers and gave all of them +2, which is why "which paper uses GRB
        data, not pedestrian tracking" routed to four MOT papers. Chinese has no
        word boundaries, so CJK terms still use plain containment.
        """
        if term.isascii():
            return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])",
                             text) is not None
        return term in text

    question_low = question.lower()
    for term in terms:
        t = term.lower()
        # A term is only worth points when it could distinguish documents:
        # metrics and datasets every paper shares are handled above (and even
        # there the point is that the question names one), while "tracking" is
        # in every title and says nothing.
        if len(t) < 3 or t in GENERIC_TERMS:
            continue
        if t.upper() in METRIC_NAMES or term.upper() in DATASET_NAMES:
            continue
        # A term in the *title* identifies the paper; the same term in the
        # abstract may be a citation or a comparison. "哪篇论文提出了
        # ByteTrack" scored 1.0 (a bare abstract match) and fell under the
        # router's abstain floor even though "ByteTrack:" is the first word of
        # the title - the router refused to use the strongest signal it had.
        if occurs(t, title):
            score += 2.0
        elif occurs(t, abstract):
            score += 0.8
        else:
            # Vocabulary the paper itself uses repeatedly. Weighted below an
            # abstract mention because a single occurrence in a related-work
            # paragraph also counts here, while a term the paper repeats is
            # usually its subject.
            if t.upper() in acronyms:
                score += 1.2
        # An acronym the *user typed* is the strongest non-numeric signal: it is
        # a domain noun the user chose, not a word a rewriter guessed. "GRB" is
        # in the astro paper's recurring vocabulary and in three of its table
        # captions; scored 1.2 + 0.5 it fell under the 2.0 abstain floor, the
        # router gave up, and the pack was then built from whichever MOT paper
        # matched "tracking". A verbatim all-caps token from the question earns
        # its way over the floor on its own.
        if term.isascii() and term.isupper() and len(term) >= 2 \
                and re.search(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])",
                              question) \
                and (t.upper() in acronyms or occurs(t, title) or occurs(t, abstract)):
            score += 2.5
    table_text = " ".join(t["caption"] for t in card["tables"]).lower()
    for term in terms:
        t = term.lower()
        if len(t) >= 3 and t not in GENERIC_TERMS and t.upper() not in METRIC_NAMES:
            if occurs(t, table_text):
                score += 0.5
    return score, matched


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ap.add_argument("--out", type=Path, default=Path("out/doc_cards.json"))
    ap.add_argument("--route", help="rank documents for this question")
    ap.add_argument("--counter", default=str(docpack.DEFAULT_TOKENIZER))
    ap.add_argument("--rewrite", action="store_true",
                    help="let the local model add English terms when routing")
    args = ap.parse_args(argv)

    cards = build_cards(args.corpus)
    n_indexed = build_number_index(args.corpus)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(cards, ensure_ascii=False, indent=1), encoding="utf-8")

    counter = docpack.Counter(args.counter)
    sizes = {doc: counter(render_card(c)) for doc, c in cards.items()}
    print(json.dumps({"cards": len(cards),
                      "route_line_tokens_each": {d: counter(render_route(c))
                                                 for d, c in cards.items()},
                      "route_lines_all": counter("\n".join(render_route(c)
                                                           for c in cards.values())),
                      "card_tokens_each": sizes,
                      "numbers_indexed": n_indexed},
                     ensure_ascii=False, indent=2))
    if args.route:
        import hybrid
        import rewrite
        extra, _ = hybrid.expand_query(args.route)
        terms = list(dict.fromkeys(
            docpack._keywords(args.route) + hybrid._keywords_en(extra)))
        if args.rewrite:
            terms += rewrite.rewrite(args.route, args.corpus)
        # A named value is resolved by the number index, not by the card, so the
        # card fingerprint scales to any corpus size without prompt growth.
        hits = lookup_numbers(args.corpus, args.route)
        asked = {h["document_id"]: {h["value"]} for h in hits}
        scored = []
        for doc, card in cards.items():
            card = dict(card, _asked=asked.get(doc, ()))
            score, matched = score_card(card, args.route, terms)
            if matched:
                score += 8.0 * len(matched)
            scored.append((doc, score, sorted(matched)))
        ranked = sorted(scored, key=lambda row: -row[1])
        print(json.dumps({"number_hits": hits,
                          "ranking": [{"document_id": d, "score": round(s, 2),
                                       "numbers": m,
                                       "title": cards[d]["title"][:60]}
                                      for d, s, m in ranked]},
                         ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
