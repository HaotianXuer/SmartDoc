#!/usr/bin/env python3
"""Grade a parsed scan against values only a working OCR could recover.

The point is not "words look similar". These are the table cells the answer
depends on; if OCR failed, they are simply absent. Run the packer over the same
corpus so the check covers parser -> corpus -> pack, not just parser output.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import docpack  # noqa: E402

# Table 2 of OC-SORT on page 7: OC-SORT vs ByteTrack, HOTA / MOTA.
GOLD = {"62.1": "OC-SORT HOTA", "75.5": "OC-SORT MOTA",
        "61.3": "ByteTrack HOTA", "77.8": "ByteTrack MOTA"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", type=Path, required=True)
    ap.add_argument("--budget", type=int, default=4000)
    ap.add_argument("--question",
                    default="扫描件里 OC-SORT 和 ByteTrack 在 MOT20 上的 HOTA、MOTA 分别是多少？")
    args = ap.parse_args()

    blocks = docpack.load_corpus(args.corpus)
    tables = [b for b in blocks if b.type == "table"]
    counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)
    pack = docpack.build_pack(args.corpus, args.question, args.budget, counter)

    result = {
        "blocks": len(blocks),
        "tables": len(tables),
        "pack_tokens": counter(pack.text),
        "values": {value: (value in pack.text) for value in GOLD},
    }
    result["all_present"] = all(result["values"].values())
    print(result)
    return 0 if result["all_present"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
