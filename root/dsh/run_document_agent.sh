#!/usr/bin/env bash
set -euo pipefail
set -a; . /root/dsh/docagent.env; set +a
cd /root/dsh/workspace
export DOCUMENT_TABLE_REPAIR=${DOCUMENT_TABLE_REPAIR:-off}
exec /root/dsh/venv/bin/python -m document_agent --config /root/dsh/document-agent/config.toml serve
