#!/usr/bin/env python3
"""Turn a Chinese question into the English terms an English paper would print.

Why this exists: the glossary in ``hybrid.py`` covers the vocabulary we thought
of, and that is exactly its limit. "跨域场景下模型的适应性怎么评估" missed because
no glossary entry mapped 适应性 to adaptation / generalization, while the paper
prints neither phrase. A local LLM can answer the narrower question -- which
English words would this paper use here -- and does it without a network.

Design choices:
- deterministic (temperature 0) and cached by (model, question) on disk, so an
  interactive pack costs one call per new question, not per run.
- returns terms only, never prose: the caller ORs them into BM25 and appends
  them to the dense query, which keeps ranking under our control.
- an unavailable service is not an error. The caller falls back to the
  glossary, so an offline machine still gets hybrid retrieval, just weaker.
"""
from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_URL = "http://127.0.0.1:8006/v1"
DEFAULT_KEY = "REPLACE_MODEL_KEY"
DEFAULT_MODEL = "Qwen3.5-35B-A3B-INT8"
CACHE_NAME = "query_rewrite.json"

PROMPT = """You help a Chinese reader search English research papers on
multi-object tracking. Convert the question into English search terms.

Rules:
- Output ONLY a single line of space-separated English terms, 4-12 terms.
- Use vocabulary a paper would actually print (e.g. occlusion, association,
  domain shift, ablation, HOTA, Kalman filter), not a literal translation.
- Keep dataset and metric names verbatim (MOT17, MOT20, DanceTrack, KITTI,
  HOTA, MOTA, IDF1).
- Do not explain, do not add punctuation, do not answer the question.

Question: {question}
Terms:"""


def needs_rewrite(question: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", question))


def cache_path(corpus: Path) -> Path:
    return corpus / "indexes" / CACHE_NAME


def _key(model: str, question: str) -> str:
    return hashlib.sha1(f"{model}\x00{question}".encode()).hexdigest()


def _load(corpus: Path) -> dict:
    path = cache_path(corpus)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError:
        return {}


def _save(corpus: Path, data: dict) -> None:
    path = cache_path(corpus)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1))


def _ask(question: str, url: str, key: str, model: str, timeout: float) -> str:
    request = urllib.request.Request(
        f"{url.rstrip('/')}/chat/completions",
        data=json.dumps({
            "model": model,
            "messages": [{"role": "user", "content": PROMPT.format(question=question)}],
            "max_tokens": 96,
            "temperature": 0,
            "chat_template_kwargs": {"enable_thinking": False},
        }).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.load(response)
    message = payload["choices"][0]["message"]
    # The reasoning parser fills `reasoning` and may leave `content` null.
    return (message.get("content") or message.get("reasoning") or "").strip()


def rewrite(question: str, corpus: Path, url: str = DEFAULT_URL, key: str = DEFAULT_KEY,
            model: str = DEFAULT_MODEL, timeout: float = 20.0) -> list[str]:
    """English terms for a Chinese question; [] when the service is unavailable."""
    if not needs_rewrite(question):
        return []
    data = _load(corpus)
    entry = data.get(_key(model, question))
    if isinstance(entry, dict) and entry.get("terms"):
        return list(entry["terms"])
    try:
        raw = _ask(question, url, key, model, timeout)
    except (urllib.error.URLError, TimeoutError, OSError, KeyError, json.JSONDecodeError):
        return []
    terms = re.findall(r"[A-Za-z][A-Za-z0-9.\-]*|\d+(?:\.\d+)?", raw)
    terms = list(dict.fromkeys(t for t in terms if len(t) > 1))[:16]
    if not terms:
        return []
    data[_key(model, question)] = {"question": question, "terms": terms}
    _save(corpus, data)
    return terms
