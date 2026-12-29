#!/bin/bash
set -euo pipefail

export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
cd /root/dsh
logs=/root/logs
mkdir -p "$logs"

exec 9>/run/docagent-start.lock
flock -w 720 9

log() {
    printf '[%s] %s\n' "$(date '+%F %T %z')" "$*"
}

ready() {
    local endpoint=$1 code
    code=$(curl --noproxy '*' -s --max-time 3 -o /dev/null -w '%{http_code}' \
        "http://127.0.0.1:$endpoint") || return 1
    [[ "$code" == 200 || ( "$endpoint" == 8010/v1/models && "$code" == 401 ) ]]
}

wait_ready() {
    local name=$1 endpoint=$2 seconds=$3 logfile=$4
    local deadline=$((SECONDS + seconds))
    until ready "$endpoint"; do
        if (( SECONDS >= deadline )); then
            log "$name did not become ready at :$endpoint. See $logfile" >&2
            return 1
        fi
        sleep 2
    done
    log "$name ready at :$endpoint"
}

start_service() {
    local name=$1 endpoint=$2 seconds=$3 logfile=$4 process=$5
    shift 5
    if ! ready "$endpoint" && ! pgrep -f -- "$process" >/dev/null; then
        log "Starting $name"
        setsid nohup "$@" >>"$logfile" 2>&1 </dev/null 9>&- &
    fi
    wait_ready "$name" "$endpoint" "$seconds" "$logfile"
}

if ! ready 8017/v1/models || ! ready 8010/v1/models; then
    deadline=$((SECONDS + 120))
    until nvidia-smi -L >/dev/null 2>&1; do
        if (( SECONDS >= deadline )); then
            log 'GPU is unavailable. Start the AutoDL instance with GPU access.' >&2
            exit 1
        fi
        sleep 2
    done
fi

start_service PaddleOCR 8017/v1/models 180 "$logs/paddle_8017.log" \
    '^.*[ /]vllm serve .*--port 8017([[:space:]]|$)' /root/dsh/serve_paddle.sh 8017 0

if ! ready 8010/v1/models && \
    ! pgrep -f 'vllm\.entrypoints\.openai\.api_server.*--port 8010([[:space:]]|$)' >/dev/null; then
    log 'Starting Qwen 35B'
    /root/dsh/docmodel.sh use 35b 9>&-
fi
wait_ready Qwen 8010/v1/models 300 "$logs/qwen35b.log"

start_service DocumentAgent 8791/openapi.json 90 "$logs/docagent.log" \
    '^/root/dsh/venv/bin/python -m document_agent([[:space:]]|$)' \
    /bin/bash /root/dsh/run_document_agent.sh

start_service DocUI 6008/ 60 "$logs/docui-v2.log" \
    '^/root/dsh/venv/bin/python server\.py$' /root/dsh/run_docui_v2.sh

wait_ready 'DocUI model API' 6008/api/models 30 "$logs/docui-v2.log"
log 'DocAgent startup complete'
