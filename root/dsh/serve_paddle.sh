#!/usr/bin/env bash
# PaddleOCR-VL-1.8 vLLM 服务（与 35B 共用单卡，小份额显存）。
set -euo pipefail
PORT=${1:-8017}
GPU=${2:-0}
MODEL=${PADDLE_MINERU_MODEL_DIR:-/auto-tmp/ocr-bench/models/PaddleOCR-VL-1.8}
VLLM=${VLLM_BIN:-/auto-tmp/envs/vllm/bin/vllm}
UTIL=${PADDLE_VLLM_UTIL:-0.20}
free=$(nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits -i "$GPU" | tr -d " ")
[ "$free" -ge 20000 ] || { echo "GPU$GPU free only ${free}MiB" >&2; exit 1; }
CUDA_VISIBLE_DEVICES=$GPU exec "$VLLM" serve "$MODEL" \
  --served-model-name PaddleOCR-VL-1.8-0.9B \
  --trust-remote-code \
  --max-num-batched-tokens 16384 \
  --max-model-len 16384 \
  --gpu-memory-utilization "$UTIL" \
  --no-enable-prefix-caching \
  --trust-request-mm-kwargs \
  --host 127.0.0.1 --port "$PORT"
