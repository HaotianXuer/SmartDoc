#!/usr/bin/env python3
"""Does a cached chart reading actually change what a text-only pack answers?

`tools/chart_bench.py` compared two *request shapes* (text only vs crop
attached) and concluded pixels win. This bench asks the question that decides
whether the pipeline change is worth keeping: with the reading baked into the
index, can a **text-only** pack answer numbers that exist nowhere else?

Each case names a label printed only in a figure (not in any table). The control
removes exactly the `[chart]` lines from the same pack, so the two arms differ by
one thing and there is no retrieval variance between them.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import docpack  # noqa: E402

TEXT_URL = "http://127.0.0.1:8006/v1/chat/completions"
TEXT_MODEL = "Qwen3.5-35B-A3B-INT8"
KEY = "REPLACE_MODEL_KEY"
CORPUS = Path("/home/user/agent/DSH/workspace/corpus-wide")

# `want` are the gridline values; `tol` accepts a gridline read against the
# original table value (measured: mean 0.33, max 1.7 on the MOT20 panel).
CASES = [
    {"q": "Tube_TK 的 FPS 和 MOTA 在图中各是多少？",
     "docs": ["doc_772e647095359c8f"], "want": {"FPS": (0, 1.5), "MOTA": (63, 1.5)},
     "label": "Tube_TK",
     "why": "Tube_TK appears only in the scatter, in no table of this paper"},
    {"q": "图中 Chained-Tracker 的 MOTA 是多少？",
     "docs": ["doc_772e647095359c8f"], "want": {"MOTA": (66, 1.5)},
     "label": "Chained-Tracker",
     "why": "Chained-Tracker is labelled only on the scatter"},
    {"q": "BoT-SORT-RelID 在 MOT20 散点图里的 IDF1 是多少？",
     "docs": ["doc_4d6c8cdf0ee444dc"], "want": {"IDF1": (78, 0.4)},
     "label": "BoT-SORT-Re",
     "why": "the plot's spelling '-' differs from the table's '-', only the reading carries it"},
]

# These three labels are the only ones printed in a figure and in no table
# (`grep` over every table block in corpus-wide). Any question about a label
# that also appears in a table cannot distinguish "reading added" from "table
# happened to answer it" - the first version of this bench made exactly that
# mistake: the OCSORT/TransMOT cases passed without the reading too.

def ask(pack_text: str, question: str) -> str:
    body = {"model": TEXT_MODEL,
            "messages": [{"role": "user", "content":
                          f"证据片段：\n{pack_text}\n\n问题：{question}"
                          "只回答数值，格式 `名称=数值`，每行一个。"}],
            "max_tokens": 160, "temperature": 0.0,
            "chat_template_kwargs": {"enable_thinking": False}}
    request = urllib.request.Request(
        TEXT_URL, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {KEY}"})
    with urllib.request.urlopen(request, timeout=300) as response:
        payload = json.load(response)
    return payload["choices"][0]["message"].get("content") or ""


NUM = re.compile(r"[-+]?\d+(?:\.\d+)?")


def score(answer: str, want: dict, label: str) -> dict:
    """Match values positionally against the arm under test.

    The model answers `Tube_TK=0 / Tube_TK=63` - it names the *subject*, not the
    metric, because that is how the question was phrased. Looking for "FPS" in
    that string scores every correct answer as missing. What is actually under
    test is whether the two numbers match the two gold values, so take the
    numbers attached to the label, in order, and compare positionally.
    """
    row = [m for m in re.finditer(rf"{re.escape(label)}\s*[=≈:]?\s*({NUM.pattern})",
                                  answer, re.I)]
    got_values = [float(m.group(1)) for m in row]
    if not got_values:
        # fall back to any number in the answer, still positionally
        got_values = [float(x) for x in NUM.findall(answer)]
    ok = {}
    for i, (name, (gold, tol)) in enumerate(want.items()):
        value = got_values[i] if i < len(got_values) else None
        ok[name] = value is not None and abs(value - gold) <= tol
    return {"got": {k: (got_values[i] if i < len(got_values) else None)
                    for i, k in enumerate(want)},
            "ok": ok, "pass": all(ok.values())}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", type=Path, default=CORPUS)
    ap.add_argument("--budget", type=int, default=6000)
    ap.add_argument("--out", type=Path, default=Path("out/chart_pack_bench.json"))
    args = ap.parse_args(argv)

    counter = docpack.Counter()
    rows = []
    for case in CASES:
        pack = docpack.build_pack(args.corpus, case["q"], args.budget, counter,
                                  docs=case["docs"])
        with_chart = pack.text
        without = "\n".join(line for line in with_chart.splitlines()
                            if not line.startswith("[chart]"))
        lines = sum(1 for line in with_chart.splitlines()
                    if line.startswith("[chart]"))
        row = {"question": case["q"], "why": case["why"],
               "want": {k: v[0] for k, v in case["want"].items()},
               "chart_lines": lines,
               # With no `[chart]` line the two arms are byte-identical, so a
               # pass/fail difference is sampling noise, not the reading. The
               # first version of this table counted such a case as "with the
               # reading it passed", which is how 3/3 appeared.
               "valid": lines > 0}
        for arm, text in (("with_chart", with_chart), ("without_chart", without)):
            answer = ask(text, case["q"])
            row[arm] = {"answer": answer.strip()[:200],
                        "tokens": counter(text),
                        **score(answer, case["want"], case["label"])}
        rows.append(row)
        print(f"{case['q'][:34]} chart_lines={row['chart_lines']} "
              f"with={row['with_chart']['pass']} "
              f"without={row['without_chart']['pass']}"
              + ("" if row["valid"] else "  [invalid: no reading in pack]"), flush=True)

    valid = [r for r in rows if r["valid"]]
    summary = {"cases": len(rows), "valid_cases": len(valid),
               "with_chart": sum(r["with_chart"]["pass"] for r in valid),
               "without_chart": sum(r["without_chart"]["pass"] for r in valid),
               "invalid": len(rows) - len(valid)}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"summary": summary, "cases": rows},
                                   ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
