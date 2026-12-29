"""编排：一篇或多篇文档进入系统后的完整链路。

单文档节点顺序：
  scope → ingest/toc → LLM reading route（决定 full / candidates）
  → candidate navigation → shard plan (+coverage)
  → read → prefilter → targeted verify → LLM plan（决定是否计算）
  → DuckDB calculations（可选）→ LLM answer → coverage gate → compaction

LLM 是主答与主规划：先看目录决定阅读范围，再决定是否计算，最后作答；
导航/分片/阅读/预过滤/复核/表格只负责喂材料和校验引用；
extractive 仅作为 LLM 不可用或输出无法解析时的兜底。
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import answerer, llm, prefilter
from .compaction import CompactionReport, Compactor, Message
from .config import Config
from .corpus import Corpus, Document, counter_backend, load_corpus
from .duckdb_tool import TableDatabase, load_tables
from .navigation import NavigationResult, navigate
from .prefilter import ScreenResult
from .reader import Evidence, IDF, read_plan
from .sharding import CoverageError, assert_coverage, plan_shards
from .verification import verify as verify_claim

COMPETITORS = {
    "scope": ("doc_cards 路由 + 标题/章节词重叠", ["docpack score_card", "document_agent select_scope"]),
    "ingest": ("PaperWeave blocks.jsonl（MinerU 原生资产）", ["MinerU 4.x", "PaddleOCR-VL 1.6", "Docling", "Marker"]),
    "toc": ("heading_level 栈推导章节树", ["PyMuPDF get_toc", "pypdf outline", "Docling heading tree", "document_agent sections 表"]),
    "llm_route": ("主模型看章节目录决定阅读范围（full / candidates）", ["Adaptive-RAG", "Self-RAG retrieval decision", "ReAct planner"]),
    "navigate": ("docpack hybrid：FTS5 BM25 + 术语表/改写 + bge-m3 + RRF", ["bm25s + jieba", "Qwen3-Embedding-0.6B + sqlite-vec", "ColQwen2 late interaction", "bge-reranker-v2-m3"]),
    "shard": ("章节优先 ShardPlanner + assert_coverage", ["document_agent ShardPlanner / assert_coverage"]),
    "table": ("DuckDB 只读参数化 SQL + table_value()", ["DuckDB 2.0.1", "numexpr", "SymPy", "jupyter_client + llm-sandbox", "document_agent table_lookup"]),
    "read": ("分片抽取式材料筛选（不是最终回答）", ["document_agent reader", "Qwen3.5-4B VLM 视觉精读"]),
    "prefilter": ("lexical → MiniCheck / NLI 预过滤", ["rapidfuzz + search_for", "mDeBERTa-v3-base-mnli-xnli", "MiniCheck-Flan-T5-Large", "Vectara HHEM-2.1"]),
    "verify": ("仅复核 uncertain + Decimal 算术校验", ["document_agent VERIFY", "evidence.verify_calculation"]),
    "llm_plan": ("主模型决定是否调用计算工具", ["Toolformer", "ReAct", "OpenAI function calling"]),
    "calc": ("按 LLM 请求执行只读 DuckDB 计算", ["DuckDB 2.0.1", "Pandas query", "llm-sandbox"]),
    "llm_answer": ("主模型基于证据 + 计算作答", ["RAG generation", "citations-grounded QA"]),
    "synthesize": ("抽取式兜底（仅 LLM 不可用/解析失败）", ["document_agent SYNTHESIZE"]),
    "coverage": ("覆盖/状态门", ["document_agent coverage 表", "document_agent assert_coverage"]),
    "compact": ("SmartDoc compaction（0.7 / 4096 / 3072 / 2048）", ["SmartDoc compaction", "LangGraph SqliteSaver", "Mem0"]),
    "mcp": ("MCP stdio server + persona", ["SmartDoc smartdoc-mcp 12 presets", "MCP 协议"]),
}

COMPARE_MARKERS = (
    "compare", "comparison", "contrast", "versus", " vs ", "differ", "difference",
    "agree", "both papers", "which paper", "which one",
    "对比", "比较", "分别", "哪个", "哪篇", "差异", "相同", "不同", "谁更",
)
ALL_DOCS_MARKERS = (
    "three papers", "these papers", "all papers", "all documents", "each paper",
    "三篇", "这些论文", "所有文档", "各篇", "每篇", "全部论文",
)


@dataclass
class Trace:
    entries: list[dict] = field(default_factory=list)

    def add(self, node: str, tool: str, detail: dict, ms: float,
            status: str = "ok") -> None:
        comp, alternatives = COMPETITORS.get(node, ("", []))
        self.entries.append({
            "node": node, "tool": tool or comp, "competitors": alternatives,
            "detail": detail, "ms": round(ms, 2), "status": status})


@dataclass
class DocWork:
    """一篇文档在本次提问中的中间结果；多文档时每篇一份。"""
    doc: Document
    nav: NavigationResult
    plan: dict
    coverage: dict = field(default_factory=dict)
    evidence: list[Evidence] = field(default_factory=list)
    verdicts: list[dict] = field(default_factory=list)
    statements: list[dict] = field(default_factory=list)
    numeric: dict | None = None


class Pipeline:
    def __init__(self, cfg: Config | None = None):
        self.cfg = cfg or Config()
        self.corpus: Corpus = load_corpus(self.cfg.corpus)
        self.index_dir = self.cfg.corpus / "indexes"
        self.db: TableDatabase | None = None
        self.idf: IDF | None = None
        self.compactor = Compactor(self.cfg)

    # ---------------------------------------------------------- helpers
    def tables(self) -> TableDatabase:
        if self.db is None:
            self.db = load_tables(self.corpus)
        return self.db

    def weights(self) -> IDF:
        if self.idf is None:
            self.idf = IDF(self.corpus)
        return self.idf

    @staticmethod
    def _toc_digest(docs: list[Document], max_sections: int = 80,
                    max_chars: int = 14000) -> str:
        """给规划模型的章节目录摘要：只含 id/路径/角色/tokens，不含正文。"""
        lines: list[str] = []
        for d in docs:
            lines.append(
                f"DOC {d.document_id} | title: {d.title} | "
                f"blocks: {len(d.blocks)} | tokens: {d.tokens} | "
                f"sections: {len(d.sections)}")
            for s in d.sections[:max_sections]:
                path = " > ".join(s.path) if s.path else (s.title or "(untitled)")
                lines.append(f"- {s.section_id} | {path} | "
                             f"role={s.role} | tokens={s.tokens}")
            if len(d.sections) > max_sections:
                lines.append(f"- ... {len(d.sections) - max_sections} more sections")
        return "\n".join(lines)[:max_chars]

    def _doc_catalog_text(self, max_sections: int = 10,
                          max_chars: int = 8000) -> str:
        """给文档路由模型看的卡片：标题/方法/数据集/指标/前几个标题。"""
        lines: list[str] = []
        for d in self.corpus.documents:
            card = self.corpus.card_index.get(d.document_id, {}) or {}
            parts = [f"DOC {d.document_id}", f"title: {d.title}"]
            if card.get("method"):
                parts.append(f"method: {card['method']}")
            for key in ("datasets", "metrics"):
                vals = [str(x) for x in (card.get(key) or [])]
                if vals:
                    parts.append(f"{key}: {', '.join(vals)}")
            heads = [s.title for s in d.sections[:max_sections] if s.title]
            if heads:
                parts.append("headings: " + " > ".join(heads))
            parts.append(f"tokens: {d.tokens}")
            lines.append(" | ".join(parts))
        return "\n".join(lines)[:max_chars]

    # ---------------------------------------------------------- scope
    @staticmethod
    def _norm(text: str) -> str:
        return re.sub(r"[^a-z0-9]", "", (text or "").lower())

    def _doc_identity_names(self, doc: Document) -> set[str]:
        """标题/方法名别名，用于判断“这篇文档被点名了”。"""
        card = self.corpus.card_index.get(doc.document_id, {}) or {}
        names: set[str] = set()
        for raw in (doc.title, card.get("method") or ""):
            main = raw.split(":", 1)[0]
            words = [w for w in re.split(r"[^A-Za-z0-9]+", main) if w]
            if not words:
                continue
            names.add(self._norm(" ".join(words)))
            names.add(self._norm("".join(words)))
            names.add(self._norm("".join(w[0] for w in words)))
            if len(words) >= 2:
                names.add(self._norm("".join(w[0] for w in words[:-1]) + words[-1]))
        return {n for n in names if len(n) >= 3}

    def _doc_names(self, doc: Document) -> set[str]:
        """标题/方法名/数据集的规范化别名，含「前缀首字母 + 末词」缩写。"""
        card = self.corpus.card_index.get(doc.document_id, {}) or {}
        names = set(self._doc_identity_names(doc))
        for key in ("datasets", "metrics"):
            for val in card.get(key) or []:
                names.add(self._norm(str(val)))
        return {n for n in names if len(n) >= 3}

    def _score_docs(self, question: str) -> list[tuple[int, bool, Document]]:
        """返回 (总分, 是否被点名, 文档)；只有“被点名”的文档能组成多文档集合。"""
        q = question.lower()
        qnorm = self._norm(question)
        qtoks = {w.strip(".,?!:;()[]'\"") for w in q.split()}
        qtoks = {self._norm(w) for w in qtoks if len(w) > 3}
        qtoks = {w for w in qtoks if len(w) >= 4}
        scored = []
        for d in self.corpus.documents:
            card = self.corpus.card_index.get(d.document_id, {}) or {}
            card_text = " ".join(
                [str(card.get("method") or ""), " ".join(card.get("datasets") or []),
                 " ".join(card.get("metrics") or []),
                 " ".join(str(t.get("caption") or "") for t in card.get("tables") or [])])
            text = (d.title + " " + " ".join(s.title for s in d.sections) +
                    " " + card_text).lower()
            identity = self._doc_identity_names(d)
            names = self._doc_names(d)
            hits = 0
            text_hit = False
            named = any(w in identity for w in qtoks) or any(
                len(n) >= 6 and n in qnorm for n in identity)
            for w in qtoks:
                if w in identity:
                    hits += 3
                elif w in names:
                    hits += 2
                elif w in text:
                    text_hit = True
            if text_hit:
                hits += 1
            scored.append((hits, named, d))
        scored.sort(key=lambda x: -x[0])
        return scored

    def select_documents(self, question: str, doc_id: str | None = None,
                         doc_ids: list[str] | None = None,
                         trace: Trace | None = None) -> list[Document]:
        t0 = time.perf_counter()
        trace = trace or Trace()
        if doc_ids:
            ids = list(dict.fromkeys(doc_ids))
            docs = [self.corpus.by_id(i) for i in ids]
            trace.add("scope", f"显式多文档 {len(docs)} 篇",
                      {"doc_ids": [d.document_id for d in docs],
                       "titles": [d.title for d in docs]},
                      (time.perf_counter() - t0) * 1000)
            return docs
        if doc_id:
            doc = self.corpus.by_id(doc_id)
            trace.add("scope", f"显式指定 {doc_id}", {"doc": doc.title,
                                                      "doc_ids": [doc_id]},
                      (time.perf_counter() - t0) * 1000)
            return [doc]
        if len(self.corpus.documents) == 1:
            doc = self.corpus.documents[0]
            trace.add("scope", "单文档语料", {"doc": doc.title,
                                              "doc_ids": [doc.document_id]},
                      (time.perf_counter() - t0) * 1000)
            return [doc]

        q = question.lower()
        scored = self._score_docs(question)
        strong = [d for hits, named, d in scored if named]
        wants_compare = any(m in q for m in COMPARE_MARKERS)
        wants_all = any(m in q for m in ALL_DOCS_MARKERS)
        if wants_compare and (len(strong) >= 2 or wants_all):
            docs = strong if len(strong) >= 2 else [d for _, _, d in scored]
            docs = [d for _, _, d in scored if d in docs]
            if len(docs) >= 2:
                trace.add("scope", "多文档路由（对比信号 + 文档点名）",
                          {"doc_ids": [d.document_id for d in docs],
                           "titles": [d.title for d in docs],
                           "hits": [h for h, _, d in scored if d in docs],
                           "signal": "compare"},
                          (time.perf_counter() - t0) * 1000)
                return docs

        if scored[0][0] == 0 or (len(scored) > 1 and scored[0][0] == scored[1][0]):
            # 启发式无法唯一定位：先让主模型按标题/方法/任务选，再兜底全部文档。
            if llm.available(self.cfg):
                catalog = self._doc_catalog_text()
                pick = answerer.pick_documents(self.cfg, question, catalog)
                parsed = pick.get("parsed") or {}
                valid = {d.document_id for d in self.corpus.documents}
                ids = [str(x) for x in (parsed.get("doc_ids") or [])]
                ids = [i for i in dict.fromkeys(ids) if i in valid]
                if ids:
                    docs = [self.corpus.by_id(i) for i in ids]
                    trace.add("scope", "LLM 文档路由", {
                        "question": question,
                        "doc_ids": ids,
                        "titles": [d.title for d in docs],
                        "reason": parsed.get("reason"),
                        "catalog_chars": len(catalog),
                        "prompt": pick.get("prompt"), "raw": pick.get("raw"),
                        "usage": pick.get("usage"), "error": pick.get("error")},
                        (time.perf_counter() - t0) * 1000,
                        status="ok" if pick.get("ok") else "fallback")
                    return docs
                docs = list(self.corpus.documents)
            trace.add("scope", "歧义 → 全部文档（agent 兜底）", {
                "question": question,
                "doc_ids": [d.document_id for d in docs],
                "titles": [d.title for d in docs],
                "llm_error": (pick.get("error") if llm.available(self.cfg) else
                              "llm_unavailable"),
                "hint": "可在左侧勾选文档缩小范围"},
                (time.perf_counter() - t0) * 1000, status="fallback")
            return docs
        trace.add("scope", "标题/章节词重叠", {"doc": scored[0][2].title,
                                               "doc_ids": [scored[0][2].document_id],
                                               "hits": scored[0][0]},
                  (time.perf_counter() - t0) * 1000)
        return [scored[0][2]]

    def select_document(self, question: str, doc_id: str | None,
                         trace: Trace) -> Document:
        """兼容旧接口：MCP search 等只取第一篇。"""
        return self.select_documents(question, doc_id, None, trace)[0]

    # ---------------------------------------------------------- ask
    def ask(self, question: str, doc_id: str | None = None,
            doc_ids: list[str] | None = None, policy: str = "auto",
            mode: str | None = None, prefilter_mode: str | None = None,
            history: list[Message] | None = None,
            session_state: dict | None = None) -> dict:
        trace = Trace()
        t_all = time.perf_counter()
        cfg = self.cfg
        mode = mode or cfg.answer_mode

        docs = self.select_documents(question, doc_id, doc_ids, trace)
        multi = len(docs) > 1

        # 1) ingest / toc
        t0 = time.perf_counter()
        ingest_docs = [{"doc_id": d.document_id, "title": d.title,
                        "blocks": len(d.blocks), "sections": len(d.sections),
                        "tokens": d.tokens} for d in docs]
        # 报告实际解析器（webdemo 上传走 PyMuPDF 快速通道，
        # 正式语料是 PaperWeave + MinerU），不让 trace 冒充解析来源。
        parser_names = sorted({
            ((d.meta or {}).get("parser") or {}).get("name") or "unknown"
            for d in docs})
        ingest_tool = ("blocks.jsonl + document.json + assets（解析器："
                       + " / ".join(parser_names) + "）")
        if "pymupdf" in parser_names or "python-docx" in parser_names:
            ingest_tool += " · 上传快速通道，不是 PaperWeave+MinerU"
        trace.add("ingest", ingest_tool,
                  {"documents": ingest_docs,
                   "parsers": parser_names,
                   "blocks": sum(x["blocks"] for x in ingest_docs),
                   "tokens": sum(x["tokens"] for x in ingest_docs),
                   "tokenizer": counter_backend()},
                  (time.perf_counter() - t0) * 1000)
        t0 = time.perf_counter()
        if multi:
            toc_detail = {"documents": [{"doc_id": d.document_id,
                                         "toc": [s.title for s in d.sections]}
                                        for d in docs]}
        else:
            toc_detail = {"toc": [s.title for s in docs[0].sections]}
        trace.add("toc", "heading stack", toc_detail,
                  (time.perf_counter() - t0) * 1000)

        # 2) 主模型先看目录，决定每篇读 full 还是 candidates，并给出定位查询
        t0 = time.perf_counter()
        route_payload = None
        route_by_doc: dict[str, dict] = {}
        route_skip = None
        if mode != "llm":
            route_skip = f"mode={mode}"
        elif policy in ("full", "candidates"):
            route_skip = f"policy={policy} (forced ablation)"
        elif not llm.available(cfg):
            route_skip = "llm_unavailable"
        if route_skip:
            trace.add("llm_route", "main model decides reading scope",
                      {"question": question, "skipped": route_skip},
                      (time.perf_counter() - t0) * 1000, status="not_triggered")
        else:
            toc_text = self._toc_digest(docs)
            route_res = answerer.reading_plan(cfg, question, toc_text)
            parsed = route_res.get("parsed") or {}
            entries = parsed.get("reading_plan")
            valid_ids = {d.document_id for d in docs}
            applied: list[dict] = []
            if isinstance(entries, list):
                for e in entries:
                    if not isinstance(e, dict):
                        continue
                    did = str(e.get("doc_id") or "")
                    scope = str(e.get("scope") or "").lower()
                    if did not in valid_ids or scope not in ("full", "candidates"):
                        continue
                    queries: list[str] = []
                    for raw_q in (e.get("queries") or []):
                        qq = str(raw_q).strip()
                        if qq and qq not in queries:
                            queries.append(qq[:160])
                        if len(queries) >= 4:
                            break
                    item = {"doc_id": did, "scope": scope, "queries": queries,
                            "reason": str(e.get("reason") or "")[:400],
                            "source": "llm"}
                    route_by_doc[did] = item
                    applied.append(item)
            route_payload = {
                "ok": bool(applied), "parsed": parsed, "applied": applied,
                "reason": parsed.get("reason"), "toc_chars": len(toc_text),
                "prompt": route_res.get("prompt"), "raw": route_res.get("raw"),
                "usage": route_res.get("usage"), "error": route_res.get("error"),
            }
            trace.add("llm_route", "main model decides reading scope",
                      {"question": question,
                       "documents": [{"doc_id": d.document_id, "title": d.title,
                                      "sections": len(d.sections),
                                      "tokens": d.tokens} for d in docs],
                       "toc_chars": len(toc_text),
                       "decisions": applied,
                       "reason": parsed.get("reason"),
                       "prompt": route_res.get("prompt"),
                       "raw": route_res.get("raw"),
                       "usage": route_res.get("usage"),
                       "error": route_res.get("error")},
                      (time.perf_counter() - t0) * 1000,
                      status="ok" if applied else "fallback")

        # 3) 每篇：候选导航 + 分片（LLM 范围决定优先，导航升级只做安全兜底）
        works: list[DocWork] = []
        for doc in docs:
            route = route_by_doc.get(doc.document_id) or {}
            llm_scope = route.get("scope")
            queries = route.get("queries") or []
            t0 = time.perf_counter()
            nav = navigate(self.corpus, doc, question, cfg,
                           self.index_dir if self.index_dir.is_dir() else None,
                           search_queries=queries)
            detail = nav.to_dict()
            detail["doc_title"] = doc.title
            detail["llm_scope"] = llm_scope
            trace.add("navigate", None, detail, (time.perf_counter() - t0) * 1000)

            t0 = time.perf_counter()
            use_full = policy == "full" or llm_scope == "full" or nav.escalate
            policy_reason = None
            if policy == "full":
                policy_reason = "policy=full (forced)"
            elif llm_scope == "full":
                policy_reason = "llm_route:full"
            elif nav.escalate:
                policy_reason = "navigation_escalation:" + ",".join(nav.escalate_reasons)
            elif llm_scope == "candidates":
                policy_reason = "llm_route:candidates"
            fallback_reason = None
            section_ids = None if use_full else {c.section_id for c in nav.candidates}
            try:
                plan = plan_shards(doc, cfg, section_ids)
            except CoverageError as exc:
                plan = plan_shards(doc, cfg, None)
                fallback_reason = f"coverage_fallback:{exc.problems[:2]}"
                policy_reason = fallback_reason
                use_full = True
            plan["_use_full"] = use_full
            plan["_fallback"] = fallback_reason
            plan["_policy_reason"] = policy_reason
            plan["_llm_scope"] = llm_scope
            plan["_llm_queries"] = queries
            trace.add("shard", None,
                      {"doc_id": doc.document_id, "doc_title": doc.title,
                       "policy": "full" if use_full else "candidates",
                       "policy_reason": policy_reason,
                       "llm_scope": llm_scope,
                       "llm_queries": queries,
                       "fallback": fallback_reason,
                       "shards": len(plan["shards"]), "blocks": plan["blocks"],
                       "core_tokens": plan["core_tokens"],
                       "coverage": plan["coverage"]},
                      (time.perf_counter() - t0) * 1000)
            works.append(DocWork(doc=doc, nav=nav, plan=plan))

        # 4) 表格：extractive 走规则自动查值；LLM 模式只准备目录，由主模型提出查询
        t0 = time.perf_counter()
        numeric = None
        numeric_trace = {"triggered": False}
        numeric_by_doc: dict[str, dict] = {}
        catalog_text = ""
        if cfg.duckdb_enabled and not (history and len(history) > 2):
            try:
                if mode == "llm":
                    catalog_text = answerer.table_catalog(
                        self.tables(), [d.document_id for d in docs])
                    numeric_trace = {"triggered": False, "mode": "llm_catalog_only",
                                     "catalog_chars": len(catalog_text)}
                else:
                    numeric = self.tables().answer_numeric(
                        question, [d.document_id for d in docs] if multi else None)
            except Exception as exc:
                numeric_trace["error"] = f"{type(exc).__name__}: {exc}"
            if numeric and numeric.get("ok"):
                numeric_trace.update({"triggered": True, "kind": numeric["kind"],
                                      "sql": numeric.get("sql")})
                if multi and numeric["kind"] == "cross_doc":
                    for v in numeric["values"]:
                        doc = self.corpus.by_id(v["doc_id"])
                        ev = self._numeric_evidence(doc, numeric, value=v)
                        numeric_by_doc[v["doc_id"]] = {"numeric": v, "evidence": ev}
                elif not multi:
                    numeric_by_doc[docs[0].document_id] = {
                        "numeric": numeric,
                        "evidence": self._numeric_evidence(docs[0], numeric)}
                else:  # 多篇只命中一篇：只旁路那一篇
                    did = numeric.get("doc_id")
                    if did:
                        doc = self.corpus.by_id(did)
                        numeric_by_doc[did] = {
                            "numeric": numeric,
                            "evidence": self._numeric_evidence(doc, numeric)}
        trace.add("table", "DuckDB readonly + params",
                  {"catalog": len(self.tables().tables),
                   "doc_ids": [d.document_id for d in docs],
                   **numeric_trace,
                   "catalog_text": catalog_text,
                   "answer": numeric if numeric and numeric.get("ok") else None},
                  (time.perf_counter() - t0) * 1000,
                  status="ok" if numeric is None or numeric.get("ok") else "not_found")

        # 5) 每篇阅读（表格命中的文档旁路）
        for w in works:
            t0 = time.perf_counter()
            hit = numeric_by_doc.get(w.doc.document_id)
            if hit is not None and mode != "llm":
                w.evidence = [hit["evidence"]]
                w.numeric = hit["numeric"]
                read_note = "bypass_reader:table_lookup"
            else:
                w.evidence = read_plan(w.doc, w.plan,
                                       w.nav.terms["all_english"], self.weights())
                read_note = f"{len(w.evidence)} evidence"
            trace.add("read", "extractive material selection",
                      {"doc_id": w.doc.document_id, "doc_title": w.doc.title,
                       "note": read_note, "evidence": len(w.evidence),
                       "mode_note": ("材料筛选；最终回答由 LLM 完成"
                                     if mode == "llm" else ""),
                       "claims": [e.claim[:160] for e in w.evidence[:6]]},
                      (time.perf_counter() - t0) * 1000)

        evidence = [e for w in works for e in w.evidence]

        # 6) 预过滤（表格证据直接 supported，不加载语义模型）
        t0 = time.perf_counter()
        pmode = prefilter_mode or cfg.prefilter
        plain = [(e.claim, e.quote) for e in evidence if e.method != "table_lookup"]
        plain_screens = prefilter.screen(plain, pmode) if plain else []
        screens: list[ScreenResult] = []
        pi = 0
        for e in evidence:
            if e.method == "table_lookup":
                screens.append(ScreenResult("supported", 1.0, "table_lookup",
                                            "cell_value_from_sql"))
            else:
                screens.append(plain_screens[pi])
                pi += 1
        pstats = prefilter.stats(screens)
        trace.add("prefilter", f"{pmode} (lexical→model)",
                  {**pstats, "documents": len(docs),
                   "model_status": {
                       "minicheck": prefilter.model_status("minicheck"),
                       "nli": prefilter.model_status("nli")}},
                  (time.perf_counter() - t0) * 1000)

        # 7) 定向复核
        t0 = time.perf_counter()
        verdicts = []
        for ev, scr in zip(evidence, screens):
            v = verify_claim(ev.claim, [ev.quote] + self._supporting_quotes(ev, ev.doc_id),
                             scr)
            ev.verification_status = v["status"]
            verdicts.append({"evidence_id": ev.evidence_id,
                             "doc_id": ev.doc_id, **v})
        uncertain = [v for v in verdicts if v["status"] == "uncertain"]
        llm_verdicts = []
        if mode == "llm" and uncertain and llm.available(cfg):
            items = [{"id": v["evidence_id"], "claim": next(
                e.claim for e in evidence if e.evidence_id == v["evidence_id"]),
                "quote": next(e.quote for e in evidence
                              if e.evidence_id == v["evidence_id"])}
                for v in uncertain]
            try:
                llm_verdicts = llm.verify(cfg, items)
            except Exception as exc:
                llm_verdicts = [{"error": f"{type(exc).__name__}: {exc}"}]
        trace.add("verify", "targeted + Decimal",
                  {"documents": len(docs),
                   "verified": sum(1 for v in verdicts if v["status"] == "verified"),
                   "rejected": sum(1 for v in verdicts if v["status"] == "rejected"),
                   "uncertain": len(uncertain),
                   "llm_reviewed": len(llm_verdicts),
                   "verdicts": verdicts[:16]},
                  (time.perf_counter() - t0) * 1000)

        # 8) 综合：LLM 主答；抽取式 compose 仅作兜底
        t0 = time.perf_counter()
        idx = 0
        all_statements: list[dict] = []
        for w in works:
            n = len(w.evidence)
            w.verdicts = verdicts[idx:idx + n]
            idx += n
            for ev, v in zip(w.evidence, w.verdicts):
                if v["status"] != "verified":
                    continue
                st = {"text": ev.claim, "evidence_ids": [ev.evidence_id],
                      "type": "table_fact" if ev.method == "table_lookup" else "observed_fact",
                      "doc_id": w.doc.document_id,
                      "citations": {"block_id": ev.block_id, "page": ev.page,
                                    "section_id": ev.section_id}}
                w.statements.append(st)
                all_statements.append(st)
        if multi:
            fallback_answer = self._compose_multi(works, numeric)
        else:
            fallback_answer = self._compose(works[0].statements, numeric)
        answer = fallback_answer
        answer_source = "extractive"
        llm_payload = None
        degraded_reason = None

        if mode == "llm":
            if not llm.available(cfg):
                degraded_reason = "llm_unavailable: missing base_url/model/key"
            else:
                t_plan = time.perf_counter()
                ev_text, tag_to_eid, tag_meta = answerer.evidence_pack(self.corpus, works, question)
                docs_text = answerer.documents_text(ingest_docs)
                plan_res = answerer.plan(cfg, question, docs_text, ev_text, catalog_text)
                requests = (plan_res.get("parsed") or {}).get("calculations") or []
                if not isinstance(requests, list):
                    requests = []
                trace.add("llm_plan", "main model decides tool calls",
                          {"question": question,
                           "evidence_chars": len(ev_text),
                           "evidence_tags": len(tag_to_eid),
                           "catalog_chars": len(catalog_text),
                           "requested": requests,
                           "reason": (plan_res.get("parsed") or {}).get("reason"),
                           "prompt": plan_res.get("prompt"),
                           "raw": plan_res.get("raw"),
                           "usage": plan_res.get("usage"),
                           "error": plan_res.get("error")},
                          (time.perf_counter() - t_plan) * 1000,
                          status="ok" if plan_res.get("ok") else "fallback")

                t_calc = time.perf_counter()
                calc_results = answerer.run_calculations(
                    self.tables(), requests, [d.document_id for d in docs]) if requests else []
                calc_text = answerer.calculations_text(calc_results)
                trace.add("calc", "DuckDB executes LLM-requested lookups",
                          {"requests": requests, "results": calc_results,
                           "expression_lines": calc_text,
                           "ok": sum(1 for r in calc_results if r.get("ok")),
                           "failed": sum(1 for r in calc_results if not r.get("ok"))},
                          (time.perf_counter() - t_calc) * 1000,
                          status="ok" if all(r.get("ok") for r in calc_results) else
                          ("not_triggered" if not calc_results else "partial"))

                t_ans = time.perf_counter()
                conv_text = self.conversation_text(history)
                ans_res = answerer.answer(cfg, question, docs_text, ev_text, calc_text,
                                          conversation=conv_text)
                parsed = ans_res.get("parsed") or {}
                cite = answerer.citation_check(
                    str(parsed.get("answer") or ""), parsed, tag_to_eid,
                    {r["id"] for r in calc_results})
                if ans_res.get("ok") and str(parsed.get("answer") or "").strip():
                    answer = str(parsed["answer"]).strip()
                    answer_source = "llm"
                else:
                    degraded_reason = ("llm_answer_unparseable; extractive fallback"
                                       if ans_res.get("error") is None else
                                       f"llm_answer_error:{ans_res.get('error')}")
                trace.add("llm_answer", "main model answers from evidence + calculations",
                          {"question": question,
                           "calculation_tags": len(calc_results),
                           "citation_check": cite,
                           "parsed": parsed,
                           "prompt": ans_res.get("prompt"),
                           "raw": ans_res.get("raw"),
                           "usage": ans_res.get("usage"),
                           "error": ans_res.get("error")},
                          (time.perf_counter() - t_ans) * 1000,
                          status="ok" if answer_source == "llm" else "fallback")
                llm_payload = {
                    "model": ans_res.get("model") or plan_res.get("model"),
                    "available": True,
                    "answer_source": answer_source,
                    "degraded_reason": degraded_reason,
                    "plan": plan_res,
                    "calculations": calc_results,
                    "answer": ans_res,
                    "citation_check": cite,
                    "evidence_tag_map": tag_to_eid,
                    "evidence_tag_meta": tag_meta,
                }
        else:
            degraded_reason = "mode=extractive"

        trace.add("synthesize", f"answer by {answer_source}",
                  {"documents": len(docs),
                   "statements": len(all_statements),
                   "answer_source": answer_source,
                   "degraded_reason": degraded_reason,
                   "per_doc": [{"doc_id": w.doc.document_id,
                                "statements": len(w.statements)} for w in works],
                   "answer": answer[:1200]},
                  (time.perf_counter() - t0) * 1000)

        # 9) 覆盖门：每篇单独记账，再汇总
        t0 = time.perf_counter()
        per_doc_coverage = []
        for w in works:
            full_tokens = sum(b.tokens for b in w.doc.blocks
                              if b.searchable and b.section_path[:1] != ("References",))
            planned = w.plan["core_tokens"]
            bypass = w.doc.document_id in numeric_by_doc
            actual = 0 if bypass else planned
            cov = {"doc_id": w.doc.document_id, "title": w.doc.title,
                   "ok": w.plan["coverage"]["ok"],
                   "planned_tokens": planned, "read_tokens": actual,
                   "document_tokens": full_tokens,
                   "read_share": round(actual / max(1, full_tokens), 4),
                   "saved": round(1 - actual / max(1, full_tokens), 4),
                   "bypass_reader": bypass,
                   "blocks": w.plan["blocks"], "shards": len(w.plan["shards"]),
                   "policy": "full" if w.plan.get("_use_full") else "candidates",
                   "policy_reason": w.plan.get("_policy_reason"),
                   "llm_scope": w.plan.get("_llm_scope"),
                   "llm_queries": w.plan.get("_llm_queries") or [],
                   "fallback": w.plan.get("_fallback")}
            w.coverage = cov
            per_doc_coverage.append(cov)
            trace.add("coverage", "assert_coverage", cov,
                      (time.perf_counter() - t0) * 1000,
                      status="ok" if cov["ok"] else "failed")
        if multi:
            planned = sum(c["planned_tokens"] for c in per_doc_coverage)
            actual = sum(c["read_tokens"] for c in per_doc_coverage)
            full_tokens = sum(c["document_tokens"] for c in per_doc_coverage)
            coverage = {"ok": all(c["ok"] for c in per_doc_coverage),
                        "documents": len(per_doc_coverage),
                        "planned_tokens": planned, "read_tokens": actual,
                        "document_tokens": full_tokens,
                        "read_share": round(actual / max(1, full_tokens), 4),
                        "saved": round(1 - actual / max(1, full_tokens), 4),
                        "bypass_reader": all(c["bypass_reader"] for c in per_doc_coverage),
                        "policy": "multi", "fallback": None,
                        "llm_scopes": {c["doc_id"]: c.get("llm_scope")
                                       for c in per_doc_coverage},
                        "per_doc": per_doc_coverage}
            trace.add("coverage", "assert_coverage (all documents)",
                      coverage, (time.perf_counter() - t0) * 1000,
                      status="ok" if coverage["ok"] else "failed")
        else:
            coverage = dict(per_doc_coverage[0])

        if mode == "llm":
            cite_ok = ((llm_payload or {}).get("citation_check") or {}).get("ok", False)
            status = ("succeeded" if answer_source == "llm" and answer.strip()
                      and cite_ok and coverage["ok"] else "partial")
        elif multi:
            status = ("succeeded" if all(w.statements and w.coverage.get("ok", True)
                                         for w in works) else "partial")
        else:
            status = ("succeeded" if works[0].statements
                      and works[0].plan["coverage"]["ok"] else "partial")

        # 10) 压缩（多轮历史才可能触发）
        t0 = time.perf_counter()
        hist = list(history or [])
        hist.append(Message("user", question, meta={
            "task": question,
            "constraints": (session_state or {}).get("constraints", [])}))
        hist.append(Message("assistant", answer, meta={
            "decision": f"status={status}; statements={len(all_statements)}; "
                        f"documents={len(docs)}",
            "evidence": [{"evidence_id": e.evidence_id, "doc_id": e.doc_id,
                          "page": e.page, "block_id": e.block_id, "claim": e.claim,
                          "verification_status": e.verification_status}
                         for e in evidence if e.verification_status == "verified"],
            "state": f"read {coverage['read_tokens']}/{coverage['document_tokens']} "
                     f"tokens across {len(docs)} doc(s), policy={coverage['policy']}"}))
        hist, compaction = self.compactor.compact(hist)
        trace.add("compact", "SmartDoc compaction",
                  compaction.to_dict(), (time.perf_counter() - t0) * 1000,
                  status="ok" if compaction.triggered else "not_triggered")

        result = {
            "question": question,
            "doc_id": docs[0].document_id if not multi else None,
            "doc_ids": [d.document_id for d in docs],
            "doc_title": docs[0].title if not multi else f"{len(docs)} documents",
            "documents": ingest_docs,
            "multi_doc": multi,
            "mode": mode,
            "answer_source": answer_source,
            "degraded_reason": degraded_reason,
            "status": status,
            "answer": answer,
            "statements": all_statements,
            "numeric": numeric,
            "calculations": (llm_payload or {}).get("calculations") or [],
            "llm": llm_payload,
            "llm_route": route_payload,
            "navigation": works[0].nav.to_dict() if not multi else [w.nav.to_dict() for w in works],
            "plan": (works[0].plan if not multi else [w.plan for w in works]),
            "per_document": [{
                "doc_id": w.doc.document_id, "title": w.doc.title,
                "blocks": len(w.doc.blocks), "sections": len(w.doc.sections),
                "tokens": w.doc.tokens,
                "coverage": w.coverage,
                "numeric": w.numeric,
                "evidence_count": len(w.evidence),
                "statements": w.statements,
                "status": ("succeeded" if w.statements and w.coverage.get("ok")
                           else "partial"),
            } for w in works],
            "coverage": coverage,
            "prefilter": pstats,
            "verdicts": verdicts,
            "llm_verdicts": llm_verdicts,
            "compaction": compaction.to_dict(),
            "trace": trace.entries,
            "messages": [m.to_dict() for m in hist],
            "elapsed_ms": round((time.perf_counter() - t_all) * 1000, 1),
        }
        return result

    def conversation_text(self, history: list[Message] | None, limit: int = 8000) -> str:
        """把此前轮次压成对话上下文（先走 SmartDoc compaction，再脱去 E/C 编号）。

        历史只用于理解指代，不进证据包；超阈值时由 Compactor 按既定策略压缩。
        """
        hist = [m for m in (history or []) if (m.content or "").strip()]
        if not hist:
            return ""
        hist, _ = self.compactor.compact(hist)
        lines = []
        for m in hist:
            role = {"user": "用户", "assistant": "助手"}.get(m.role, "系统")
            text = re.sub(r"\[[EC]\d+\]", "", m.content or "")
            text = re.sub(r"\s+", " ", text).strip()
            if text:
                lines.append(f"{role}: {text}")
        return "\n".join(lines)[-limit:]

    # ---------------------------------------------------------- pieces
    def _supporting_quotes(self, ev: Evidence, doc_id: str) -> list[str]:
        doc = self.corpus.by_id(doc_id)
        if not ev.block_id or ev.block_id not in doc._by_id:
            return []
        return [doc.block(ev.block_id).text]

    def _numeric_evidence(self, doc: Document, numeric: dict,
                          value: dict | None = None) -> Evidence:
        if value is not None:  # 跨文档：一篇一个值
            cell = value["cells"][0]
            quote = (f"{cell['caption']} | {cell['row_label']} | "
                      f"{cell['header']} = {cell['value']}")
            claim = (f"{numeric['metric'].upper()} of {numeric['tracker']} on "
                     f"{value['dataset']} in {doc.title} is {value['value']}.")
            block_id, page = cell["block_id"], cell["page"]
        elif numeric["kind"] == "cell":
            cell = numeric["cells"][0]
            quote = (f"{cell['caption']} | {cell['row_label']} | "
                      f"{cell['header']} = {cell['value']}")
            claim = (f"{numeric['metric'].upper()} of {numeric['tracker']} on "
                     f"{numeric['dataset']} is {cell['value']}.")
            block_id, page = cell["block_id"], cell["page"]
        else:
            v1, v2 = numeric["values"]
            c1, c2 = v1["cells"][0], v2["cells"][0]
            quote = (f"{c1['caption']} | {c1['row_label']} | {c1['header']} = {c1['value']}; "
                      f"{c2['caption']} | {c2['row_label']} | {c2['header']} = {c2['value']}")
            claim = (f"{numeric['metric'].upper()} of {numeric['tracker']} is "
                     f"{c1['value']} on {v1['dataset']} and {c2['value']} on "
                     f"{v2['dataset']}, a difference of {numeric['difference']}.")
            block_id = v1["cells"][0]["block_id"]
            page = v1["cells"][0]["page"]
        h = hashlib.sha1((doc.document_id + quote).encode()).hexdigest()[:12]
        return Evidence(
            evidence_id=f"ev_{h}", doc_id=doc.document_id,
            block_id=block_id, section_id="", page=page,
            claim=claim, quote=quote, start=0, end=len(quote),
            score=1.0, method="table_lookup")

    def _compose(self, statements: list[dict], numeric: dict | None) -> str:
        if not statements:
            return "未能在所选范围内找到可验证的证据。"
        lines = []
        for st in statements[:6]:
            cit = st["citations"]
            lines.append(f"- {st['text']}（p{cit['page']} · {cit['block_id']}）")
        return "\n".join(lines)

    def _compose_multi(self, works: list[DocWork], numeric: dict | None) -> str:
        lines: list[str] = []
        if numeric and numeric.get("kind") == "cross_doc":
            vals = numeric["values"]
            parts = []
            for v in vals:
                doc = self.corpus.by_id(v["doc_id"])
                cell = v["cells"][0]
                parts.append(f"{v['value']}（{doc.title}，p{cell['page']}）")
            hi = self.corpus.by_id(numeric["highest"]).title
            lines.append(
                f"- {numeric['metric'].upper()} of {numeric['tracker']} on "
                f"{numeric['dataset']}: " + "；".join(parts) +
                f"。最高为 {hi}，极差 {numeric['difference']}。")
        if not any(w.statements for w in works):
            return "未能在所选文档范围内找到可验证的证据。"
        for w in works:
            lines.append(f"\n【{w.doc.title}】")
            if not w.statements:
                lines.append("- 候选范围内没有可验证证据。")
                continue
            for st in w.statements[:4]:
                cit = st["citations"]
                lines.append(f"- {st['text']}（p{cit['page']} · {cit['block_id']}）")
        return "\n".join(lines).strip()