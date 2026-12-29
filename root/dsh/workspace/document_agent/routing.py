"""Profile-based model routing on top of the existing VLLMBackend.

Profiles are declared by DOCUMENT_MODEL_ROUTES (JSON), for example
{"small": {"endpoint": "http://127.0.0.1:8012/v1", "model_id": "qwen3.5-4b",
           "api_key_env": "DOCUMENT_MODEL_API_KEY"}}.
Token accounting always uses the primary backend; profiles are expected to share
the primary tokenizer family (Qwen3.x).  Callers opt in through
WorkerPool.call(..., profile="small"); absent an opt-in, behaviour is unchanged.
"""
from __future__ import annotations

from dataclasses import replace

from .model import VLLMBackend


class RoutingBackend:
    def __init__(self, primary, routes):
        self.primary = primary
        self.profiles = {name: VLLMBackend(replace(primary.settings, **config))
                         for name, config in routes.items()}

    async def close(self):
        for backend in self.profiles.values():
            await backend.close()
        await self.primary.close()

    async def limit(self):
        return await self.primary.limit()

    async def probe(self):
        return await self.primary.probe()

    async def count(self, messages):
        return await self.primary.count(messages)

    async def complete(self, messages, max_tokens):
        return await self.primary.complete(messages, max_tokens)

    async def complete_as(self, profile, messages, max_tokens):
        backend = self.profiles.get(profile) or self.primary
        return await backend.complete(messages, max_tokens)

    def describe(self):
        return {"primary": self.primary.settings.model_id,
                "profiles": {name: backend.settings.model_id
                             for name, backend in self.profiles.items()}}