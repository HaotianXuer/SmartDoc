#!/usr/bin/env python3
"""Prove a compacted transcript can still be re-grounded in the source.

Simulates the worst case for post-compaction answering: the document is gone
from context and only a handful of citations survive. Each citation must
resolve back to text that still contains the number it originally proved.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docpack

DEFAULT_CORPUS = Path("/home/user/agent/DSH/workspace/paperweave-trial")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("doc")
    ap.add_argument("--corpus", default=str(DEFAULT_CORPUS))
    ap.add_argument("--budget", type=int, default=8000)
    ap.add_argument("question")
    ap.add_argument("--out")
    args = ap.parse_args(argv)

    corpus = Path(args.corpus)
    counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)
    pack = docpack.build_pack(corpus, args.question, args.budget, counter, docs=[args.doc])
    blocks = docpack.load_corpus(corpus)
    by_cite = {b.cite: b for b in blocks}

    # Facts the pack asserts about tables, and the citation that carries them.
    claims = [c for c in docpack.extract_claims(pack.text) if c.key[0] == "table"]
    recalls = []
    lost = []
    for claim in claims:
        cite = next((i.block.cite for i in pack.items if i.block.block_id == claim.block_id), None)
        if cite is None:
            lost.append({"row": claim.row, "value": claim.value, "why": "no citation in pack"})
            continue
        source = by_cite.get(cite)
        if source is None:
            lost.append({"row": claim.row, "value": claim.value, "why": f"unresolvable {cite}"})
            continue
        text = docpack.render_table(source) if source.type == "table" else source.text
        # Facts are stored normalised ("5243"), the source renders "5,243".
        ok = claim.value in {docpack._norm_num(v) for v in docpack.numeric_cells(text)}
        recalls.append({"cite": cite, "row": claim.row, "value": claim.value, "ok": ok})
        if not ok:
            lost.append({"row": claim.row, "value": claim.value, "why": "value absent at cite"})

    # The "compacted" transcript keeps only citations, not the document text.
    compacted = {
        "question": args.question,
        "pack_tokens": counter(pack.text),
        "kept_citations": [i.block.cite for i in pack.items],
    }
    report = {
        "document": args.doc,
        "compacted_transcript": compacted,
        "claims_checked": len(recalls),
        "claims_recalled": sum(1 for r in recalls if r["ok"]),
        "lost": lost[:15],
        "complete": not lost and bool(claims),
    }
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("claims_checked", "claims_recalled", "complete")},
                     indent=2, ensure_ascii=False))
    if lost:
        print(json.dumps(report["lost"][:5], indent=2, ensure_ascii=False))
        raise SystemExit(1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
