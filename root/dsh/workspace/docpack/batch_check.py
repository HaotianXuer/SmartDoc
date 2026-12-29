#!/usr/bin/env python3
"""Verify batched reading of a long document: no pages skipped, no table missed.

Two independent checks, because a model that silently skips a batch still
sounds confident:

1. structural -- every source block lands in exactly one batch (see `plan`).
2. recall    -- each batch is asked which tables carry the target metric, and
   the answer is scored against the tables docpack knows are in that batch.

The second check is what catches "batch 4 said: nothing here" when batch 4
actually contains Table 8/9/10/11 with MOT20 HOTA/MOTA columns.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docpack

DEFAULT_CORPUS = Path("/home/user/agent/DSH/workspace/paperweave-trial")


def ask(prompt: str, url: str, key: str, model: str, max_tokens: int = 900) -> str:
    req = urllib.request.Request(
        f"{url.rstrip('/')}/chat/completions",
        data=json.dumps({
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": 0,
            "chat_template_kwargs": {"enable_thinking": False},
        }).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    with urllib.request.urlopen(req, timeout=600) as resp:
        payload = json.load(resp)
    choice = payload["choices"][0]
    # Truncation is a harness limit, not a model error. Report it instead of
    # scoring a cut-off answer as if it had genuinely found nothing.
    if choice.get("finish_reason") == "length":
        raise RuntimeError("answer hit max_tokens; raise --max-tokens and rerun")
    return choice["message"]["content"].strip()


def tables_with_metric(blocks, metric: str) -> list[str]:
    hits = []
    for b in blocks:
        if b.type != "table":
            continue
        header, _ = docpack.table_to_rows(b.text)
        if any(metric.lower() in h.lower() for h in header):
            hits.append(b.cite)
    return hits


def cited_tables(answer: str) -> set[int]:
    return {int(m) for m in re.findall(r"(?:表|Table)\s*(\d+)", answer, re.I)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("doc")
    ap.add_argument("--corpus", default=str(DEFAULT_CORPUS))
    ap.add_argument("--plan", required=True, help="JSON produced by `docpack.py plan`")
    ap.add_argument("--metric", default="HOTA")
    ap.add_argument("--batch-tokens", type=int, default=8000)
    ap.add_argument("--url", default="http://127.0.0.1:8005/v1")
    ap.add_argument("--key", default="REPLACE_MODEL_KEY")
    ap.add_argument("--model", default="Qwen3.5-35B-A3B")
    ap.add_argument("--max-tokens", type=int, default=4000)
    ap.add_argument("--out")
    args = ap.parse_args(argv)

    by_cite = {b.cite: b for b in docpack.load_corpus(Path(args.corpus))}
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    batches = plan["batches"]

    prompt_tpl = (
        "下面是一篇论文的第 {i}/{n} 批正文。请逐表列出所有出现 {metric} 数值的表格。\n"
        "不管表格的行名是 tracker、距离度量还是策略名，只要有 {metric} 列就要报。\n"
        "格式：每行「Table <表号> | p<页码> | <行名> | {metric}=<数值>」。"
        "若本批没有任何 {metric} 列，只回一行「NONE」。只依据原文，不要补充。\n\n"
    )

    rows = []
    ok = True
    for batch in batches:
        blocks = [by_cite[c] for c in batch["cites"]]
        expected = tables_with_metric(blocks, args.metric)
        expected_labels = {int(re.search(r"table\s*(\d+)", docpack.table_caption(by_cite[c].text), re.I).group(1))
                           for c in expected
                           if re.search(r"table\s*(\d+)", docpack.table_caption(by_cite[c].text), re.I)}
        text = "\n\n".join(
            f"[{c}] ({by_cite[c].section})\n"
            + (docpack.render_table(by_cite[c]) if by_cite[c].type == "table" else by_cite[c].text.strip())
            for c in batch["cites"]
        )
        answer = ask(prompt_tpl.format(i=batch["index"], n=len(batches), metric=args.metric)
                     + text, args.url, args.key, args.model, args.max_tokens)
        got = cited_tables(answer)
        # A batch that yields no rows must say NONE explicitly; silence would
        # otherwise pass as "found nothing" when it actually meant "not read".
        answered_none = bool(re.fullmatch(r"NONE[.。]?", answer.strip(), re.I))
        missed = sorted(expected_labels - got)
        if answered_none and expected_labels:
            missed = sorted(expected_labels)
        rows.append({
            "batch": batch["index"],
            "pages": batch["pages"],
            "tokens": batch["tokens"],
            "expected_tables": sorted(expected_labels),
            "reported_tables": sorted(got),
            "missed_tables": missed,
            "ok": not missed,
            "answered_none": answered_none,
            "answer_head": answer[:400],
        })
        if missed:
            ok = False

    structural = plan["coverage"]
    report = {
        "document": args.doc,
        "metric": args.metric,
        "structural_coverage": structural,
        "recall": {
            "batches": len(rows),
            "batches_ok": sum(1 for r in rows if r["ok"]),
            "missed_total": sum(len(r["missed_tables"]) for r in rows),
            "complete": ok,
        },
        "per_batch": rows,
    }
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("recall", "structural_coverage")},
                     indent=2, ensure_ascii=False))
    for r in rows:
        print(f"batch {r['batch']} p{r['pages']}: expected {r['expected_tables']} "
              f"reported {r['reported_tables']} missed {r['missed_tables']}")
    return 0 if ok and structural["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
