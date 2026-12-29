#!/bin/bash
set -euo pipefail
mkdir -p /root/logs
/usr/bin/setsid /usr/bin/nohup /root/dsh/start_docagent.sh \
    >>/root/logs/docagent-startup.log 2>&1 </dev/null &
