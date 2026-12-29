"""Exa 公共搜索 MCP（无 key）的最小 streamable-HTTP 客户端。

只发送问题关键词；不发送文档原文。用于 agent 循环的 web_search 工具，
以及 docui-v2 非 agent 路径的“联网补充”。
"""
from __future__ import annotations

import json
import os
import urllib.request

URL = os.environ.get("EXA_MCP_URL", "https://mcp.exa.ai/mcp?tools=web_search_exa")
HDRS = {"Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "User-Agent": "docui-v2/1.0"}


def _post(body: dict, session: str | None = None, timeout: float = 30.0):
    h = dict(HDRS)
    if session:
        h["Mcp-Session-Id"] = session
    req = urllib.request.Request(URL, data=json.dumps(body).encode(),
                                 headers=h, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
        sid = r.headers.get("Mcp-Session-Id")
    payload = None
    for line in raw.splitlines():
        if line.startswith("data:"):
            try:
                payload = json.loads(line[5:].strip())
            except Exception:
                pass
    if payload is None and raw.strip():
        try:
            payload = json.loads(raw)
        except Exception:
            payload = None
    return payload, sid


def search(query: str, n: int = 3, timeout: float = 30.0) -> str | None:
    """返回 Exa 的文本结果；失败返回 None（调用方自行决定是否降级）。"""
    if not (query or "").strip():
        return None
    init, sid = _post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                       "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                                  "clientInfo": {"name": "docui-v2", "version": "1"}}},
                      timeout=timeout)
    if not init:
        return None
    _post({"jsonrpc": "2.0", "method": "notifications/initialized"}, session=sid, timeout=timeout)
    res, _ = _post({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                    "params": {"name": "web_search_exa",
                               "arguments": {"query": query[:300], "numResults": n}}},
                   session=sid, timeout=timeout)
    result = (res or {}).get("result") or {}
    if (res or {}).get("error") or result.get("isError"):
        return None
    texts = [c.get("text") for c in result.get("content") or [] if c.get("type") == "text"]
    out = "\n\n".join(t for t in texts if t).strip()
    return out or None