#!/usr/bin/env bash
set -euo pipefail
/auto-tmp/envs/vllm/bin/python -m venv /root/dsh/venv
/root/dsh/venv/bin/pip install -q --retries 5 --timeout 60 \
  -i https://mirrors.aliyun.com/pypi/simple/ \
  fastapi httpx pillow pypdf "pymupdf==2.1" uvicorn "transformers==5.20.2" \
  /root/dsh/paperweave-src
/root/dsh/venv/bin/paperweave --version
/root/dsh/venv/bin/python -c "import document_agent" 2>/dev/null || true
echo DOCAGENT_ENV_OK
