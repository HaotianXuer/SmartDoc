"""Strict token accounting and one injectable inference backend."""
from __future__ import annotations

import hashlib
import json
import os
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import httpx


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def fingerprint(*values):
    return hashlib.sha256(encode(values).encode()).hexdigest()


class ModelError(RuntimeError):
    pass


class CapacityError(ModelError):
    pass


class InvalidOutput(ModelError):
    pass


class Tokenizer(Protocol):
    version: str
    def text(self, text: str) -> int: ...
    def chat(self, messages: list[dict]) -> int: ...


class LocalTokenizer:
    def __init__(self, path: Path, template_kwargs: dict):
        from transformers import AutoTokenizer

        self.tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
        files = sorted(path.glob("tokenizer*")) + sorted(path.glob("chat_template*"))
        self.version = f"{path.name}:{fingerprint([(p.name, hashlib.sha256(p.read_bytes()).hexdigest()) for p in files if p.is_file()], template_kwargs)}"
        self.template_kwargs = template_kwargs

    def text(self, text):
        return len(self.tokenizer.encode(text, add_special_tokens=False))

    def chat(self, messages):
        ids = self.tokenizer.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True, return_dict=True,
            **self.template_kwargs,
        )
        return len(ids["input_ids"])


@dataclass
class Settings:
    data_dir: Path
    tokenizer_path: Path
    endpoint: str
    model_id: str
    model_context: int
    target_context: int = 262144
    framework_context: int = 262144
    effective_context: int = 8192
    output_tokens: int = 2048
    safety_tokens: int = 128
    max_concurrent_workers: int = 1
    max_inflight_tokens: int | None = None
    max_retries: int = 2
    max_repair_rounds: int = 2
    max_repair_jobs: int = 24
    max_task_requests: int = 4096
    request_timeout: float = 180
    stream: bool = True
    vision: bool = False
    model_revision: str = ""
    cache_evidence: bool = False
    api_key_env: str = "DOCUMENT_MODEL_API_KEY"
    template_kwargs: dict = field(default_factory=lambda: {"enable_thinking": False})
    paperweave: str = "paperweave"
    mineru: str = ""
    parser_device: str = "cpu"
    parser_timeout: float = 1800
    max_upload_bytes: int = 256 * 1024 * 1024
    parser_visible_devices: str | None = None
    parser_library_path: str | None = None

    @classmethod
    def load(cls, path: Path):
        with path.open("rb") as file:
            raw = tomllib.load(file)
        config = {k: v for table in raw.values() for k, v in table.items()}
        for key in ("data_dir", "tokenizer_path"):
            config[key] = (path.parent / os.path.expandvars(config[key])).resolve()
        for key in ("endpoint", "model_id", "paperweave", "mineru", "parser_library_path"):
            if key in config:
                config[key] = os.path.expandvars(config[key])
        model_config = config["tokenizer_path"] / "config.json"
        if model_config.is_file():
            metadata = json.loads(model_config.read_text())
            position_limit = (metadata.get("text_config") or {}).get("max_position_embeddings") or metadata.get("max_position_embeddings")
            if type(position_limit) is int and position_limit > 0:
                config["model_context"] = min(config["model_context"], position_limit)
        return cls(**config)

    def __post_init__(self):
        limits = (self.model_context, self.target_context, self.framework_context, self.effective_context)
        if min(limits) <= self.output_tokens + self.safety_tokens or self.output_tokens < 1 or self.safety_tokens < 0:
            raise ValueError("context must exceed output reservation and safety margin")
        if min(self.max_concurrent_workers, self.max_task_requests, self.max_upload_bytes, self.max_repair_jobs) < 1:
            raise ValueError("worker, request, and upload limits must be positive")
        if self.max_concurrent_workers > 1 and self.max_inflight_tokens is None:
            raise ValueError("parallel inference requires a configured max_inflight_tokens")
        if self.max_inflight_tokens is not None and self.max_inflight_tokens <= self.output_tokens + self.safety_tokens:
            raise ValueError("inflight budget must exceed output reservation and safety margin")
        if min(self.max_retries, self.max_repair_rounds) < 0 or min(self.request_timeout, self.parser_timeout) <= 0:
            raise ValueError("invalid retry or timeout limit")
        if self.cache_evidence and not self.model_revision:
            raise ValueError("evidence caching requires a pinned model revision and quantization identity")


@dataclass(frozen=True)
class Completion:
    value: dict
    usage: dict
    seconds: float
    ttft: float | None = None


class Backend(Protocol):
    async def limit(self) -> int: ...
    async def count(self, messages: list[dict]) -> int: ...
    async def complete(self, messages: list[dict], max_tokens: int) -> Completion: ...


class VLLMBackend:
    def __init__(self, settings: Settings):
        self.settings = settings
        base = settings.endpoint.rstrip("/").removesuffix("/v1")
        key = os.environ.get(settings.api_key_env)
        self.http = httpx.AsyncClient(
            base_url=base, timeout=settings.request_timeout, trust_env=False,
            headers={"Authorization": f"Bearer {key}"} if key else {},
        )
        self._limit = None

    async def close(self):
        await self.http.aclose()

    async def request(self, method, path, **kwargs):
        try:
            response = await self.http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise ModelError(type(exc).__name__) from None
        self.check_response(response, path)
        try:
            return response.json()
        except ValueError:
            raise ModelError(f"invalid response from {path}") from None

    @staticmethod
    def check_response(response, path):
        if not response.is_success:
            detail = response.text.lower()
            overloaded = any(term in detail for term in ("out of memory", "outofmemory", "kv cache",
                "context length", "context window", "maximum model length", "input length", "too many tokens", "at most"))
            error = CapacityError if overloaded or response.status_code == 429 else ModelError
            raise error(f"inference endpoint {path} returned HTTP {response.status_code}")

    async def limit(self):
        if self._limit is None:
            payload = await self.request("GET", "/v1/models")
            entry = next((item for item in payload["data"] if item["id"] == self.settings.model_id), None)
            if not entry:
                raise ModelError("configured model is absent from /v1/models")
            self._limit = int(entry.get("max_model_len") or 0)
            if self._limit <= 0:
                raise ModelError("service did not report max_model_len")
        return self._limit

    async def probe(self):
        payload = await self.request("GET", "/v1/models")
        entry = next((item for item in payload["data"] if item["id"] == self.settings.model_id), None)
        if not entry:
            raise ModelError("configured model is absent from /v1/models")
        return int(entry.get("max_model_len") or 0)

    def body(self, messages):
        return {"model": self.settings.model_id, "messages": messages,
                "chat_template_kwargs": self.settings.template_kwargs}

    async def count(self, messages):
        payload = await self.request("POST", "/tokenize", json=self.body(messages))
        count = payload.get("count")
        if type(count) is not int or count < 1:
            raise ModelError("token endpoint did not report an exact prompt count")
        return count

    async def complete(self, messages, max_tokens):
        started = time.monotonic()
        body = {**self.body(messages), "max_tokens": max_tokens, "temperature": 0,
                "response_format": {"type": "json_object"}}
        try:
            ttft = None
            if self.settings.stream:
                content, finish, usage, ttft = await self.stream_completion(body, started)
            else:
                payload = await self.request("POST", "/v1/chat/completions", json=body)
                choice = payload["choices"][0]
                content, finish, usage = choice["message"]["content"], choice["finish_reason"], payload.get("usage")
            if finish == "length":
                raise CapacityError("model output was truncated")
            if finish != "stop":
                raise InvalidOutput("model did not complete normally")
            result = json.loads(content)
            if not isinstance(result, dict):
                raise ValueError
        except (KeyError, IndexError, TypeError, ValueError):
            raise InvalidOutput("expected a JSON object") from None
        return Completion(result, usage or {}, time.monotonic() - started, ttft)

    async def stream_completion(self, body, started):
        path = "/v1/chat/completions"
        body = {**body, "stream": True, "stream_options": {"include_usage": True}}
        content, finish, usage, ttft = [], None, None, None
        try:
            async with self.http.stream("POST", path, json=body) as response:
                if not response.is_success:
                    await response.aread()
                    self.check_response(response, path)
                async for line in response.aiter_lines():
                    if line == "data: [DONE]":
                        break
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line[6:])
                    if event.get("error"):
                        raise ModelError("stream reported an inference error")
                    usage = event.get("usage") or usage
                    for choice in event.get("choices") or []:
                        if piece := (choice.get("delta") or {}).get("content"):
                            if ttft is None:
                                ttft = time.monotonic() - started
                            content.append(piece)
                        finish = choice.get("finish_reason") or finish
        except httpx.HTTPError as exc:
            raise ModelError(type(exc).__name__) from None
        return "".join(content), finish, usage, ttft
