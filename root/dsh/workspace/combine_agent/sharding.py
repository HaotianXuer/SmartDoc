"""分片：章节优先、按 token 预算切块，并用覆盖断言兜底。

与 document_agent 的 ShardPlanner 一样，切片是“块 + 字符区间”，所以长块
可以在句子边界拆开而不丢内容；`assert_coverage` 拒绝空洞、重叠与漏块。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .corpus import Block, Document, tokens

SENT_SPLIT = re.compile(r"(?<=[。！？.!?])\s+|(?<=[。！？])")


class CoverageError(ValueError):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("; ".join(problems[:6]))


@dataclass
class Span:
    block_id: str
    start: int
    end: int

    def as_list(self) -> list:
        return [self.block_id, self.start, self.end]


@dataclass
class Shard:
    shard_id: str
    document_id: str
    section_ids: list[str]
    core_spans: list[Span]
    overlap_spans: list[Span] = field(default_factory=list)
    tokens: int = 0
    overlap_tokens: int = 0
    kind: str = "core"

    @property
    def block_ids(self) -> list[str]:
        return list(dict.fromkeys(s.block_id for s in self.core_spans))

    def render(self, doc: Document) -> str:
        parts = []
        last = None
        for sp in self.core_spans:
            b = doc.block(sp.block_id)
            if b.block_id != last:
                head = f"\n\n## [{b.section_id}] page {b.page_index} · {b.type}\n"
                parts.append(head)
                last = b.block_id
            parts.append(b.text[sp.start:sp.end])
        return "".join(parts).strip()

    def to_dict(self) -> dict:
        return {
            "shard_id": self.shard_id, "document_id": self.document_id,
            "section_ids": self.section_ids,
            "core_spans": [s.as_list() for s in self.core_spans],
            "overlap_spans": [s.as_list() for s in self.overlap_spans],
            "tokens": self.tokens, "overlap_tokens": self.overlap_tokens,
            "kind": self.kind,
        }


def _sentence_spans(text: str) -> list[tuple[int, int]]:
    """切成互不重叠、首尾相接的句子区间：分隔符归前一片，绝不丢字符。

    `SENT_SPLIT.split` 会吞掉句间空白，按片段长度累加偏移会让长块尾部出现
    空洞（`assert_coverage` 的 `gap at end`）；这里用 match 偏移保证覆盖完整。
    """
    pieces: list[tuple[int, int]] = []
    pos = 0
    for m in SENT_SPLIT.finditer(text):
        end = m.end()
        if end > pos:
            pieces.append((pos, end))
            pos = end
    if pos < len(text):
        pieces.append((pos, len(text)))
    return pieces


def _chunk_text(text: str, limit_tokens: int) -> list[tuple[int, int]]:
    if tokens(text) <= limit_tokens:
        return [(0, len(text))]
    spans: list[tuple[int, int]] = []
    start = end = -1
    cur_tokens = 0
    for a, z in _sentence_spans(text):
        piece_tokens = tokens(text[a:z])
        if start >= 0 and cur_tokens + piece_tokens > limit_tokens:
            spans.append((start, end))
            start, end, cur_tokens = a, z, piece_tokens
        elif start < 0:
            start, end, cur_tokens = a, z, piece_tokens
        else:
            end = z
            cur_tokens += piece_tokens
    if start >= 0:
        spans.append((start, end))
    # 单句超预算时硬切
    out = []
    for a, b in spans:
        if tokens(text[a:b]) <= limit_tokens:
            out.append((a, b))
            continue
        step = max(1, int(len(text[a:b]) * limit_tokens / max(1, tokens(text[a:b]))))
        for s in range(a, b, step):
            out.append((s, min(b, s + step)))
    return out


def _ordered_blocks(doc: Document, section_ids: set[str] | None,
                    include_references: bool = False) -> list[Block]:
    return [b for b in doc.blocks
            if b.searchable
            and (section_ids is None or b.section_id in section_ids)
            and (include_references or b.section_path[:1] != ("References",))]


def plan_shards(doc: Document, cfg, section_ids: set[str] | None = None,
                include_references: bool = False) -> dict:
    """section_ids=None 表示全读；否则只读候选章节。"""
    blocks = _ordered_blocks(doc, section_ids, include_references)
    if not blocks:
        raise CoverageError(["selected region has no searchable blocks"])

    # 按章节分组；相邻章节装进同一分片直到预算
    groups: list[list[Block]] = []
    cur: list[Block] = []
    cur_tokens = 0
    for b in blocks:
        bt = b.tokens
        if cur and (b.section_id != cur[-1].section_id) and cur_tokens + bt > cfg.raw_limit:
            groups.append(cur)
            cur, cur_tokens = [], 0
        if cur and cur_tokens + bt > cfg.raw_limit:
            groups.append(cur)
            cur, cur_tokens = [], 0
        cur.append(b)
        cur_tokens += bt
    if cur:
        groups.append(cur)

    shards: list[Shard] = []
    for gi, group in enumerate(groups, 1):
        spans: list[Span] = []
        for b in group:
            limit = cfg.raw_limit if len(group) == 1 else max(800, cfg.raw_limit - 200)
            for a, z in _chunk_text(b.text, limit):
                spans.append(Span(b.block_id, a, z))
        sh = Shard(f"{doc.document_id}:sh{gi}", doc.document_id,
                   list(dict.fromkeys(b.section_id for b in group)), spans)
        sh.tokens = sum(tokens(doc.block(s.block_id).text[s.start:s.end]) for s in spans)
        shards.append(sh)

    # 邻接重叠：同文档前后各 N 个整块，只用于消歧，不计入覆盖
    order = [b.block_id for b in _ordered_blocks(doc, None, True)]
    pos = {bid: i for i, bid in enumerate(order)}
    for sh in shards:
        core_ids = sh.block_ids
        idxs = [pos.get(b, -1) for b in core_ids]
        if not idxs or min(idxs) < 0:
            continue
        lo = max(0, min(idxs) - cfg.overlap_blocks)
        hi = min(len(order) - 1, max(idxs) + cfg.overlap_blocks)
        core_set = set(core_ids)
        for i in range(lo, hi + 1):
            bid = order[i]
            if bid in core_set:
                continue
            b = doc.block(bid)
            sp = Span(bid, 0, len(b.text))
            sh.overlap_spans.append(sp)
            sh.overlap_tokens += b.tokens

    coverage = assert_coverage(doc, blocks, shards)
    return {
        "document_id": doc.document_id,
        "section_ids": sorted({b.section_id for b in blocks}),
        "policy": "full" if section_ids is None else "candidates",
        "shards": [s.to_dict() for s in shards],
        "core_tokens": sum(s.tokens for s in shards),
        "overlap_tokens": sum(s.overlap_tokens for s in shards),
        "blocks": len(blocks),
        "coverage": coverage,
    }


def assert_coverage(doc: Document, selected: list[Block], shards: list[Shard]) -> dict:
    """每个被选块必须恰好被 core spans 连续覆盖一次。"""
    problems: list[str] = []
    span_by_block: dict[str, list[Span]] = {}
    seen: set[tuple[str, int]] = set()
    for sh in shards:
        for sp in sh.core_spans:
            if (sp.block_id, sp.start) in seen:
                problems.append(f"duplicate span {sp.block_id}[{sp.start}]")
            seen.add((sp.block_id, sp.start))
            span_by_block.setdefault(sp.block_id, []).append(sp)

    expected_ids = [b.block_id for b in selected]
    for bid in expected_ids:
        spans = sorted(span_by_block.get(bid, []), key=lambda s: s.start)
        if not spans:
            problems.append(f"missing block {bid}")
            continue
        if spans[0].start != 0:
            problems.append(f"gap at start of {bid}")
        for prev, nxt in zip(spans, spans[1:]):
            if prev.end != nxt.start:
                problems.append(f"gap/overlap in {bid}: {prev.end}→{nxt.start}")
        if spans[-1].end != len(doc.block(bid).text):
            problems.append(f"gap at end of {bid}: {spans[-1].end}/{len(doc.block(bid).text)}")
    extra = set(span_by_block) - set(expected_ids)
    for bid in sorted(extra):
        problems.append(f"unselected block in shards {bid}")
    if problems:
        raise CoverageError(problems)
    return {"ok": True, "blocks": len(expected_ids), "spans": len(seen),
            "shards": len(shards)}