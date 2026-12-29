#!/usr/bin/env python3
"""Does the document router pick the right papers as the corpus grows?

Why a benchmark and not an assertion: routing is the only component whose job
gets *harder* with corpus size, and its failure is silent - the pack is built,
the model answers, and the missing paper is never mentioned. On three papers a
router is unnecessary (every paper fits), so the property could not be measured
before the corpus had six.

Two kinds of question, because they exercise different signals:
  numeric    the question names a value that appears in one paper's tables.
             Unanswerable lexically (a number is not a word) and answered
             exactly by the number index.
  topical    the question asks which paper is about X. No number to match, so
             the card's title/abstract/dataset vocabulary has to carry it.

Each case records the expected document, what the router kept, the token cost of
routing, and the token cost of the pack. A router that keeps everything reports
100% recall and zero value; the "kept" column is what makes that visible.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import docindex  # noqa: E402
import docpack  # noqa: E402
import hybrid  # noqa: E402
import subagents  # noqa: E402

DEFAULT_CORPUS = Path("/home/user/agent/DSH/workspace/corpus-wide")
MARGIN = 0.6
FLOOR = 2.0

CASES = [
    # numeric: the value occurs in exactly one paper's table
    # 88.83 is the KITTI Car MOTA in StrongSORT Table VII, not a HOTA value;
    # the question states only the number, which is what the number index can
    # actually answer. (An earlier gold called it HOTA and the value was
    # nevertheless retrieved - a reminder that a wrong gold can still "pass".)
    {"q": "哪篇论文的表格里出现 88.83 这个值？", "doc": "doc_70de892392301f90", "kind": "numeric"},
    {"q": "哪篇论文的表格里出现 63.3 这个 HOTA 值？", "doc": "doc_4d6c8cdf0ee444dc", "kind": "numeric"},
    {"q": "哪篇论文报告了 118.7 这个数？", "doc": "doc_772e647095359c8f", "kind": "numeric"},
    {"q": "哪篇论文的多样性 333.6 出现在哪个表？", "doc": "doc_786143cc2e338839", "kind": "numeric"},
    {"q": "哪篇论文报告了 89.44 的 MOTA？", "doc": "doc_473c0ea8c7f5ce95", "kind": "numeric"},
    # topical: no number; the card vocabulary has to do the work
    {"q": "哪篇论文用的是 GRB 伽马射线暴数据？", "doc": "doc_786143cc2e338839", "kind": "topical"},
    {"q": "哪篇论文提出了 ByteTrack？", "doc": "doc_772e647095359c8f", "kind": "topical"},
    {"q": "哪篇论文研究锚点无关（anchor-free）的单阶段多目标跟踪？", "doc": "doc_bd4a607d5e4edbf2", "kind": "topical"},
    {"q": "哪篇论文强调中心点（center point）表示并用于 KITTI 3D 跟踪？", "doc": "doc_473c0ea8c7f5ce95", "kind": "topical"},
    {"q": "哪篇论文复现并改进了 DeepSORT 的匹配级联？", "doc": "doc_70de892392301f90", "kind": "topical"},
]


def route(corpus: Path, question: str) -> dict:
    """Same decision build_pack makes, reported instead of applied."""
    cards = docindex.load_cards(corpus)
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
        scored.append((doc_id, score, matched))
    scored.sort(key=lambda row: -row[1])
    best = scored[0][1] if scored else 0.0
    keep = [d for d, sc, _ in scored if sc > 0 and sc >= MARGIN * best]
    abstained = best < FLOOR
    return {"ranking": [(d, round(sc, 2)) for d, sc, _ in scored],
            "kept": keep if not abstained else [],
            "abstained": abstained, "best": round(best, 2),
            "number_hits": [(h["value"], h["document_id"]) for h in hits]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ap.add_argument("--out", type=Path, default=Path("out/route_bench.json"))
    args = ap.parse_args(argv)
    counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)
    cards = docindex.load_cards(args.corpus)
    route_tokens = counter("\n".join(docindex.render_route(cards[d]) for d in cards))
    rows = []
    for case in CASES:
        result = route(args.corpus, case["q"])
        expected = case["doc"]
        # Abstaining is not a wrong route: it means "let block retrieval decide".
        # Recall is counted as "the right document is still in scope", which
        # abstention satisfies by construction.
        in_scope = result["abstained"] or expected in result["kept"]
        rows.append({
            "question": case["q"], "kind": case["kind"],
            "expected": expected,
            "kept": [d for d in result["kept"]],
            "abstained": result["abstained"],
            "best": result["best"],
            "correct": in_scope,
            "kept_count": len(result["kept"]) if not result["abstained"] else len(cards),
            "ranking": result["ranking"],
            "number_hits": result["number_hits"],
        })
    summary = {
        "cases": len(rows),
        "correct": sum(1 for r in rows if r["correct"]),
        "numeric_correct": sum(1 for r in rows if r["kind"] == "numeric" and r["correct"]),
        "numeric_total": sum(1 for r in rows if r["kind"] == "numeric"),
        "topical_correct": sum(1 for r in rows if r["kind"] == "topical" and r["correct"]),
        "topical_total": sum(1 for r in rows if r["kind"] == "topical"),
        "abstained": sum(1 for r in rows if r["abstained"]),
        "avg_kept": round(sum(r["kept_count"] for r in rows) / max(len(rows), 1), 2),
        "corpus_documents": len(cards),
        "route_tokens_all": route_tokens,
    }
    payload = {"summary": summary, "cases": rows}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for r in rows:
        mark = "OK " if r["correct"] else "MISS"
        print(f"{mark} [{r['kind']:7s}] kept={r['kept_count']:1d} abstain={r['abstained']} "
              f"best={r['best']:5.1f}  {r['question'][:46]}")
        if not r["correct"]:
            print(f"      expected {r['expected'][-6:]}, kept {[d[-6:] for d in r['kept']]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
