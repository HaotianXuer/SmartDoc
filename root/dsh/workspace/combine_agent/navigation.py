"""候选导航：docpack 风格的 hybrid 检索（FTS5/BM25 + 术语改写 + 可选
bge-m3 dense + RRF），先标出相关章节，再交给分片器。

设计要点：
- 只用候选导航“减少全读成本”，不用它替代覆盖断言；`escalate` 时回到全读。
- 中英跨语言靠术语表与改写；英文语料上中文 bigram 不参与打分，只做报告。
- dense 不可用时明确写 `dense_status`，绝不假装跑过。
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from .corpus import CJK, Corpus, Document, Section, tokens

STOPWORDS = set("""a an the of and or to in on for with by from as at is are was were be been
this that these those it its we our their they them he she his her can could may might
do does did not no but if then than so such which who whom what when where why how
using used use based among between over under more most less least also into about
""".split())

GLOSSARY = {
    "多目标跟踪": ["multi-object tracking", "mot"],
    "目标跟踪": ["object tracking", "tracking"],
    "检测": ["detection", "detector"],
    "轨迹": ["trajectory", "track"],
    "关联": ["association", "associate"],
    "遮挡": ["occlusion", "occluded"],
    "卡尔曼": ["kalman", "filter"],
    "噪声": ["noise", "noisy"],
    "动量": ["momentum"],
    "消融": ["ablation"],
    "实验": ["experiment", "evaluation"],
    "数据集": ["dataset", "benchmark"],
    "误差": ["error"],
    "线性": ["linear"],
    "插值": ["interpolation"],
    "更新": ["update", "re-update"],
    "速度": ["speed", "fps"],
    "指标": ["metric", "hota", "mota", "idf1"],
}

TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9.\-]*|\d+(?:\.\d+)?")
NUM_RE = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?![\w.])")


def normalize_terms(question: str) -> dict:
    latin = []
    for t in TOKEN_RE.findall(question):
        t = t.strip(".-").lower()
        if len(t) < 2 or t in STOPWORDS:
            continue
        latin.append(t)
    numbers = NUM_RE.findall(question)
    glossary = []
    for zh, ens in GLOSSARY.items():
        if zh in question:
            glossary.extend(ens)
    bigrams = []
    for run in re.findall(r"[㐀-鿿]+", question):
        if len(run) == 1:
            bigrams.append(run)
        else:
            bigrams.extend(run[i:i + 2] for i in range(len(run) - 1))
    return {
        "latin": list(dict.fromkeys(latin)),
        "numbers": list(dict.fromkeys(numbers)),
        "glossary": list(dict.fromkeys(glossary)),
        "cjk_bigrams": list(dict.fromkeys(bigrams)),
        "all_english": list(dict.fromkeys(latin + glossary)),
    }


def question_type(question: str) -> dict:
    q = question.lower()
    def has(*keys):
        return any(k in q for k in keys)
    return {
        # "多少 / 高多少" 是具体数值题，不是全局覆盖；放进 aggregate 会把
        # 单表数值对比误升级成全读。
        "aggregate": has("how many", "list all", "all the", "compare", "comparison",
                         "difference", "summarize all", "overview", "survey",
                         "所有", "全部", "分别", "哪些", "比较", "对比", "汇总", "一共"),
        "numeric": has("how much", "what is the", "value", "score", "table", "hota",
                       "mota", "idf1", "数值", "表格", "指标", "多少"),
        "method": has("how does", "how do", "mechanism", "algorithm", "propose",
                      "method", "work", "如何", "怎么", "机制", "方法"),
        "definition": has("what is", "what are", "define", "meaning", "什么是", "定义"),
        "citation": has("reference", "citation", "cite", "引用", "文献"),
    }


# ---------------------------------------------------------------- lexical
def _fts_quote(term: str) -> str:
    return '"' + term.replace('"', '""') + '"'


class LexicalIndex:
    """优先读 docpack 已建好的 FTS5；缺失时用内存 BM25 兜底。"""

    def __init__(self, corpus: Corpus, sqlite_path: Path | None = None):
        self.corpus = corpus
        self.sqlite_path = sqlite_path
        self.backend = "python-bm25"
        self._con: sqlite3.Connection | None = None
        self._blocks = {d.document_id: d for d in corpus.documents}
        self._postings: dict[str, dict[str, int]] = {}
        self._lens: dict[str, int] = {}
        self._doc_ids: list[str] = []
        self._df: dict[str, int] = {}
        self._build_python()
        if sqlite_path and sqlite_path.is_file():
            try:
                self._con = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
                self._con.execute("SELECT count(*) FROM blocks_fts").fetchone()
                self.backend = f"sqlite-fts5:{sqlite_path.name}"
            except Exception:
                self._con = None

    def _tokens(self, text: str) -> list[str]:
        out = []
        for t in TOKEN_RE.findall(text):
            t = t.strip(".-").lower()
            if len(t) >= 2 and t not in STOPWORDS:
                out.append(t)
        for run in re.findall(r"[㐀-鿿]+", text or ""):
            if len(run) == 1:
                out.append(run)
            else:
                out.extend(run[i:i + 2] for i in range(len(run) - 1))
        return out

    def _build_python(self) -> None:
        for doc in self.corpus.documents:
            for b in doc.blocks:
                if not b.searchable:
                    continue
                key = f"{doc.document_id}|{b.block_id}"
                toks = self._tokens(b.text)
                if not toks:
                    continue
                self._doc_ids.append(key)
                self._lens[key] = len(toks)
                tf: dict[str, int] = {}
                for t in toks:
                    tf[t] = tf.get(t, 0) + 1
                for t, n in tf.items():
                    self._postings.setdefault(t, {})[key] = n
        for t, post in self._postings.items():
            self._df[t] = len(post)

    def search(self, terms: list[str], limit: int = 60) -> list[tuple[str, float]]:
        """返回 [(document_id|block_id, score)]，score 越大越相关。"""
        terms = [t for t in terms if t]
        if not terms:
            return []
        if self._con is not None:
            try:
                match = " OR ".join(_fts_quote(t) for t in terms)
                rows = self._con.execute(
                    "SELECT b.document_id, b.block_id, bm25(blocks_fts) AS s "
                    "FROM blocks_fts JOIN blocks b ON b.id = blocks_fts.rowid "
                    "WHERE blocks_fts MATCH ? ORDER BY s LIMIT ?", (match, limit)).fetchall()
                if rows:
                    return [(f"{d}|{b}", -float(s)) for d, b, s in rows]
            except sqlite3.Error:
                pass
        return self._python_bm25(terms, limit)

    def _python_bm25(self, terms: list[str], limit: int) -> list[tuple[str, float]]:
        n = len(self._doc_ids) or 1
        avg = sum(self._lens.values()) / n if self._lens else 1.0
        k1, b = 1.2, 0.75
        scores: dict[str, float] = {}
        for t in set(terms):
            post = self._postings.get(t)
            if not post:
                continue
            idf = math.log(1 + (n - self._df[t] + 0.5) / (self._df[t] + 0.5))
            for key, tf in post.items():
                dl = self._lens[key]
                scores[key] = scores.get(key, 0.0) + idf * (
                    tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avg)))
        return sorted(scores.items(), key=lambda kv: -kv[1])[:limit]

    def conjunctive(self, terms: list[str], limit: int = 20) -> list[tuple[str, float]]:
        """罕见词 AND 臂：所有词都出现的块优先（docpack 的 rare-term arm）。"""
        if not 2 <= len(terms) <= 4:
            return []
        rows = self.search(terms, limit=200)
        out = []
        for key, score in rows:
            doc_id, block_id = key.split("|", 1)
            doc = self._blocks.get(doc_id)
            if doc is None:
                continue
            text = doc.block(block_id).text.lower()
            if all(t.lower() in text for t in terms):
                out.append((key, score))
        return out[:limit]


# ---------------------------------------------------------------- dense
class DenseIndex:
    """读 docpack 的 dense.npz；查询向量用 bge-m3 在本地编码。"""

    def __init__(self, npz_path: Path | None, corpus: Corpus, model_path: Path,
                 enabled: bool):
        self.status = "disabled"
        self.ids: list[str] = []
        self.vectors = None
        self.model_path = model_path
        self._tok = None
        self._model = None
        self._doc_ids = {d.document_id for d in corpus.documents}
        if not enabled:
            return
        if npz_path is None or not npz_path.is_file():
            self.status = "unavailable: dense.npz missing"
            return
        try:
            import numpy as np

            data = np.load(npz_path, allow_pickle=True)
            ids = [str(x) for x in data["ids"]]
            vecs = data["vectors"]
            keep = [i for i, key in enumerate(ids)
                    if key.split("|", 1)[0] in self._doc_ids or "|" not in key]
            self.ids = [ids[i] for i in keep]
            self.vectors = vecs[keep]
            self.status = f"ready:{len(self.ids)}x{vecs.shape[1]}"
        except Exception as exc:
            self.status = f"unavailable: {type(exc).__name__}: {exc}"

    def _embed(self, text: str):
        import numpy as np
        import torch
        from transformers import AutoModel, AutoTokenizer

        if self._tok is None:
            self._tok = AutoTokenizer.from_pretrained(str(self.model_path),
                                                      local_files_only=True)
            self._model = AutoModel.from_pretrained(str(self.model_path),
                                                    local_files_only=True)
            self._model.eval()
        batch = self._tok([text], padding=True, truncation=True, max_length=512,
                          return_tensors="pt")
        with torch.no_grad():
            out = self._model(**batch).last_hidden_state
        mask = batch["attention_mask"].unsqueeze(-1).float()
        vec = (out * mask).sum(1) / mask.sum(1).clamp(min=1e-6)
        vec = torch.nn.functional.normalize(vec, dim=-1)[0].cpu().numpy().astype("float32")
        return vec

    def search(self, text: str, limit: int = 60) -> list[tuple[str, float]]:
        if self.vectors is None or not self.ids:
            return []
        try:
            q = self._embed(text)
            scores = self.vectors @ q
            order = scores.argsort()[::-1][:limit]
            return [(self.ids[i], float(scores[i])) for i in order if scores[i] > 0]
        except Exception as exc:
            self.status = f"unavailable at query time: {type(exc).__name__}: {exc}"
            return []


# ---------------------------------------------------------------- navigate
def rrf_fuse(rankings: dict[str, list[tuple[str, float]]], k: int = 60,
             limit: int = 40, weights: dict[str, float] | None = None):
    fused: dict[str, float] = {}
    for arm, ranking in rankings.items():
        w = (weights or {}).get(arm, 1.0)
        for rank, (key, _score) in enumerate(ranking):
            fused[key] = fused.get(key, 0.0) + w / (k + rank + 1)
    return sorted(fused.items(), key=lambda kv: -kv[1])[:limit]


@dataclass
class Candidate:
    section_id: str
    title: str
    path: tuple[str, ...]
    role: str
    score: float
    hits: int
    tokens: int
    matched_terms: list[str] = field(default_factory=list)
    reason: str = "retrieved"


@dataclass
class NavigationResult:
    question: str
    doc_id: str
    terms: dict
    qtype: dict
    backend: str
    dense_status: str
    arms: dict = field(default_factory=dict)
    candidates: list[Candidate] = field(default_factory=list)
    candidate_block_ids: list[str] = field(default_factory=list)
    candidate_tokens: int = 0
    document_tokens: int = 0
    term_coverage: float = 0.0
    escalate: bool = False
    escalate_reasons: list[str] = field(default_factory=list)
    search_queries: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "question": self.question, "doc_id": self.doc_id,
            "search_queries": self.search_queries,
            "terms": self.terms, "qtype": self.qtype,
            "backend": self.backend, "dense_status": self.dense_status,
            "arms": {k: len(v) for k, v in self.arms.items()},
            "candidates": [c.__dict__ for c in self.candidates],
            "candidate_tokens": self.candidate_tokens,
            "document_tokens": self.document_tokens,
            "candidate_token_share": round(self.candidate_tokens / max(1, self.document_tokens), 4),
            "term_coverage": round(self.term_coverage, 4),
            "escalate": self.escalate, "escalate_reasons": self.escalate_reasons,
        }


def navigate(corpus: Corpus, doc: Document, question: str, cfg,
             index_dir: Path | None = None,
             search_queries: list[str] | None = None) -> NavigationResult:
    """question 决定问题类型；search_queries 是主模型给的定位关键词，只参与检索。"""
    search_queries = [q for q in (search_queries or []) if str(q).strip()]
    search_text = " ".join([question, *map(str, search_queries)])
    terms = normalize_terms(search_text)
    qtype = question_type(question)
    sqlite_path = (index_dir / "search.sqlite3") if index_dir else None
    lex = LexicalIndex(corpus, sqlite_path)

    english_terms = terms["all_english"]
    if not english_terms:
        # 纯中文问题：至少让 CJK bigram 参与 FTS（英文语料通常无命中）
        english_terms = terms["cjk_bigrams"][:8]

    rankings: dict[str, list[tuple[str, float]]] = {}
    bm25 = lex.search(english_terms, limit=cfg.fts_limit)
    if bm25:
        rankings["bm25"] = bm25
    conj = lex.conjunctive(terms["latin"][:4], limit=20) if terms["latin"] else []
    if conj:
        rankings["rare_term"] = conj

    dense = DenseIndex(index_dir / "dense.npz" if index_dir else None, corpus,
                       cfg.bge_m3, cfg.dense != "off")
    if cfg.dense != "off":
        dense_rank = dense.search(search_text, limit=cfg.fts_limit)
        if dense_rank:
            owner = {b.block_id: d.document_id for d in corpus.documents for b in d.blocks}
            rankings["dense"] = [(f"{owner[k]}|{k}" if "|" not in k else k, s)
                                 for k, s in dense_rank if k in owner]

    # 只保留当前文档的块
    filtered = {}
    for arm, ranking in rankings.items():
        filtered[arm] = [(k, s) for k, s in ranking
                         if k.split("|", 1)[0] == doc.document_id]
    fused = rrf_fuse(filtered, k=cfg.rrf_k, limit=40,
                     weights={"bm25": 1.0, "rare_term": 1.2, "dense": 1.0})

    # 块 → 章节聚合：max + 0.5*次高
    sec_scores: dict[str, list[float]] = {}
    sec_hits: dict[str, list[str]] = {}
    block_sec = {}
    for b in doc.blocks:
        if b.searchable:
            block_sec[b.block_id] = b.section_id
    for key, score in fused:
        bid = key.split("|", 1)[1]
        sid = block_sec.get(bid)
        if not sid:
            continue
        sec_scores.setdefault(sid, []).append(score)
        sec_hits.setdefault(sid, []).append(bid)

    def agg(vals: list[float]) -> float:
        vals = sorted(vals, reverse=True)
        return vals[0] + (0.5 * vals[1] if len(vals) > 1 else 0.0)

    ranked = sorted(((sid, agg(v)) for sid, v in sec_scores.items()), key=lambda kv: -kv[1])
    top = ranked[0][1] if ranked else 0.0

    by_sid = {s.section_id: s for s in doc.sections}
    chosen: list[Candidate] = []
    if top > 0:
        for sid, score in ranked:
            rel = score / top
            if len(chosen) >= cfg.candidate_max_sections:
                break
            if len(chosen) >= cfg.candidate_min_sections and rel < cfg.candidate_relative_floor:
                break
            sec = by_sid.get(sid)
            if sec is None or sec.role == "references" and not qtype["citation"]:
                continue
            text_lower = " ".join(doc.block(b).text for b in sec.block_ids).lower()
            matched = [t for t in english_terms if t.lower() in text_lower][:12]
            chosen.append(Candidate(sid, sec.title, sec.path, sec.role, score,
                                    len(sec_hits.get(sid, [])), sec.tokens, matched))

    # 便宜的完整性补丁：摘要 + 结论总是纳入（很小），定义/方法题再加引言
    mandatory_roles = {"abstract", "conclusion"}
    if qtype["definition"] or qtype["method"]:
        mandatory_roles.add("introduction")
    have = {c.section_id for c in chosen}
    for sec in doc.sections:
        if sec.role in mandatory_roles and sec.section_id not in have:
            chosen.append(Candidate(sec.section_id, sec.title, sec.path, sec.role,
                                    0.0, 0, sec.tokens, [], "mandatory"))

    chosen_sections = {c.section_id for c in chosen}
    candidate_blocks = [b.block_id for b in doc.blocks
                        if b.searchable and b.section_id in chosen_sections
                        and (qtype["citation"] or b.section_path[:1] != ("References",))]
    candidate_tokens = sum(doc.block(b).tokens for b in candidate_blocks)
    document_tokens = sum(b.tokens for b in doc.blocks
                          if b.searchable and b.section_path[:1] != ("References",))

    # 术语覆盖：候选章节里出现了多少查询实词
    cand_text = " ".join(doc.block(b).text for b in candidate_blocks).lower()
    content_terms = [t for t in english_terms if t not in STOPWORDS]
    hit_terms = [t for t in content_terms if t.lower() in cand_text]
    term_coverage = len(hit_terms) / max(1, len(content_terms))

    reasons = []
    if qtype["aggregate"]:
        reasons.append("aggregate_question")
    if top <= 0:
        reasons.append("no_retrieval_hits")
    if term_coverage < 0.5:
        reasons.append(f"low_term_coverage:{term_coverage:.2f}")
    if candidate_tokens / max(1, document_tokens) < cfg.candidate_token_floor:
        reasons.append("candidate_region_too_small")
    escalate = bool(reasons)

    result = NavigationResult(
        question=question, doc_id=doc.document_id, terms=terms, qtype=qtype,
        backend=lex.backend, dense_status=dense.status,
        arms=filtered, candidates=chosen, candidate_block_ids=candidate_blocks,
        candidate_tokens=candidate_tokens, document_tokens=document_tokens,
        term_coverage=term_coverage, escalate=escalate, escalate_reasons=reasons,
        search_queries=list(map(str, search_queries)))
    return result