#!/usr/bin/env bash
# dsh Web UI：AutoDL 端口映射代理连接容器回环，故映射目标为 127.0.0.1:6006。
# 网关转发 Host 时不带 :8443，而浏览器 Origin 是 https://<公网域名>:8443，
# 会被 /api 信任栅栏的同源判定 403（页面可开、WS 重连、RPC 403）。
# 因此 6006 由 host-rewrite-proxy 承接（把 Host 还原为 <域名>:8443），
# dsh web 本体监听 16007。
set -euo pipefail
source /root/dsh/env.sh
: "${DSH_WEB_PORT:=16007}"
: "${DSH_WEB_HOST:=127.0.0.1}"
# AutoDL 公网映射域名（https 在网关终结，转发进来的 Host 被剥掉 :8443）
: "${DSH_PUBLIC_HOST:=u114338-lggpixnr6uqwvdtyb5unknfbueiuepzu-85uh-429f3057.weste.seetacloud.com}"
cd "${DSH_WORKSPACE:-/root/dsh/workspace}"
exec dsh web --no-open --port "$DSH_WEB_PORT" --host "$DSH_WEB_HOST" \
  --public-url "https://${DSH_PUBLIC_HOST}:8443/" \
  --trusted-host "${DSH_WEB_HOST}:${DSH_WEB_PORT}" \
  --trusted-host "${DSH_PUBLIC_HOST}:8443" \
  --trusted-host "${DSH_PUBLIC_HOST}" "$@"