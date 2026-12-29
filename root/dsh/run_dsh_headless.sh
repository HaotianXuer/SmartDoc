#!/usr/bin/env bash
set -euo pipefail
source /root/dsh/env.sh
cd /root/dsh/workspace
exec dsh --profile headless "$@"
