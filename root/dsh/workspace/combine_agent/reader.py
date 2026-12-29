"""分片阅读器：确定性抽取基线（extractive），LLM 阅读器为可选增强。

extractive 模式不编造句子：claim 就是原文句子，因此验证层可以先用逐字
匹配零成本通过；LLM 模式下 claim 是模型改写，预过滤才真正承担分流。
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field

from .corpus import Corpus, Document
from .navigation import STOPWORDS, TOKEN_RE
from .sharding import Shard, Span

SENT_RE = re.compile(r"[^。！？.!?\n]+[。！？.!?]?")


@dataclass
class Evidence:
    evidence_id: str
    doc_id: str
    block_id: str
    section_id: str
    page: int | None
    claim: str
    quote: str
    start: int
    end: int
    score: float
    method: str = "extractive"
    verification_status: str = "unverified"

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    @property
    def short(self) -> str:
        return f"{self.evidence_id} {self.doc_id} p{self.page} {self.claim[:120]}"


def sentences(text: str) -> list[tuple[int, int, str]]:
    out = []
    for m in SENT_RE.finditer(text or ""):
        s = m.group(0)
        if not s.strip():
            continue
        out.append((m.start(), m.end(), s.strip()))
    return out


def _terms(text: str) -> set[str]:
    out = set()
    for t in TOKEN_RE.findall(text or ""):
        t = t.strip(".-").lower()
        if len(t) >= 2 and t not in STOPWORDS:
            out.add(t)
    return out


class IDF:
    def __init__(self, corpus: Corpus):
        self.df: dict[str, int] = {}
        self.n = 0
        for doc in corpus.documents:
            for b in doc.blocks:
                if not b.searchable or b.kind == "table":
                    continue
                self.n += 1
                for t in _terms(b.text):
                    self.df[t] = self.df.get(t, 0) + 1

    def weight(self, term: str) -> float:
        df = self.df.get(term.lower(), 0)
        return math.log(1 + (self.n - df + 0.5) / (df + 0.5))


def _eid(doc_id: str, block_id: str, start: int, claim: str) -> str:
    h = hashlib.sha1(f"{doc_id}|{block_id}|{start}|{claim}".encode()).hexdigest()
    return "ev_" + h[:12]


def read_shard(doc: Document, shard: Shard, query_terms: list[str], idf: IDF,
               top_k: int = 4) -> list[Evidence]:
    weights = {t: idf.weight(t) for t in query_terms}
    scored: list[tuple[float, int, int, str, str, str]] = []
    for sp in shard.core_spans:
        b = doc.block(sp.block_id)
        if b.kind in ("table", "figure", "equation"):
            continue
        for s0, s1, sent in sentences(b.text[sp.start:sp.end]):
            if len(sent) < 30:
                continue
            toks = _terms(sent)
            score = sum(weights.get(t, 0.0) for t in toks if t in weights)
            # 章节角色轻加权：方法/结论更可能回答“为什么/怎么做”
            sec = doc.section_of(b.block_id)
            if sec:
                if sec.role in ("abstract", "conclusion"):
                    score *= 1.15
                elif sec.role == "method":
                    score *= 1.1
            if score <= 0:
                score = 1e-6  # 保底：仍按顺序给少量句子
            scored.append((score, sp.start + s0, sp.start + s1, sent,
                           b.block_id, b.section_id))
    scored.sort(key=lambda x: -x[0])
    out = []
    per_block: dict[str, int] = {}
    for score, a, z, sent, bid, sid in scored:
        if len(out) >= top_k:
            break
        if per_block.get(bid, 0) >= 2:
            continue
        per_block[bid] = per_block.get(bid, 0) + 1
        b = doc.block(bid)
        claim = sent if len(sent) <= 420 else sent[:417] + "…"
        out.append(Evidence(
            evidence_id=_eid(doc.document_id, bid, a, claim),
            doc_id=doc.document_id, block_id=bid, section_id=sid,
            page=b.page_index, claim=claim, quote=sent, start=a, end=z,
            score=round(score, 4)))
    return out


def read_plan(doc: Document, plan: dict, query_terms: list[str], idf: IDF,
              top_k: int = 4) -> list[Evidence]:
    out: list[Evidence] = []
    for sd in plan["shards"]:
        sh = Shard(sd["shard_id"], sd["document_id"], sd["section_ids"],
                   [Span(*x) for x in sd["core_spans"]])
        out.extend(read_shard(doc, sh, query_terms, idf, top_k))
    # 去重（同一句可能因重叠出现在两个分片）
    seen = set()
    dedup = []
    for ev in out:
        if ev.quote in seen:
            continue
        seen.add(ev.quote)
        dedup.append(ev)
    return dedup