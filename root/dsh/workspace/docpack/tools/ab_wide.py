#!/usr/bin/env python3
"""Six papers, three ways to answer: whole corpus, budgeted pack, fan-out.

The question this benchmark answers is not "is packing accurate" (on one paper
it is 11/11 and indistinguishable from raw text) but "what do you do when the
corpus does not fit". Six MOT papers are 128K tokens of text - 16x a 8K pack,
and above what any deployment will spend per question. Three paths:

  all_text   every paper's text in one prompt (~128K). The ceiling on accuracy,
             and the baseline the pack has to approach.
  pack       one 8K budgeted pack, routed to the documents the router picks.
             Retrieval can only see text it selected.
  fanout     one subagent per routed document, then a judge that sees only the
             sub-answers. Peak context = one paper's pack, not the corpus.

Gold values are read from the parsed tables and cross-checked against the PDF
(see out/table_repair_wide.json); each case names where its number lives so a
failure can be attributed to routing, retrieval, or the model.
"""
from __future__ import annotations
import argparse, json, re, sys, time, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import docpack  # noqa: E402
import subagents  # noqa: E402

CORPUS = Path("/home/user/agent/DSH/workspace/corpus-wide")
URL = "http://127.0.0.1:8006/v1/chat/completions"
KEY = "REPLACE_MODEL_KEY"
MODEL = "Qwen3.5-35B-A3B-INT8"

CASES = [
    {"q": "六篇论文里，MOT20 测试集上报告的最高 HOTA 是多少？出自哪篇论文、哪个 tracker？",
     "values": ["63.3", "BoT-SORT"], "doc": "doc_4d6c8cdf0ee444dc",
     "where": "BoT-SORT Table 4 p10, BoT-SORT-ReID row (verified against PDF)"},
    {"q": "ByteTrack 在 MOT20 测试集上的 HOTA、MOTA、IDF1 分别是多少？",
     "values": ["61.3", "77.8", "75.2"], "doc": "doc_772e647095359c8f",
     "where": "ByteTrack Table 5 p8, ByteTrack (ours) row (verified)"},
    {"q": "StrongSORT++ 在 MOT17 测试集上的 HOTA 和 IDF1 是多少？",
     "values": ["64.4", "79.5"], "doc": "doc_70de892392301f90",
     "where": "StrongSORT TABLE IV p9, StrongSORT++ row (verified). The old "
              "gold was 62.6/77.0, which is this paper's MOT20 row - the "
              "benchmark, not the system, was wrong."},
    {"q": "哪篇论文的表格里出现 88.83 这个值？它在哪个数据集、哪一列？",
     "values": ["88.83", "KITTI"], "doc": "doc_70de892392301f90",
     "where": "StrongSORT TABLE VII p10, CenterTrack row, KITTI Car MOTA "
              "(verified: the number is MOTA, not HOTA)"},
    {"q": "BoT-SORT-ReID 和 ByteTrack 在 MOT20 测试集上的 HOTA 相差多少？",
     "values": ["63.3", "61.3", "2.0"], "doc": "doc_4d6c8cdf0ee444dc",
     "where": "two papers' MOT20 tables; 63.3 - 61.3 = 2.0 (verified). "
              "Plain BoT-SORT is 62.6, so the question names BoT-SORT-ReID."},
    {"q": "六篇论文里，哪几篇报告了 DanceTrack 上的结果？各自的最高 HOTA 是多少？",
     "values": ["55.6"], "doc": "doc_70de892392301f90",
     "where": "only StrongSORT reports DanceTrack (TABLE VI p10); its own best "
              "row is StrongSORT++ 55.6 (verified). The old gold 63.68 came from "
              "a different corpus's survey and does not exist in these 6 papers."},
    {"q": "哪篇论文用的是 GRB 伽马射线暴数据，而不是行人跟踪数据？",
     "values": ["GRB"], "doc": "doc_786143cc2e338839",
     "where": "the astro-ph paper - the distractor in the corpus"},
    {"q": "CrowdTrack 在 StrongSORT 论文 MOT17 测试集表里的 HOTA 是多少？",
     "values": ["60.3"], "doc": "doc_70de892392301f90",
     "where": "StrongSORT TABLE IV p9, CrowdTrack row, MOT17 (verified). The "
              "MOT20 table has CrowdTrack at 55.0, so the dataset must be named."},
]


def ask(content: str, max_tokens: int = 700) -> tuple[str, dict, float]:
    body = {"model": MODEL, "messages": [{"role": "user", "content": content}],
            "max_tokens": max_tokens, "temperature": 0.0,
            "chat_template_kwargs": {"enable_thinking": False}}
    started = time.time()
    request = urllib.request.Request(
        URL, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {KEY}"})
    with urllib.request.urlopen(request, timeout=1800) as response:
        payload = json.load(response)
    message = payload["choices"][0]["message"]
    return (message.get("content") or message.get("reasoning") or "",
            payload.get("usage") or {}, time.time() - started)


def hits(answer: str, values: list[str]) -> list[str]:
    flat = re.sub(r"(?<=\d),(?=\d{3})", "", answer)
    return [v for v in values
            if re.search(r"(?<![\d.])" + re.escape(v) + r"(?![\d.])", flat)]


def whole_corpus_text(corpus: Path, counter: docpack.Counter) -> str:
    blocks = [b for b in docpack.load_corpus(corpus) if b.text.strip()]
    parts = []
    for block in blocks:
        body = (docpack.render_table(block) if block.type == "table"
                else block.text.strip())
        parts.append(f"[{block.cite}] ({block.section})\n{body}")
    return "\n\n".join(parts)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", type=Path, default=CORPUS)
    ap.add_argument("--budget", type=int, default=8000)
    ap.add_argument("--out", type=Path, default=Path("out/ab_wide.json"))
    ap.add_argument("--only", nargs="+", help="case indexes (1-based)")
    ap.add_argument("--skip-all-text", action="store_true")
    args = ap.parse_args(argv)

    counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)
    corpus_text = whole_corpus_text(args.corpus, counter)
    corpus_tokens = counter(corpus_text)
    print(f"corpus {corpus_tokens} tokens", flush=True)

    rows = []
    for index, case in enumerate(CASES, start=1):
        if args.only and index not in {int(x) for x in args.only}:
            continue
        row = {"index": index, "question": case["q"], "doc": case["doc"],
               "where": case["where"]}
        prompt = f"以下是六篇论文的全文。\n\n{corpus_text}\n\n问题：{case['q']}"
        if not args.skip_all_text:
            answer, usage, seconds = ask(prompt)
            row["all_text"] = {
                "hits": hits(answer, case["values"]),
                "tokens": usage.get("prompt_tokens", 0),
                "seconds": round(seconds, 1),
                "answer": answer[:400]}
            print(f"[{index}] all_text hits={row['all_text']['hits']} "
                  f"({usage.get('prompt_tokens', 0)} tok, {seconds:.1f}s)", flush=True)

        pack = docpack.build_pack(args.corpus, case["q"], args.budget, counter)
        pack_answer, usage, seconds = ask(
            f"以下是相关论文的证据片段。\n\n{pack.text}\n\n问题：{case['q']}")
        row["pack"] = {
            "hits": hits(pack_answer, case["values"]),
            "tokens": counter(pack.text),
            "docs": sorted({i.block.document_id[-6:] for i in pack.items}),
            "seconds": round(seconds, 1), "answer": pack_answer[:400]}
        print(f"[{index}] pack hits={row['pack']['hits']} docs={row['pack']['docs']} "
              f"({row['pack']['tokens']} tok)", flush=True)

        result = subagents.run(args.corpus, case["q"], 5000, counter,
                              workers=3, limit=6)
        row["fanout"] = {
            "hits": hits(result.final, case["values"]),
            "peak_context": result.peak_subagent_context,
            "all_evidence": result.evidence_tokens,
            "judge_context": result.final_tokens,
            "docs": [d[-6:] for d in result.routed_docs],
            "seconds": round(sum(s.seconds for s in result.sub) + result.final_seconds, 1),
            "answer": result.final[:400],
            "sub_answers": {s.document_id[-6:]: s.answer[:200] for s in result.sub}}
        print(f"[{index}] fanout hits={row['fanout']['hits']} "
              f"peak={row['fanout']['peak_context']} judge={row['fanout']['judge_context']}",
              flush=True)
        rows.append(row)

    def rate(key):
        ok = sum(1 for r in rows if set(r[key]["hits"]) >= set(
            CASES[r["index"] - 1]["values"]))
        return f"{ok}/{len(rows)}"

    summary = {
        "cases": len(rows),
        "all_text_complete": rate("all_text") if not args.skip_all_text else "skipped",
        "pack_complete": rate("pack"),
        "fanout_complete": rate("fanout"),
        "corpus_tokens": corpus_tokens,
        "pack_tokens_median": sorted(r["pack"]["tokens"] for r in rows)[len(rows) // 2],
        "fanout_peak_max": max(r["fanout"]["peak_context"] for r in rows),
        "fanout_judge_median": sorted(r["fanout"]["judge_context"] for r in rows)[len(rows) // 2],
    }
    payload = {"summary": summary, "cases": rows}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
