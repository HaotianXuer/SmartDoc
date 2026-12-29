#!/usr/bin/env bash
set -euo pipefail
export PATH=/root/node/bin:$PATH
npm config set registry https://registry.npmmirror.com --location=global
npm config set fund false --location=global
npm config set audit false --location=global
npm i -g @deepseek-ai/dsh@0.2.2-rc.1
/root/node/bin/npx --no-install dsh --version 2>/dev/null || dsh --version || true
echo NPM_DSH_OK
