#!/usr/bin/env bash
# combine_agent 一键启动
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
PY="${PY:-/home/sxz/miniconda3/envs/sxz_C/bin/python}"
CORPUS="${COMBINE_CORPUS:-/home/sxz/agent/DSH/workspace/paperweave-trial}"
DOC="${COMBINE_DOC:-doc_2b5453384ed60b6e}"
DENSE="${COMBINE_DENSE:-off}"
cd "$HERE/.."

run() { "$PY" -m combine_agent --corpus "$CORPUS" --dense "$DENSE" "$@"; }

cmd="${1:-demo}"
shift || true
case "$cmd" in
  doctor)
    run doctor "$@"
    ;;
  ingest)
    run ingest "$@"
    ;;
  selftest)
    run selftest "$@"
    ;;
  ask)
    run ask "$@"
    ;;
  mcp)
    exec "$PY" -m combine_agent --corpus "$CORPUS" --dense "$DENSE" mcp
    ;;
  dense)
    DENSE=on run ask "${1:-How does Observation-centric Re-Update work?}" --doc "$DOC"
    ;;
  demo)
    mkdir -p "$HERE/reports"
    run doctor > "$HERE/reports/doctor.json"
    run selftest --models "${MODELS:-none}" > "$HERE/reports/selftest-stdout.json"
    run ask "What is the HOTA of OC-SORT on DanceTrack?" --doc "$DOC" \
      > "$HERE/reports/demo-numeric.json"
    run ask "How does Observation-centric Re-Update work?" --doc "$DOC" \
      > "$HERE/reports/demo-narrative.json"
    run ask "Compare the evaluation datasets used by OC-SORT and CD-RMOT-Bench." \
      > "$HERE/reports/demo-multi-routed.json"
    "$PY" - "$HERE" <<'PY'
import json, pathlib, sys
here = pathlib.Path(sys.argv[1])
st = json.loads((here / "reports/selftest-stdout.json").read_text())
num = json.loads((here / "reports/demo-numeric.json").read_text())
nar = json.loads((here / "reports/demo-narrative.json").read_text())
mul = json.loads((here / "reports/demo-multi-routed.json").read_text())
print(json.dumps({
    "ok": st["ok"],
    "checks": st["checks"],
    "failed": st["failed"],
    "numeric": {"status": num["status"], "answer": num["answer"],
                "coverage": num["coverage"]},
    "narrative": {"status": nar["status"], "coverage": nar["coverage"]},
    "multi": {"status": mul["status"], "doc_ids": mul["doc_ids"],
              "per_document": [{"doc_id": d["doc_id"], "statements": len(d["statements"]),
                                "coverage_ok": d["coverage"]["ok"]}
                               for d in mul["per_document"]],
              "coverage": mul["coverage"]},
    "reports": str(here / "reports"),
}, ensure_ascii=False))
PY
    ;;
  llm-demo)
    mkdir -p "$HERE/reports"
    run ask "What is the HOTA of OC-SORT on DanceTrack?" --doc "$DOC" --mode llm \
      > "$HERE/reports/demo-llm-numeric.json"
    run ask "Calculate the HOTA difference of OC-SORT between MOT17-test and DanceTrack." \
      --doc "$DOC" --mode llm > "$HERE/reports/demo-llm-difference.json"
    run ask "How does Observation-centric Re-Update work?" --doc "$DOC" --mode llm \
      > "$HERE/reports/demo-llm-narrative.json"
    run ask "Compare the evaluation datasets used by OC-SORT and CD-RMOT-Bench." \
      --mode llm > "$HERE/reports/demo-llm-multi.json"
    run ask "Compare the HOTA of OC-SORT on DanceTrack across both papers." \
      --docs doc_2b5453384ed60b6e,doc_fc01521f4d4724ba --mode llm \
      > "$HERE/reports/demo-llm-crossdoc.json"
    run demo-page --reports "$HERE/reports" \
      --out "$HERE/reports/COMBINE-AGENT-LLM.html"
    ;;
  multi)
    mkdir -p "$HERE/reports"
    run ask "Compare the evaluation datasets used by OC-SORT and CD-RMOT-Bench." \
      > "$HERE/reports/demo-multi-routed.json"
    run ask "Compare the evaluation protocols and benchmark datasets of all documents." \
      > "$HERE/reports/demo-multi-all.json"
    run ask "What are the main contributions of OC-SORT and CD-RMOT-Bench?" \
      --docs doc_2b5453384ed60b6e,doc_3c9458961a9960ef \
      > "$HERE/reports/demo-multi-explicit.json"
    run ask "Compare the HOTA of OC-SORT on DanceTrack across both papers." \
      --docs doc_2b5453384ed60b6e,doc_fc01521f4d4724ba \
      > "$HERE/reports/demo-multi-numeric-mixed.json"
    run ask "对比 OC-SORT 和 CD-RMOT-Bench 的评估数据集" \
      > "$HERE/reports/demo-multi-zh.json"
    "$PY" - "$HERE" <<'PY'
import json, pathlib, sys
here = pathlib.Path(sys.argv[1])
out = []
for name in ("routed", "all", "explicit", "numeric-mixed", "zh"):
    r = json.loads((here / f"reports/demo-multi-{name}.json").read_text())
    out.append({"case": name, "status": r["status"], "doc_ids": r["doc_ids"],
                "numeric_kind": (r.get("numeric") or {}).get("kind"),
                "coverage": {k: r["coverage"][k] for k in
                             ("ok", "documents", "planned_tokens", "read_tokens",
                              "read_share", "saved")},
                "per_document": [{"doc_id": d["doc_id"],
                                  "statements": len(d["statements"]),
                                  "evidence": d["evidence_count"],
                                  "coverage_ok": d["coverage"]["ok"],
                                  "read_share": d["coverage"]["read_share"]}
                                 for d in r["per_document"]]})
print(json.dumps({"cases": out, "reports": str(here / "reports")},
                 ensure_ascii=False))
PY
    ;;
  webdemo)
    exec "$PY" -m combine_agent webdemo --host "${HOST:-0.0.0.0}" \
      --port "${PORT:-8902}"
    ;;
  *)
    echo "usage: $0 [doctor|ingest|selftest|ask|mcp|dense|llm-demo|multi|demo|webdemo]" >&2
    exit 2
    ;;
esac