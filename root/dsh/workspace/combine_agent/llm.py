"""可选的 OpenAI 兼容 LLM 阅读/复核。没有配置时整条链路使用确定性基线。

环境变量：
  COMBINE_LLM_BASE_URL   例如 http://127.0.0.1:8000/v1
  COMBINE_LLM_MODEL      服务端模型名
  COMBINE_LLM_API_KEY    密钥（默认环境变量名；绝不打印）
"""
from __future__ import annotations

import json
import os
import re
import time

READ_PROMPT = """You are a careful document reader. Answer only from the SOURCE.
Return JSON: {"items":[{"claim":"one factual sentence","quote":"exact substring of SOURCE"}]}
Rules: quote must be copied verbatim from SOURCE; no outside knowledge; max 6 items;
skip navigation boilerplate and references. If the source cannot answer, return {"items":[]}.

QUESTION: {question}

SOURCE:
{source}
"""

VERIFY_PROMPT = """Check whether each CLAIM is fully supported by its QUOTE.
Return JSON: {"verdicts":[{"id":"...","verdict":"supported|refuted|uncertain","reason":"..."}]}
A claim with a derived number (difference/sum) is supported only if the arithmetic is correct
and the operands appear in the quote.

ITEMS:
{items}
"""


class LLMUnavailable(RuntimeError):
    pass


def api_key(cfg) -> str:
    """只从环境或配置取密钥；绝不回显。本地 Qwen 的脚本默认值是 local-dev-key。"""
    return os.environ.get(cfg.llm_key_env) or getattr(cfg, "llm_key_default", "")


def available(cfg) -> bool:
    return bool(cfg.llm_base_url and cfg.llm_model and api_key(cfg))


def chat_detail(cfg, messages: list[dict], max_tokens: int = 800,
                temperature: float = 0.0) -> dict:
    """返回 content/usage/ms/model；调用方负责把 prompt 与 response 记入 trace。"""
    if not available(cfg):
        raise LLMUnavailable(
            f"set {cfg.llm_key_env}, COMBINE_LLM_BASE_URL, COMBINE_LLM_MODEL")
    import httpx

    key = api_key(cfg)
    t0 = time.perf_counter()
    resp = httpx.post(
        cfg.llm_base_url.rstrip("/") + "/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": cfg.llm_model, "messages": messages,
              "temperature": temperature, "max_tokens": max_tokens,
              # Qwen3.5 默认开思考，思考占满 max_tokens 时 content 为 null；
              # 这条链路只要结构化结果，统一关掉 thinking。
              "chat_template_kwargs": {"enable_thinking": False}},
        timeout=180.0)
    resp.raise_for_status()
    data = resp.json()
    message = (data.get("choices") or [{}])[0].get("message") or {}
    content = message.get("content")
    if content is None or not str(content).strip():
        # 少数部署把内容放在 reasoning_content；宁可读到再解析，也不让
        # `.strip()` 在 None 上崩掉整条链路。
        content = message.get("reasoning_content") or ""
    content = str(content)
    return {"content": content, "usage": data.get("usage") or {},
            "model": data.get("model") or cfg.llm_model,
            "ms": round((time.perf_counter() - t0) * 1000, 2)}


def chat(cfg, messages: list[dict], max_tokens: int = 800,
         temperature: float = 0.0) -> str:
    return chat_detail(cfg, messages, max_tokens, temperature)["content"]


def _json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        return {}
    try:
        # raw_decode stops at the first complete object, so a duplicated
        # trailing "}" or trailing prose does not invalidate the payload.
        obj, _ = json.JSONDecoder().raw_decode(text[start:])
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        pass
    # 宽松兜底：模型常在 JSON 字符串里输出未转义的 LaTeX 反斜杠
    # （\leq、\frac、\mathrm…），严格 JSON 解析会因此失败。
    fixed = re.sub(r'(?<!\\)\\(?!["\\/bfnrt]|u[0-9a-fA-F]{4})', r'\\\\',
                   text[start:end + 1])
    try:
        return json.loads(fixed)
    except json.JSONDecodeError:
        return {}


def read(cfg, question: str, source: str) -> list[dict]:
    content = chat(cfg, [{"role": "user", "content": READ_PROMPT.format(
        question=question, source=source)}])
    return _json(content).get("items") or []


def verify(cfg, items: list[dict]) -> list[dict]:
    payload = json.dumps(items, ensure_ascii=False)
    content = chat(cfg, [{"role": "user", "content": VERIFY_PROMPT.format(items=payload)}])
    return _json(content).get("verdicts") or []