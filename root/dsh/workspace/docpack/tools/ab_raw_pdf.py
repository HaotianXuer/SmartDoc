#!/usr/bin/env python3
"""Baseline A/B: what happens if you just hand the PDF to the model.

Four paths, same questions:

  full_text   all 11 pages as plain text (PyMuPDF get_text). This is what a
              naive "feed the PDF" pipeline actually produces: 17.5K tokens of
              reading-order text with every table flattened into a column of
              loose numbers.
  page_image  the single page that holds the answer, rendered at 140 dpi. The
              most generous "feed the PDF" variant - it still needs the page
              number, which a real user does not supply.
  doc_images  all 11 pages as images, 19.6K prompt tokens. The realistic
              multimodal "just upload the PDF" path.
  docpack     the 8K budgeted evidence pack from this repo.

Scoring is guarded value recovery: a value counts only when it appears as a
standalone number (boundaries checked, thousands separators normalised), and a
question counts only when *all* its values are recovered. Prose quality is not
scored. Every gold value here was read off the source PDF by hand.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import docpack  # noqa: E402
import pymupdf  # noqa: E402

PDF = Path("/home/user/agent/DSH/workspace/paperweave-trial/pdfs/"
           "Observation-Centric_SORT_Rethinking_SORT_for_Robust_Multi-Object_Tracking.pdf")
CORPUS = Path("/home/user/agent/DSH/workspace/paperweave-trial")
DOC = "doc_2b5453384ed60b6e"
URL = "http://127.0.0.1:8006/v1/chat/completions"
KEY = "REPLACE_MODEL_KEY"
MODEL = "Qwen3.5-35B-A3B-INT8"

# page is 1-based, for the page_image path only.
CASES = [
    {"q": "Table 1 里 OC-SORT 和 ByteTrack 在 MOT17 上的 HOTA、MOTA 分别是多少？",
     "page": 7, "values": ["63.2", "78.0", "63.1", "80.3"]},
    {"q": "Table 2 里 OC-SORT 和 ByteTrack 在 MOT20 上的 HOTA、MOTA 分别是多少？",
     "page": 7, "values": ["62.1", "75.5", "61.3", "77.8"]},
    {"q": "Table 3 里 OC-SORT 在 DanceTrack 上的 HOTA 和 MOTA 分别是多少？",
     "page": 7, "values": ["54.6", "89.6"]},
    {"q": "Table 4 里 KITTI car 类上，OC-SORT 和 OC-SORT + HP 的 HOTA 分别是多少？",
     "page": 8, "values": ["74.64", "76.54"]},
    {"q": "Table 4 里 KITTI pedestrian 类上，OC-SORT + HP 相比 OC-SORT 的 HOTA 提升了多少？",
     "page": 8, "values": ["1.74"]},
    {"q": "Table 5 消融实验里，加上 ORU 后 MOT17-val 的 HOTA 比 baseline 高多少？",
     "page": 8, "values": ["1.4"]},
    {"q": "Table 5 消融实验里，加上 ORU 后 DanceTrack-val 的 HOTA 比 baseline 高多少？",
     "page": 8, "values": ["0.7"]},
    {"q": "Table 6 里在 MOT17-val 上，GPR 的 HOTA 比 Const. Speed 低多少？",
     "page": 8, "values": ["3.4"]},
    {"q": "Table 7 里在 MOT17-val 上 OCM 的 Δt 取多少时 HOTA 最好？最好时的 HOTA 是多少？",
     "page": 8, "values": ["66.5"]},
    {"q": "Table 7 里在 DanceTrack-val 上 OCM 的 Δt 取多少时 HOTA 最好？最好时的 HOTA 是多少？",
     "page": 8, "values": ["52.2"]},
    {"q": "OC-SORT 在 Intel i9-9980XE CPU 上跑到多少 FPS？",
     "page": 7, "values": ["793"]},
]


def ask(content, max_tokens: int = 1200) -> tuple[str, float, dict]:
    body = {"model": MODEL, "messages": [{"role": "user", "content": content}],
            "max_tokens": max_tokens, "temperature": 0,
            "chat_template_kwargs": {"enable_thinking": False}}
    started = time.time()
    req = urllib.request.Request(
        URL, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {KEY}"})
    with urllib.request.urlopen(req, timeout=900) as resp:
        payload = json.load(resp)
    msg = payload["choices"][0]["message"]
    text = msg.get("content") or msg.get("reasoning") or ""
    return text, time.time() - started, payload.get("usage") or {}


def _values_in(answer: str, values: list[str]) -> list[str]:
    flat = re.sub(r"(?<=\d),(?=\d{3})", "", answer)
    found = []
    for value in values:
        pattern = r"(?<![\d.])" + re.escape(value) + r"(?![\d.])"
        if re.search(pattern, flat):
            found.append(value)
    return found


def image_part(payload: bytes) -> dict:
    b64 = base64.b64encode(payload).decode()
    return {"type": "image_url",
            "image_url": {"url": "data:image/jpeg;base64," + b64}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=int, default=8000)
    ap.add_argument("--dpi", type=int, default=140)
    ap.add_argument("--out", type=Path,
                    default=Path("out/ab_raw_pdf2.json"))
    ap.add_argument("--only", default="", help="comma separated path names")
    args = ap.parse_args()

    doc = pymupdf.open(PDF)
    counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)
    full_text = "\n\n".join(page.get_text() for page in doc)
    full_tokens = counter(full_text)
    doc_images = [image_part(doc[i].get_pixmap(dpi=args.dpi).tobytes("jpg"))
                  for i in range(len(doc))]
    paths = [p for p in ("full_text", "page_image", "doc_images", "docpack")
             if not args.only or p in args.only.split(",")]
    print(f"full_text tokens={full_tokens} pages={len(doc)}", flush=True)

    rows = []
    for case in CASES:
        question = case["q"]
        row = {"q": question, "page": case["page"], "values": case["values"]}
        for path in paths:
            if path == "full_text":
                prompt = ("以下是论文全文的纯文本，请回答问题。\n\n"
                          f"{full_text}\n\n问题：{question}")
                answer, sec, usage = ask(prompt)
                tokens = usage.get("prompt_tokens", full_tokens)
            elif path == "page_image":
                answer, sec, usage = ask(
                    [image_part(doc[case["page"] - 1].get_pixmap(dpi=args.dpi)
                                .tobytes("jpg")),
                     {"type": "text", "text": question + " 只给数值。"}])
                tokens = usage.get("prompt_tokens", 0)
            elif path == "doc_images":
                answer, sec, usage = ask(
                    doc_images + [{"type": "text", "text": question + " 只给数值。"}])
                tokens = usage.get("prompt_tokens", 0)
            else:
                pack = docpack.build_pack(CORPUS, question, args.budget,
                                          counter, docs=[DOC])
                answer, sec, usage = ask(
                    "以下是论文的证据片段，请回答问题。\n\n"
                    f"{pack.text}\n\n问题：{question}")
                tokens = counter(pack.text)
            hit = _values_in(answer, case["values"])
            row[path] = {"tokens": tokens, "sec": round(sec, 1),
                         "hit": hit, "score": len(hit),
                         "ok": len(hit) == len(case["values"]),
                         "answer": answer[:1600]}
            print(f"  {path:11s} {len(hit)}/{len(case['values'])} "
                  f"tok={tokens} {sec:.1f}s {answer[:70]!r}", flush=True)
        rows.append(row)
        print(f"[{case['q'][:40]}]", flush=True)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=2))

    print("\n=== summary ===")
    total_values = sum(len(r["values"]) for r in rows)
    for path in paths:
        got = sum(r[path]["score"] for r in rows)
        ok = sum(1 for r in rows if r[path]["ok"])
        sec = sum(r[path]["sec"] for r in rows)
        tok = sum(r[path]["tokens"] for r in rows) / len(rows)
        print(f"{path:11s} 题级 {ok}/{len(rows)}  值级 {got}/{total_values}  "
              f"平均 prompt {tok:.0f} tok  {sec:.0f}s")


if __name__ == "__main__":
    main()
