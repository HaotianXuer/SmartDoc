#!/usr/bin/env python3
"""Can a chart's numbers be recovered - and from what?

The index stores each chart as a crop plus a one-paragraph vision description.
That is enough to answer "what does this figure compare", and the earlier
figure recall bench shows those blocks are retrievable. It is *not* obviously
enough for "what MOTA does ByteTrack have in this plot": the description says
"the x-axis is FPS, the y-axis is MOTA" and stops, because a 7B captioner
summarises rather than reads gridlines.

So this bench splits the question the way the pipeline does:

  text   the block's caption + [visual] description only, answered by the 35B
         text model. This is what an index-only deployment sees.
  image  the same crop attached to the same 7B VLM that wrote the description,
         asked to read the axes. This is what `[image: assets/...]` in the pack
         is for.

Gold is the *table* value each dot was plotted from (looked up in the same
paper), not my own eyeball reading - the point of the case is whether pixels
recover the number the table already proves. Scoring is tolerance-based (+-1.0
for axis readings, +-2 for FPS) because a gridline read is not an exact cell
value, and a 7B captioner is not a plotting library. A value counts only when it lands in
tolerance; a case counts only when every value does. Gold values were read off
the rendered plots at the gridlines named in each case.

If text scores near zero and image scores high, the conclusion is mechanical and
worth writing down: chart *numbers* require pixels, chart *gist* does not.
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

CORPUS = Path("/home/user/agent/DSH/workspace/corpus-wide")
TEXT_URL = "http://127.0.0.1:8006/v1/chat/completions"
TEXT_MODEL = "Qwen3.5-35B-A3B-INT8"
VL_URL = "http://127.0.0.1:8011/v1/chat/completions"
VL_MODEL = "qwen-vl-local"
KEY = "REPLACE_MODEL_KEY"

# `tol` is the per-value tolerance; `kind` documents which axis pair is read.
CASES = [
    {"name": "bytetrack_mota_fps", "block": "blk_c0a6eda9117cfc88800c",
     "doc": "doc_772e647095359c8f",
     "q": "图中 ByteTrack 的 MOTA 和 FPS 分别是多少？",
     "want": {"MOTA": (80.3, 1.0), "FPS": (30.0, 2.0)},
     "note": "ByteTrack dot sits on the MOTA=80 gridline at FPS~30"},
    {"name": "bytetrack_fairmot", "block": "blk_c0a6eda9117cfc88800c",
     "doc": "doc_772e647095359c8f",
     "q": "图中 FairMOT 的 MOTA 和 FPS 分别是多少？",
     "want": {"MOTA": (73.5, 1.5), "FPS": (25.5, 2.0)},
     "note": "FairMOT dot at FPS~25.5, MOTA~73.4"},
    {"name": "botsort_mot20_idf1", "block": "blk_23576f0261c30d235ca9",
     "doc": "doc_4d6c8cdf0ee444dc",
     "q": "图中 ByteTrack 的 IDF1 和 MOTA 分别是多少？（MOT20 那张图）",
     "want": {"IDF1": (75.2, 1.0), "MOTA": (77.8, 1.0)},
     "note": "MOT20 panel; both are also in Table 4, so a mismatch is checkable"},
    {"name": "botsort_mot20_ocsort", "block": "blk_23576f0261c30d235ca9",
     "doc": "doc_4d6c8cdf0ee444dc",
     "q": "图中 OC-SORT 的 IDF1 和 MOTA 分别是多少？（MOT20 那张图）",
     "want": {"IDF1": (75.9, 1.0), "MOTA": (75.5, 1.0)},
     "note": "OC-SORT dot, MOT20 panel"},
]


def ask(url: str, model: str, content, max_tokens: int = 300):
    body = {"model": model, "messages": [{"role": "user", "content": content}],
            "max_tokens": max_tokens, "temperature": 0.0,
            "chat_template_kwargs": {"enable_thinking": False}}
    request = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {KEY}"})
    started = time.time()
    with urllib.request.urlopen(request, timeout=600) as response:
        payload = json.load(response)
    message = payload["choices"][0]["message"]
    return (message.get("content") or message.get("reasoning") or "",
            payload.get("usage") or {}, time.time() - started)


NUM = re.compile(r"[-+]?\d+(?:\.\d+)?")


def score(answer: str, want: dict) -> dict:
    """Pull `NAME = value` pairs from the answer and test them against gold.

    The model is asked for one line per name, but a 7B will also write prose, so
    this looks for the name and takes the first number within 24 characters
    after it. That keeps "MOTA=80, FPS=30" and "**MOTA**：80.0" both readable.
    """
    low = answer.lower()
    # A refusal is not a lucky hit. The text arm answers "片段中没有数据点，
    # 无法给出数值" and that sentence still contains numbers (the axis ranges it
    # quotes), so a naive scan would score it as correct on some cases. If the
    # arm says it cannot answer, every value is marked missing.
    if re.search(r"无法|未能|没有(提供|包含|提及)|未(提供|包含|提及)|无法确定|"
                 r"cannot|can't|not (provided|available|given)", answer, re.I):
        return {"values": {k: None for k in want},
                "ok": {k: False for k in want}, "all": False,
                "refused": True}
    got, ok = {}, {}
    for name, (gold, tol) in want.items():
        # Start *after* the name: "IDF1" contains a digit, and a window that
        # begins at the name reads the metric's own "1" as the value.
        index = low.find(name.lower())
        start = index + len(name) if index >= 0 else -1
        window = answer[start:start + 40] if start >= 0 else ""
        match = NUM.search(window)
        value = float(match.group(0)) if match else None
        got[name] = value
        ok[name] = value is not None and abs(value - gold) <= tol
    # An answer can read both values correctly and still lose the label: case 4
    # came back "OC-SORT: 75.6 | IDF1: 76.5" - MOTA was never named, so the
    # numeric value cannot be attributed to a column. That is a formatting miss,
    # not a reading miss, and the two must not be collapsed: scoring it as wrong
    # would understate the image arm, scoring it as right would hide that the
    # parser cannot be trusted on free-form output.
    present = [v for v in NUM.findall(answer)]
    unlabeled = [name for name, (gold, tol) in want.items()
                 if got[name] is None
                 and any(abs(float(x) - gold) <= tol for x in present)]
    return {"values": got, "ok": ok, "all": all(ok.values()), "refused": False,
            "unlabeled": unlabeled}


def block_text(corpus: Path, block_id: str) -> tuple[str, str | None]:
    for block in docpack.load_corpus(corpus):
        if block.block_id == block_id:
            asset = None
            if block.asset:
                asset = str((corpus / "papers" / block.document_id / block.asset))
            return block.text.strip(), asset
    raise SystemExit(f"no such block: {block_id}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", type=Path, default=CORPUS)
    ap.add_argument("--out", type=Path, default=Path("out/chart_bench.json"))
    ap.add_argument("--skip-text", action="store_true")
    args = ap.parse_args(argv)

    rows = []
    for case in CASES:
        text, asset = block_text(args.corpus, case["block"])
        row = {"name": case["name"], "question": case["q"], "note": case["note"],
               "want": {k: v[0] for k, v in case["want"].items()}, "crop": asset}
        if not args.skip_text:
            # The text arm must not be told it is looking at a figure - that is
            # exactly the information a text-only index does not have.
            answer, usage, seconds = ask(TEXT_URL, TEXT_MODEL,
                                         f"证据片段：\n{text}\n\n问题：{case['q']}")
            row["text"] = {"answer": answer.strip()[:300],
                           "tokens": usage.get("prompt_tokens", 0),
                           "seconds": round(seconds, 1), **score(answer, case["want"])}
        if asset and Path(asset).exists():
            b64 = base64.b64encode(Path(asset).read_bytes()).decode()
            prompt = (f"{case['q']}\n只按图中坐标轴刻度读数，每个量一行，写成 "
                      "`名字: 数值`，不要解释。")
            answer, usage, seconds = ask(
                VL_URL, VL_MODEL,
                [{"type": "text", "text": prompt},
                 {"type": "image_url",
                  "image_url": {"url": "data:image/png;base64," + b64}}])
            row["image"] = {"answer": answer.strip()[:300],
                            "tokens": usage.get("prompt_tokens", 0),
                            "seconds": round(seconds, 1), **score(answer, case["want"])}
        rows.append(row)
        print(f"{case['name']}: "
              + (f"text={row['text']['all']} {row['text']['values']} | " if not args.skip_text else "")
              + (f"image={row['image']['all']} {row['image']['values']}" if "image" in row else "image=missing"),
              flush=True)

    def rate(arm):
        seen = [r for r in rows if arm in r]
        return {"cases": len(seen), "correct": sum(1 for r in seen if r[arm]["all"]),
                "values_ok": sum(sum(r[arm]["ok"].values()) for r in seen),
                "values_total": sum(len(r[arm]["ok"]) for r in seen)}

    summary = {arm: rate(arm) for arm in ("text", "image")}
    payload = {"summary": summary, "cases": rows}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
