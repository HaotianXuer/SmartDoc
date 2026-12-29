#!/usr/bin/env bash
# 6006 前端：把网关剥掉的 :8443 端口补回 Host 头（DSH /api 同源判定需要），转发到 16007。
# 同时提供 /docui/（文档智能体前端静态页）与 /docapi/（转发 8791 并注入工作区 Bearer）。
set -euo pipefail
if [ -r /root/dsh/docagent.env ]; then
  set -a
  # shellcheck disable=SC1091
  . /root/dsh/docagent.env
  set +a
fi
exec /root/node/bin/node /root/dsh/host-rewrite-proxy.mjs