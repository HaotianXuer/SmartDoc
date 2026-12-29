"""SmartDoc 式上下文压缩（compaction）。

参数与交接文档一致：
  context 32768, thresholdRatio 0.7 → 22937, headroom 4096,
  summary max 3072, retain 2048。
触发：步骤前压力、溢出、/compact、模型切换。保留尾部；工具调用对不拆散；
头部压成四段检查点（任务与约束 / 来源与证据账本 / 决策与冲突 / 执行状态）。
没有 LLM 时用确定性摘要（逐条列证据），不伪造模型总结。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Callable

from .corpus import tokens

CHECKPOINT_PREFIX = "[上下文检查点 · SmartDoc compaction]"


@dataclass
class Message:
    role: str
    content: str
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"role": self.role, "content": self.content, "meta": self.meta}

    @property
    def tokens(self) -> int:
        return tokens(self.content)


@dataclass
class CompactionReport:
    reason: str
    triggered: bool
    tokens_before: int
    tokens_after: int
    dropped_messages: int
    retained_messages: int
    summary_tokens: int
    mode: str
    checkpoint: str
    beneficial: bool = True

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def _clip(text: str, limit: int) -> str:
    if tokens(text) <= limit:
        return text
    # 按字符近似裁剪，再留一点余量
    ratio = limit / max(1, tokens(text))
    return text[: max(1, int(len(text) * ratio))].rstrip() + " …"


def deterministic_checkpoint(head: list[Message], limit: int) -> str:
    task, constraints = "", []
    ledger: list[str] = []
    decisions: list[str] = []
    state = ""
    for m in head:
        meta = m.meta or {}
        if meta.get("task"):
            task = str(meta["task"])
        constraints.extend(meta.get("constraints") or [])
        if meta.get("evidence"):
            for ev in meta["evidence"]:
                ledger.append(
                    f"- {ev.get('evidence_id', '?')} | {ev.get('doc_id', '')} "
                    f"p{ev.get('page', '?')} {ev.get('block_id', '')} | "
                    f"{str(ev.get('claim', ''))[:220]} | 验证={ev.get('verification_status', '')}")
        if meta.get("decision"):
            decisions.append(f"- {meta['decision']}")
        if meta.get("state"):
            state = str(meta["state"])

    parts = [
        "## 1. 任务与约束",
        f"- 任务：{task or '（见尾部保留的最近轮次）'}",
    ]
    parts += [f"- 约束：{c}" for c in dict.fromkeys(constraints)]
    parts.append("## 2. 来源与证据账本")
    parts += ledger[-40:] or ["- （无已验证证据）"]
    parts.append("## 3. 决策与冲突")
    parts += decisions[-20:] or ["- （无记录）"]
    parts.append("## 4. 执行状态")
    parts.append(f"- {state or '（见尾部）'}")
    parts.append("注：确定性检查点只重排原文与已记录事实，不做语义改写；"
                 "被压缩的原文不再可逐字回溯。")
    return _clip("\n".join(parts), limit)


class Compactor:
    def __init__(self, cfg):
        self.cfg = cfg

    def pressure(self, history: list[Message]) -> int:
        return sum(m.tokens for m in history)

    def should_compact(self, used: int, overflow: bool = False) -> bool:
        if overflow:
            return True
        return used >= self.cfg.compact_threshold and used + self.cfg.compact_headroom > self.cfg.context_window

    def compact(self, history: list[Message], reason: str = "pressure",
                summarize_fn: Callable[[list[Message], int], str] | None = None,
                force: bool = False) -> tuple[list[Message], CompactionReport]:
        before = self.pressure(history)
        if not force and not self.should_compact(before, overflow=(reason == "overflow")):
            return history, CompactionReport(reason, False, before, before, 0,
                                             len(history), 0, "none", "")

        # 尾部：保留最近的消息直到 retain 预算
        tail: list[Message] = []
        used = 0
        split = len(history)
        for i in range(len(history) - 1, -1, -1):
            t = history[i].tokens
            if tail and used + t > self.cfg.retain_tokens:
                break
            tail.insert(0, history[i])
            used += t
            split = i

        # 不拆散工具调用对：若切分点落在 tool 消息或带 tool_calls 的助手消息上，向前扩
        while split > 0 and (history[split].meta.get("tool_call_id")
                             or history[split - 1].meta.get("tool_calls")):
            split -= 1
            tail.insert(0, history[split])
            used += history[split].tokens

        head = history[:split]
        mode = "llm" if summarize_fn else "deterministic"
        if summarize_fn:
            summary = summarize_fn(head, self.cfg.summary_max)
        else:
            summary = deterministic_checkpoint(head, self.cfg.summary_max)
        summary = _clip(summary, self.cfg.summary_max)

        checkpoint_msg = Message(
            "system",
            CHECKPOINT_PREFIX + "\n" + summary,
            meta={"compaction_checkpoint": True, "reason": reason,
                  "dropped": len(head), "mode": mode})
        new = [checkpoint_msg] + tail
        after = self.pressure(new)
        report = CompactionReport(reason, True, before, after, len(head), len(tail),
                                  tokens(summary), mode, summary,
                                  beneficial=after < before)
        return new, report