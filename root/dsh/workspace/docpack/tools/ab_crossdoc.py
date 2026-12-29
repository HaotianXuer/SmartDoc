#!/usr/bin/env python3
"""The case that actually separates "feed the whole PDF" from retrieval.

A single 11-page paper fits in 17.5K tokens, and on it plain text did as well
as the pack (11/11) - so the pack cannot be sold on single-paper accuracy. The
gap appears when the question needs evidence from several documents: three
papers are 64.5K tokens of raw text, above what a deployment will pay per
question, and the model must also reconcile tables that share names (all three
have a "Table 1", two have "Table 5").

Four paths per question:
  all_text   all three papers as raw text, 64.5K prompt tokens
  docpack    the 8K budgeted pack, cross-document, no doc filter
  pack_16k   the pack with twice the budget, to separate "retrieval missed it"
             from "the budget was too small"
  doc_images  all 64 pages as images (~115K prompt tokens)
"""
from __future__ import annotations
import argparse, base64, json, sys, time, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import docpack  # noqa: E402
import pymupdf  # noqa: E402

CORPUS = Path("/home/user/agent/DSH/workspace/paperweave-trial")
LABELS = {
    "Observation-Centric_SORT_Rethinking_SORT_for_Robust_Multi-Object_Tracking.pdf": "P1_OCSORT",
    "CD-RMOT-Bench_Benchmarking_the_Cross-Domain_Referring_Multi-Object_Tracking.pdf": "P2_CDRMOT",
    "Tracking-by-detection_in_Multi-object_Tracking_Survey_and_Experiments.pdf": "P3_SURVEY",
}
DOCS = {"P1_OCSORT": "doc_2b5453384ed60b6e",
        "P2_CDRMOT": "doc_3c9458961a9960ef",
        "P3_SURVEY": "doc_fc01521f4d4724ba"}
URL = "http://127.0.0.1:8006/v1/chat/completions"
KEY = "REPLACE_MODEL_KEY"
MODEL = "Qwen3.5-35B-A3B-INT8"

CASES = [
    # Gold verified against the source tables: Survey Table 16 p26 prints
    # MOT20 HOTA 69.62 for "Ours w/ post-processing"; its *DanceTrack* HOTA is
    # 63.27, and the highest DanceTrack HOTA in that survey is 63.68 (Table 15,
    # p25). An earlier version of this benchmark asked for the DanceTrack max
    # but expected 69.62, which is a different column - unwinnable by design.
    {"q": "三篇论文里，在 MOT20 上报告的最高 HOTA 是多少？出自哪篇论文？",
     "values": ["69.62"], "needs": "P3 only, but the value is in Table 16 of a 32-page survey"},
    {"q": "OC-SORT 论文和 Survey 论文里，Table 5 分别是哪方面的实验？",
     "values": ["Ablation", "Kalman"], "needs": "same table number, two documents"},
    {"q": "CD-RMOT 基准总共多少视频、多少帧、多少条指代表达式？",
     "values": ["121", "38,573", "42,118"], "needs": "P2 Table 1"},
    {"q": "OC-SORT 在 DanceTrack 上的 HOTA，和 Survey 里 DanceTrack 的最高 HOTA 相比如何？",
     "values": ["54.6", "63.68"], "needs": "P1 Table 3 + P3 Table 15"},
    {"q": "三篇论文里，哪篇报告了 KITTI car 类上 OC-SORT + HP 的 HOTA？数值是多少？",
     "values": ["76.54"], "needs": "P1 Table 4, car column"},
    {"q": "OC-SORT 论文 Table 4 里，KITTI 行人上的 OC-SORT + HP 比 OC-SORT 高多少？",
     "values": ["1.74"], "needs": "P1 Table 4, pedestrian block + arithmetic"},
]


def ask(content) -> tuple[str, float, dict, str]:
    body = {"model": MODEL, "messages": [{"role": "user", "content": content}],
            "max_tokens": 1200, "temperature": 0,
            "chat_template_kwargs": {"enable_thinking": False}}
    t = time.time()
    req = urllib.request.Request(
        URL, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {KEY}"})
    with urllib.request.urlopen(req, timeout=900) as r:
        d = json.load(r)
    m = d["choices"][0]["message"]
    return ((m.get("content") or m.get("reasoning") or ""), time.time() - t,
            d.get("usage") or {}, d["choices"][0].get("finish_reason") or "")


def image_part(payload: bytes) -> dict:
    return {"type": "image_url",
            "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(payload).decode()}}


def hit(answer: str, values: list[str]) -> list[str]:
    import re
    flat = re.sub(r"(?<=\d),(?=\d{3})", "", answer)
    return [v for v in values
            if re.search(r"(?<![\d.])" + re.escape(re.sub(r"(?<=\d),(?=\d{3})", "", v)) + r"(?![\d.])", flat)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=int, default=8000)
    ap.add_argument("--dpi", type=int, default=120)
    ap.add_argument("--only", default="")
    ap.add_argument("--out", type=Path, default=Path("out/ab_crossdoc.json"))
    args = ap.parse_args()
    paths = [p for p in ("all_text", "docpack", "pack_16k", "doc_images")
             if not args.only or p in args.only.split(",")]

    counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)
    pdfs = {LABELS[f.name]: f for f in CORPUS.glob("pdfs/*.pdf")}
    texts, images = {}, []
    for label, path in pdfs.items():
        doc = pymupdf.open(path)
        texts[label] = "\n\n".join(p.get_text() for p in doc)
        images.extend(image_part(doc[i].get_pixmap(dpi=args.dpi).tobytes("jpg"))
                      for i in range(len(doc)))
    all_text = "\n\n".join(f"===== {k} =====\n{v}" for k, v in texts.items())
    print(f"all_text tokens={counter(all_text)}  doc_images={len(images)} pages",
          flush=True)

    rows = []
    for case in CASES:
        row = {"q": case["q"], "values": case["values"], "needs": case["needs"]}
        for path in paths:
            if path == "all_text":
                answer, sec, usage, fr = ask(
                    f"以下是三篇论文全文。\n\n{all_text}\n\n问题：{case['q']}")
                tokens = usage.get("prompt_tokens", counter(all_text))
            elif path == "doc_images":
                answer, sec, usage, fr = ask(
                    images + [{"type": "text", "text": case["q"] + " 只给数值和出处。"}])
                tokens = usage.get("prompt_tokens", 0)
            else:
                budget = args.budget * 2 if path == "pack_16k" else args.budget
                pack = docpack.build_pack(CORPUS, case["q"], budget, counter)
                answer, sec, usage, fr = ask(
                    f"以下是证据片段。\n\n{pack.text}\n\n问题：{case['q']}")
                tokens = counter(pack.text)
            found = hit(answer, case["values"])
            row[path] = {"tokens": tokens, "sec": round(sec, 1), "hit": found,
                         "finish": fr, "completion": usage.get("completion_tokens"),
                         "score": len(found), "ok": len(found) == len(case["values"]),
                         "answer": answer[:1600]}
            print(f"  {path:11s} {len(found)}/{len(case['values'])} tok={tokens} "
                  f"{sec:.1f}s {answer[:80]!r}", flush=True)
        rows.append(row)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=2))
    total = sum(len(r["values"]) for r in rows)
    print("\n=== summary ===")
    for path in paths:
        got = sum(r[path]["score"] for r in rows)
        ok = sum(1 for r in rows if r[path]["ok"])
        tok = sum(r[path]["tokens"] for r in rows) / len(rows)
        sec = sum(r[path]["sec"] for r in rows)
        print(f"{path:11s} 题级 {ok}/{len(rows)}  值级 {got}/{total}  "
              f"平均 {tok:.0f} tok  {sec:.0f}s")


if __name__ == "__main__":
    main()
