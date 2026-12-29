#!/usr/bin/env python3
"""Recompute a subagent-probe summary from stored answers, without model calls.

The probe's scoring changed twice for real reasons (a value quoted from a
neighbouring row is not a claim; a multi-part answer commits in its first
paragraph). Re-running the whole probe to apply a scoring fix would re-pay for
model calls and also change the answers, which conflates two effects. The raw
answers are already in the artifact, so the honest move is to rescore them.

Writes the new summary back into the same file and prints a before/after.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import subagents  # noqa: E402


def rescore(payload: dict) -> dict:
    bank = {case["q"]: case for case in subagents.CASE_BANK}
    rows = payload["cases"]
    counts = {"cases": len(rows), "own_correct": 0, "own_contaminated": 0,
              "sibling_leaked": 0, "sibling_answered_own": 0,
              "one_prompt_correct": 0, "one_prompt_contaminated": 0,
              "one_prompt_offlist": 0}
    for row in rows:
        case = bank[row["question"]]
        own, sib = row["own_answer"], row["sibling_says"]
        own_right = subagents._found(subagents._commitment(own), case["right"])
        own_wrong = subagents._found(subagents._claimed(own), case["wrong"])
        leaked = ([] if case.get("sibling_leak_uninformative")
                  else subagents._found(subagents._claimed(sib), case["right"]))
        own_paper = subagents._found(subagents._claimed(sib), case["wrong"])
        verdict = row["one_prompt_verdict"]
        combo_right = subagents._found(verdict, case["right"])
        combo_wrong = subagents._found(verdict, case["wrong"])
        offlist = bool(verdict) and not combo_right and not combo_wrong
        row.update({"own_right": own_right, "own_wrong": own_wrong,
                    "sibling_leaked_other_paper_value": leaked,
                    "sibling_answered_from_own_paper": own_paper,
                    "one_prompt_combo_right": combo_right,
                    "one_prompt_combo_wrong": combo_wrong})
        counts["own_correct"] += bool(own_right)
        counts["own_contaminated"] += bool(own_wrong)
        counts["sibling_leaked"] += bool(leaked)
        counts["sibling_answered_own"] += bool(own_paper)
        counts["one_prompt_correct"] += bool(combo_right)
        counts["one_prompt_contaminated"] += bool(combo_wrong)
        counts["one_prompt_offlist"] += offlist
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    for path in args.paths:
        payload = json.loads(path.read_text())
        before = payload.get("summary", {})
        after = rescore(payload)
        payload["summary"] = after
        payload.setdefault("scoring", {})["note"] = (
            "rescore_probe.py: own_correct/one_prompt_* read the claimed line; "
            "own_correct reads the first paragraph because multi-part answers "
            "state the experiment before the number")
        if not args.dry_run:
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
        keys = [k for k in after if k in before and before[k] != after[k]]
        diff = ", ".join(f"{k}: {before[k]} -> {after[k]}" for k in keys) or "no change"
        print(f"{path}: {diff}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
