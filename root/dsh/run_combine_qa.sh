#!/usr/bin/env bash
set -euo pipefail
set -a
. /root/dsh/docagent.env
set +a
export COMBINE_LLM_BASE_URL="http://127.0.0.1:8010/v1"
export COMBINE_LLM_MODEL="qwen3.5-35b-a3b"
export COMBINE_LLM_API_KEY="${DOCUMENT_MODEL_API_KEY:-}"
export COMBINE_CORPUS="${COMBINE_CORPUS:-/root/dsh/combine-corpus}"
export COMBINE_DENSE="${COMBINE_DENSE:-off}"
cd /root/dsh/workspace
exec /root/dsh/venv/bin/python -m combine_agent --corpus "$COMBINE_CORPUS" --dense "$COMBINE_DENSE" "$@"
