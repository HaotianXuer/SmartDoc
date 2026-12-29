"""多轮会话：只有产品化交互（MCP/persona）使用；批处理评测直接调 Pipeline。"""
from __future__ import annotations

from dataclasses import dataclass, field

from .compaction import Message
from .pipeline import Pipeline


@dataclass
class Session:
    pipeline: Pipeline
    session_id: str = "s1"
    history: list[Message] = field(default_factory=list)
    compactions: list[dict] = field(default_factory=list)
    turns: int = 0

    def ask(self, question: str, **kwargs) -> dict:
        self.turns += 1
        result = self.pipeline.ask(question, history=self.history, **kwargs)
        self.history = [Message(m["role"], m["content"], m.get("meta") or {})
                        for m in result["messages"]]
        if result["compaction"].get("triggered"):
            self.compactions.append(result["compaction"])
        result["turn"] = self.turns
        result["history_messages"] = len(self.history)
        return result