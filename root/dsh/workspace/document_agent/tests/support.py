from __future__ import annotations

import asyncio
import base64
import json
import re
from pathlib import Path

from document_agent.model import Completion, encode

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l6sAAAAASUVORK5CYII="
)


class ExactBytes:
    """Exact encoding for the deterministic backend used in program tests."""
    version = "test-utf8-v1"

    @staticmethod
    def text(text):
        return len(text.encode("utf-8"))

    @staticmethod
    def chat(messages):
        return len(encode(messages).encode("utf-8"))


class ScriptedBackend:
    def __init__(self, callback=None, limit=100000, delay=0):
        self.callback = callback
        self.max_context = limit
        self.delay = delay
        self.calls = []
        self.active = 0
        self.peak = 0

    async def limit(self):
        return self.max_context

    async def count(self, messages):
        return ExactBytes.chat(messages)

    async def complete(self, messages, max_tokens):
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            body = messages[-1]["content"]
            payload = json.loads(body if isinstance(body, str) else body[0]["text"])
            instruction = messages[0]["content"]
            self.calls.append((instruction, payload))
            response = self.callback(instruction, payload) if self.callback else None
            if response is None:
                response = scripted(instruction, payload)
            return Completion(response, {"prompt_tokens": ExactBytes.chat(messages), "completion_tokens": 1}, self.delay)
        finally:
            self.active -= 1


def scripted(instruction, payload):
    if instruction.startswith(("Independently review", "Independently test")):
        return {"checks": [{"evidence_id": item["evidence_id"], "supported": True} for item in payload["candidates"]]}
    if instruction.startswith("Check the scoped"):
        return {"requested_reads": []}
    if instruction.startswith("Propose comparison"):
        return {"dimensions": ["conditions"]}
    if instruction.startswith("Answer the user"):
        return {"statements": [{"text": item["claim"], "type": "observed_fact",
                                "evidence_ids": [item["evidence_id"]]} for item in payload["evidence"]],
                "insufficient": False, "uncertainty": []}
    question = payload["query"].casefold()
    targets = set(re.findall(r"\[case:([\w-]+)\]", question))
    findings = []
    for block in payload["originals"]:
        for match in re.finditer(r"\[fact:([\w-]+)\] ([^\n]+)", block["text"]):
            if match[1] in targets or (payload.get("reference_evidence") and match[1] == "limit"):
                findings.append({
                    "claim": match[2], "type": "observed_fact", "dimension": "conditions",
                    "source_spans": [{"block_id": block["block_id"], "quote": match[2]}],
                    "unresolved_references": ["8 Deployment"] if "read section 8" in match[2] else [],
                })
    asset = payload.get("visual_asset")
    if asset and "visual" in targets:
        findings.append({"claim": "The display reads 45 V.", "type": "visual_observation",
                         "source_spans": [{"block_id": asset["block_id"], "asset_id": asset["asset_id"],
                                           "observation": "The display reads 45 V."}]})
    return {"findings": findings, "requested_reads": [], "continuation": False,
            "no_findings_reason": None if findings else "The supplied original spans did not contain responsive evidence."}


class FixtureParser:
    """Produces the verified PaperWeave file shape from versioned test fixtures."""

    def __init__(self, docs):
        self.docs = docs
        self.calls = 0

    def parse(self, path, temp):
        name = path.read_text()
        document = self.docs[name]
        self.calls += 1
        target = temp / "papers" / "doc"
        target.mkdir(parents=True)
        raw = [{
            "block_id": f"b{i + 1}", "page_index": b.get("page_index", 0),
            "type": b.get("type", "text"), "text": b.get("text", ""),
            **{k: v for k, v in b.items() if k not in ("text", "page_index", "type")},
        } for i, b in enumerate(document["blocks"])]
        (target / "blocks.jsonl").write_text("".join(json.dumps(b, ensure_ascii=False) + "\n" for b in raw))
        meta = {"title": document.get("title", name), "block_count": len(raw), "parser": {"version": "fixture-v1"}}
        (target / "document.json").write_text(json.dumps(meta))
        quality = {"status": "accepted", "page_count": document.get("pages", 1)}
        (target / "quality.json").write_text(json.dumps(quality))
        for item in raw:
            if relative := item.get("asset_path"):
                if Path(relative).is_absolute() or ".." in Path(relative).parts:
                    continue
                file = target / relative
                file.parent.mkdir(exist_ok=True, parents=True)
                file.write_bytes(PNG)
        return target, temp


def text(text, **attrs):
    return {"text": text, **attrs}


def title(text):
    return {"text": text, "type": "text", "heading_level": 2}


def fill(n=850):
    return "Routine status phrase. " * n
