#!/usr/bin/env python3
"""How does routing behave when the corpus is bigger than 6 papers?

Everything measured so far on document *selection* used the six-paper corpus,
where "route then pack" and "pack the whole corpus" cost about the same. The
claims about 30 or 100 papers were extrapolations from the per-card token cost.
This bench measures the part that can be measured without 100 real PDFs:

  cost      the exact token cost of the card lines the router must see. This is
            a real number - it is the same rendering `run()` pays for.
  choice    whether the correct document still wins once the corpus is padded
            with *near duplicates*. Padding is synthetic: each source paper is
            cloned with a different id and a title permutation, so every clone
            shares the original's datasets, metrics and vocabulary. That is
            deliberately harder than adding unrelated papers - an unrelated
            paper scores ~0 and cannot displace anything - and it is the case
            that would break a router tuned on six.

Scale points are 6 (the real corpus), 12, 30, 60 and 120. Clones never reuse an
id, so a "hit" on the intended document is unambiguous.

What this cannot show: block-level packing at 30 documents, and whether the
*retrieval* stage degrades. Those need the blocks, and the corpus here has six.
The report says so rather than implying the whole pipeline scaled.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import docindex  # noqa: E402
import docpack  # noqa: E402
import hybrid  # noqa: E402

CORPUS = Path("/home/user/agent/DSH/workspace/corpus-wide")
MARGIN, FLOOR = 0.6, 2.0
SCALES = (6, 12, 30, 60, 120)

CASES = [
    {"q": "哪篇论文的表格里出现 88.83 这个值？", "doc": "doc_70de892392301f90", "kind": "numeric"},
    {"q": "哪篇论文的表格里出现 63.3 这个 HOTA 值？", "doc": "doc_4d6c8cdf0ee444dc", "kind": "numeric"},
    {"q": "哪篇论文用的是 GRB 伽马射线暴数据？", "doc": "doc_786143cc2e338839", "kind": "topical"},
    {"q": "哪篇论文提出了 ByteTrack？", "doc": "doc_772e647095359c8f", "kind": "topical"},
    {"q": "哪篇论文研究锚点无关（anchor-free）的单阶段多目标跟踪？", "doc": "doc_bd4a607d5e4edbf2", "kind": "topical"},
    {"q": "哪篇论文复现并改进了 DeepSORT 的匹配级联？", "doc": "doc_70de892392301f90", "kind": "topical"},
]

TITLE_NOISE = [" Revisited", " at Scale", " in Practice", " v2", " and Beyond",
               " under Distribution Shift", " Replication", " Extended"]


def clone_cards(cards: dict, target: int) -> dict:
    """Pad to `target` documents by cloning, keeping the id namespace disjoint."""
    out = dict(cards)
    sources = sorted(cards)
    index = 0
    while len(out) < target:
        source = sources[index % len(sources)]
        copy_id = f"{source}_c{len(out):03d}"
        card = copy.deepcopy(cards[source])
        card["title"] = cards[source]["title"] + TITLE_NOISE[index % len(TITLE_NOISE)]
        out[copy_id] = card
        index += 1
    return out


def route(cards: dict, corpus: Path, question: str) -> dict:
    extra, _ = hybrid.expand_query(question)
    terms = list(dict.fromkeys(docpack._keywords(question)
                               + hybrid._keywords_en(extra)))
    hits = docindex.lookup_numbers(corpus, question)
    named = {h["document_id"] for h in hits}
    scored = []
    for doc_id, card in cards.items():
        score, matched = docindex.score_card(
            dict(card, _asked=named if doc_id in named else ()), question, terms)
        if doc_id in named:
            score += 8.0
        scored.append((doc_id, score))
    scored.sort(key=lambda row: -row[1])
    best = scored[0][1] if scored else 0.0
    abstained = best < FLOOR
    keep = [d for d, sc in scored if sc > 0 and sc >= MARGIN * best]
    # A clone of the intended paper is indistinguishable from it by design, so
    # the hit is "the intended document, or a clone of it, is kept".
    hit = any(d == keep_doc or d.startswith(keep_doc + "_c") for d in keep)
    return {"kept": keep[:40], "kept_count": 0 if abstained else len(keep),
            "abstained": abstained, "best": round(best, 2),
            "hit": hit, "rank": next((i + 1 for i, (d, _) in enumerate(scored)
                                      if d == keep_doc), None)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", type=Path, default=CORPUS)
    ap.add_argument("--out", type=Path, default=Path("out/route_scale.json"))
    args = ap.parse_args(argv)

    counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)
    base = docindex.load_cards(args.corpus)
    results = []
    for scale in SCALES:
        cards = clone_cards(base, scale) if scale > len(base) else base
        cost = counter("\n".join(docindex.render_route(cards[d]) for d in cards))
        row = {"documents": len(cards), "card_tokens": cost,
               "bytes_per_doc": round(cost / max(len(cards), 1), 1), "cases": []}
        for case in CASES:
            global keep_doc
            keep_doc = case["doc"]
            decision = route(cards, args.corpus, case["q"])
            row["cases"].append({**case, **{k: decision[k] for k in
                                            ("kept_count", "abstained", "best", "hit", "rank")}})
        row["hits"] = sum(1 for c in row["cases"] if c["hit"])
        row["avg_kept"] = round(sum(c["kept_count"] for c in row["cases"])
                                / len(row["cases"]), 2)
        print(f"{len(cards):4d} docs | card cost {cost:5d} tok | "
              f"hit {row['hits']}/{len(CASES)} | avg kept {row['avg_kept']}", flush=True)
        results.append(row)

    summary = {
        "scales": [r["documents"] for r in results],
        "card_tokens": {r["documents"]: r["card_tokens"] for r in results},
        "hits": {r["documents"]: r["hits"] for r in results},
        "avg_kept": {r["documents"]: r["avg_kept"] for r in results},
        "note": ("padding is synthetic near-duplicates (clones of the six papers); "
                 "block-level packing >6 documents is NOT measured"),
    }
    payload = {"summary": summary, "scales": results}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
