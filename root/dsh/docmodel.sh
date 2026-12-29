#!/usr/bin/env bash
# Time-sliced single-GPU model slot.
#   docmodel.sh use 35b|27b|4b     # stop the other model, load this one on :8010
#   docmodel.sh status             # print the slot state
#
# Only ONE Qwen model occupies the RTX 6000D at a time (plus PaddleOCR-VL :8017).
# Every model is served on :8010 under the same served name, so DSH chat and
# document_agent keep one stable endpoint while the weights are swapped.
set -euo pipefail

PY=${DOCMODEL_PYTHON:-/auto-tmp/envs/vllm/bin/python}
JSON_PY=${DOCMODEL_JSON_PYTHON:-$PY}
LOG=${DOCMODEL_LOG_DIR:-/root/logs}
STATE=${DOCMODEL_STATE:-/root/dsh/active-model.json}
PORT=${DOCMODEL_PORT:-8010}
OCR_PORT=${DOCMODEL_OCR_PORT:-8017}
UTIL=${DOCMODEL_UTIL:-0.70}
SERVED_NAME=${DOCMODEL_SERVED_NAME:-qwen3.5-35b-a3b}

declare -A MODEL=(
  [35b]=/auto-tmp/models/Qwen3.5-35B-A3B-FP8
  [27b]=/auto-tmp/models/Qwen3.8-27B-AWQ-INT4
  [4b]=/auto-tmp/models/Qwen3.5-4B-AWQ-4bit
)
declare -A LOGNAME=([35b]=qwen35b.log [27b]=qwen27b.log [4b]=qwen4b.log)

state_write() { # active target status log
  "$JSON_PY" -c 'import json,sys,time
json.dump({"active":sys.argv[2],"target":sys.argv[3],"status":sys.argv[4],
           "updated":time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "util":float(sys.argv[5]),"log":sys.argv[6]},
          open(sys.argv[1],"w"))' "$STATE" "$1" "$2" "$3" "$UTIL" "$4"
}

port_up() { (echo >"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
up_code() { curl -s -o /dev/null -w '%{http_code}' --max-time 3 "http://127.0.0.1:$1/v1/models" || true; }
wait_free() {
  local p=$1
  for _ in $(seq 1 120); do port_up "$p" || return 0; sleep 1; done
  echo "port $p still busy" >&2; return 1
}
wait_ready() {
  local p=$1 tries=${2:-300} c
  for _ in $(seq 1 "$tries"); do
    c=$(up_code "$p")
    { [ "$c" = 200 ] || [ "$c" = 401 ]; } && return 0
    sleep 2
  done
  return 1
}
stop_port() {
  local p=$1
  mapfile -t pids < <(pgrep -f "openai\.api_server.*--port $p" || true)
  [ ${#pids[@]} -eq 0 ] && return 0
  kill -TERM "${pids[@]}" 2>/dev/null || true
  wait_free "$p"
  for _ in $(seq 1 60); do pgrep -f "openai\.api_server.*--port $p" >/dev/null || return 0; sleep 1; done
  echo "process on $p did not exit" >&2
  return 1
}

ensure_ocr() {
  local c; c=$(up_code "$OCR_PORT")
  { [ "$c" = 200 ] || [ "$c" = 401 ]; } && return 0
  echo "starting PaddleOCR-VL on :$OCR_PORT"
  setsid nohup /root/dsh/serve_paddle.sh "$OCR_PORT" 0 >>"$LOG/paddle_8017.log" 2>&1 </dev/null &
  wait_ready "$OCR_PORT" 180 || { echo "PaddleOCR-VL failed to start" >&2; return 1; }
}

start_model() {
  local name=$1 args
  args=(
    "$PY" -m vllm.entrypoints.openai.api_server
    --model "${MODEL[$name]}"
    --served-model-name "$SERVED_NAME"
    --trust-remote-code --tensor-parallel-size 1
    --max-model-len 65536 --max-num-batched-tokens 8192
    --gpu-memory-utilization "$UTIL"
    --host 127.0.0.1 --port "$PORT"
    --max-num-seqs 16 --api-key REPLACE_MODEL_KEY
  )
  if [ "$name" = 35b ]; then
    args+=(--enable-prefix-caching
           --enable-auto-tool-choice --tool-call-parser qwen3_xml --reasoning-parser qwen3)
  else
    # AWQ INT4 on SM120 has been stable with eager mode and without prefix caching.
    args+=(--enforce-eager --no-enable-prefix-caching
           --enable-auto-tool-choice --tool-call-parser qwen3_xml --reasoning-parser qwen3)
  fi
  echo "loading $name ($(basename "${MODEL[$name]}")) util=$UTIL"
  setsid nohup "${args[@]}" >>"$LOG/${LOGNAME[$name]}" 2>&1 </dev/null &
  wait_ready "$PORT" 300
}

cmd=${1:-}
case "$cmd" in
  status)
    if [ -f "$STATE" ]; then cat "$STATE"; else echo '{"active":"","status":"unknown"}'; fi
    exit 0
    ;;
  use) ;;
  *) echo "usage: $0 use {35b|27b|4b} | status" >&2; exit 2 ;;
esac
name=${2:-}
case "$name" in 35b|27b|4b) ;; *) echo "unknown model '$name'" >&2; exit 2 ;; esac

# Already the running model (with the expected memory share and no other model)?
if pgrep -af "openai\.api_server.*--port $PORT" 2>/dev/null | grep -q -- "--model ${MODEL[$name]}"; then
  c=$(up_code "$PORT")
  if { [ "$c" = 200 ] || [ "$c" = 401 ]; } &&
     pgrep -af "openai\.api_server.*--port $PORT" | grep -q -- "--gpu-memory-utilization $UTIL" &&
     ! pgrep -f "openai\.api_server.*--port 801[12]" >/dev/null; then
    ensure_ocr || true
    state_write "$name" "$name" ready "$LOG/${LOGNAME[$name]}"
    echo "already running: $name"
    exit 0
  fi
fi

state_write "" "$name" switching "$LOG/${LOGNAME[$name]}"
for p in "$PORT" 8011 8012; do stop_port "$p"; done
ensure_ocr || { state_write "" "$name" failed "$LOG/${LOGNAME[$name]}"; exit 1; }

if start_model "$name"; then
  state_write "$name" "$name" ready "$LOG/${LOGNAME[$name]}"
  echo "active: $name"
else
  state_write "" "$name" failed "$LOG/${LOGNAME[$name]}"
  echo "failed to load $name; see $LOG/${LOGNAME[$name]}" >&2
  exit 1
fi

nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader