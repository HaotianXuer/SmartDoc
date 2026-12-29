#!/bin/sh
set -a
. /root/dsh/docagent.env
set +a
export COMBINE_LLM_BASE_URL="${COMBINE_LLM_BASE_URL:-http://127.0.0.1:8010/v1}"
export COMBINE_LLM_MODEL="${COMBINE_LLM_MODEL:-qwen3.5-35b-a3b}"
export COMBINE_LLM_API_KEY="${COMBINE_LLM_API_KEY:-${DOCUMENT_MODEL_API_KEY:-}}"
export COMBINE_CORPUS="${COMBINE_CORPUS:-/root/dsh/combine-corpus}"
export COMBINE_DENSE="${COMBINE_DENSE:-off}"
export COMBINE_PREFILTER="${COMBINE_PREFILTER:-lexical}"
export DOCUI_QA_BACKEND="${DOCUI_QA_BACKEND:-combine}"
cd /root/dsh/docui-v2 || exit 1
exec /root/dsh/venv/bin/python server.py
