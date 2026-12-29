"""MCP stdio 服务：DeepSeek harness 的文档材料层。

协议：newline-delimited JSON-RPC 2.0（MCP stdio 传输）。
stdout 只写协议消息；日志写 stderr。

两种用法并存：
- harness 原生：模型自己用 combine_ingest → combine_catalog →
  combine_search / combine_read_section / combine_query_tables 取证；
- 一条龙：combine_ask 内部跑完整 pipeline（路由/覆盖/预过滤/DuckDB/作答），
  适合总结和多文档对比。

会话（语料）按 session_id 隔离：combine_ingest 新建会话并落盘到
harness_sessions/<sid>/，后续工具都接受可选 session_id；省略时用默认
语料（COMBINE_CORPUS）。上传路径仅允许在 COMBINE_INGEST_ROOTS 下。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__
from .config import Config
from .duckdb_tool import validate
from .ingest import ingest_uploads
from .navigation import navigate
from .pipeline import Pipeline, Trace
from .session import Session

PERSONA_PATH = Path(__file__).with_name("persona.md")

ROOT = Path(__file__).resolve().parent
HARNESS_ROOT = Path(os.environ.get(
    "COMBINE_HARNESS_ROOT", str(ROOT / "harness_sessions"))).resolve()
INBOX = Path(os.environ.get("COMBINE_INBOX", str(ROOT / "inbox"))).resolve()
# DSH 网页上传的附件按内容寻址存放在这里：v1/files/<前两位>/<sha256>/<原名>
ATTACH_ROOT = Path(os.environ.get(
    "DSH_ATTACH_ROOT",
    "/home/user/agent/DSH/home/attachments/v1/files")).resolve()
INGEST_ROOTS = [Path(p).resolve() for p in os.environ.get(
    "COMBINE_INGEST_ROOTS",
    f"{INBOX}:/home/user/agent/DSH/workspace:/home/user/agent/cc").split(":") if p]
if ATTACH_ROOT not in INGEST_ROOTS:
    INGEST_ROOTS.append(ATTACH_ROOT)
ALLOWED_SUFFIX = {".pdf", ".docx", ".txt", ".md"}
MAX_FILES = 20
MAX_BYTES = 80 * 1024 * 1024
MAX_SESSIONS_LISTED = 50

TOOLS = [
    {
        "name": "combine_ingest",
        "description": "把 PDF/DOCX/TXT/MD 解析成一个新的文档会话（语料）。"
                       "三种输入任选：attachment_ids（用户消息里 [file] 附件的 "
                       "attachmentId，如 sha256:...，最省事）；paths（workspace / inbox / "
                       "DSH 附件库内的文件路径）；都不给时入库 COMBINE_INBOX。"
                       "返回 session_id 与文档目录；之后的工具用 session_id 引用。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paths": {"type": "array", "items": {"type": "string"},
                          "description": "文件绝对路径或相对 workspace 的路径"},
                "attachment_ids": {"type": "array", "items": {"type": "string"},
                                   "description": "用户消息中 file 附件的 attachmentId"},
            },
        },
    },
    {
        "name": "combine_sessions",
        "description": "列出已入库的文档会话（session_id、标题、文档数、时间）。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "combine_catalog",
        "description": "列出会话内的文档（标题/块数/章节数/token）与表格目录"
                       "（caption/数据集/行列数）。回答前先看它，确定有哪些文档和可查的表；"
                       "需要章节 id 时再传 include_sections=true。",
        "inputSchema": {
            "type": "object",
            "properties": {"session_id": {"type": "string"},
                           "include_sections": {"type": "boolean"}},
        },
    },
    {
        "name": "combine_search",
        "description": "候选导航：返回相关章节与命中词，不读正文。用于定位，不是证据。",
        "inputSchema": {
            "type": "object",
            "properties": {"session_id": {"type": "string"},
                           "query": {"type": "string"},
                           "doc_id": {"type": "string"},
                           "limit": {"type": "integer"}},
            "required": ["query"],
        },
    },
    {
        "name": "combine_read_section",
        "description": "读取一个章节的原文（按 token 预算截断）。回答里的事实句要引用"
                       "这里的 block_id 与页码。",
        "inputSchema": {
            "type": "object",
            "properties": {"session_id": {"type": "string"},
                           "doc_id": {"type": "string"},
                           "section_id": {"type": "string"},
                           "max_tokens": {"type": "integer"}},
            "required": ["doc_id", "section_id"],
        },
    },
    {
        "name": "combine_query_tables",
        "description": "对已抽取表格执行只读、参数化 SQL。只允许单条 SELECT/WITH；"
                       "表结构 tables(...) / cells(...)，数值列用 value_num。",
        "inputSchema": {
            "type": "object",
            "properties": {"session_id": {"type": "string"},
                           "sql": {"type": "string"},
                           "params": {"type": "array", "items": {}}},
            "required": ["sql"],
        },
    },
    {
        "name": "combine_ask",
        "description": "一条龙作答：内部完成文档路由、覆盖式阅读、预过滤、DuckDB 计算、"
                       "LLM 作答和引用校验，返回答案+证据+覆盖统计。"
                       "总结/对比/数值题优先用它；单点细读可用上面的分步工具。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "question": {"type": "string"},
                "doc_ids": {"type": "array", "items": {"type": "string"},
                            "description": "显式限定文档；省略由 agent 路由"},
            },
            "required": ["question"],
        },
    },
]


@dataclass
class Bundle:
    session_id: str
    root: Path
    pipeline: Pipeline
    session: Session
    meta: dict = field(default_factory=dict)


def _new_session_id() -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return f"hs-{stamp}-{int(time.time() * 1000) % 1000:03d}"


def _inside(path: Path) -> bool:
    return any(path == r or r in path.parents for r in INGEST_ROOTS)


ATTACH_ID_RE = re.compile(r"^(?:sha256:)?([0-9a-f]{64})$", re.I)


def _attachment_files(ids: list[str]) -> list[Path]:
    """attachmentId → DSH 附件库里的原文件（只认 PDF/DOCX/TXT/MD）。"""
    out: list[Path] = []
    for raw in ids:
        m = ATTACH_ID_RE.match(str(raw).strip())
        if not m:
            raise ValueError(f"invalid attachmentId {raw!r}（应形如 sha256:<64 hex>）")
        hexid = m.group(1).lower()
        folder = ATTACH_ROOT / hexid[:2] / hexid
        if not folder.is_dir():
            raise ValueError(f"attachment not found: {raw}")
        files = [p for p in sorted(folder.iterdir())
                 if p.is_file() and p.suffix.lower() in ALLOWED_SUFFIX]
        if not files:
            raise ValueError(f"attachment has no supported document: {raw}")
        out.extend(files)
    return out


def _evidence_cards(result: dict) -> list[dict]:
    llm = result.get("llm") or {}
    meta = llm.get("evidence_tag_meta") or {}
    used = set((llm.get("citation_check") or {}).get("used_in_text") or [])
    cards = []
    for tag in sorted(meta, key=lambda x: int(x[1:])):
        m = meta[tag]
        cards.append({"tag": tag, "used": tag in used,
                      "doc_id": m.get("doc_id"), "doc_title": m.get("doc_title"),
                      "block_id": m.get("block_id"), "page": m.get("page"),
                      "section_id": m.get("section_id"),
                      "verification": m.get("verification"),
                      "quote": m.get("quote")})
    return cards


class Server:
    def __init__(self, cfg):
        self.cfg = cfg
        self.bundles: dict[str, Bundle] = {}
        self.persona = PERSONA_PATH.read_text(encoding="utf-8")
        HARNESS_ROOT.mkdir(parents=True, exist_ok=True)
        INBOX.mkdir(parents=True, exist_ok=True)

    # ---------------------------------------------------------- bundles
    def _default_bundle(self) -> Bundle:
        key = "default"
        if key not in self.bundles:
            pipeline = Pipeline(self.cfg)
            self.bundles[key] = Bundle(
                session_id="default", root=self.cfg.corpus, pipeline=pipeline,
                session=Session(pipeline),
                meta={"docs": [{"doc_id": d.document_id, "title": d.title}
                               for d in pipeline.corpus.documents]})
        return self.bundles[key]

    def _bundle(self, session_id: str | None) -> Bundle:
        if not session_id or session_id == "default":
            return self._default_bundle()
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", session_id):
            raise ValueError(f"invalid session_id {session_id!r}")
        if session_id in self.bundles:
            return self.bundles[session_id]
        root = HARNESS_ROOT / session_id
        meta_file = root / "session.json"
        if not meta_file.is_file():
            raise ValueError(f"unknown session {session_id}; call combine_sessions "
                             "or combine_ingest first")
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        pipeline = Pipeline(Config(corpus=root))
        bundle = Bundle(session_id=session_id, root=root, pipeline=pipeline,
                        session=Session(pipeline), meta=meta)
        self.bundles[session_id] = bundle
        # 每个会话持有语料 + DuckDB 内存表；只缓存最近几个，避免长进程涨内存。
        while len(self.bundles) > 4:
            oldest = next(k for k in self.bundles if k != "default")
            self.bundles.pop(oldest, None)
        return bundle

    # ---------------------------------------------------------- ingest
    def _resolve_inputs(self, paths: list[str] | None,
                        attachment_ids: list[str] | None = None) -> list[Path]:
        files: list[Path] = []
        if attachment_ids:
            files.extend(_attachment_files(attachment_ids))
        if paths:
            out: list[Path] = []
            for raw in paths:
                p = Path(str(raw)).expanduser()
                if not p.is_absolute():
                    base = Path("/home/user/agent/DSH/workspace")
                    p = base / p
                p = p.resolve()
                if not _inside(p):
                    raise ValueError(f"path outside ingest roots: {p}")
                if p.is_dir():
                    out.extend(sorted(x for x in p.rglob("*") if x.is_file()
                                      and x.suffix.lower() in ALLOWED_SUFFIX))
                elif p.is_file():
                    if p.suffix.lower() not in ALLOWED_SUFFIX:
                        raise ValueError(f"unsupported file type: {p.name}")
                    out.append(p)
                else:
                    raise ValueError(f"no such path: {p}")
            files.extend(out)
        if not files and not paths and not attachment_ids:
            files = sorted(x for x in INBOX.iterdir()
                           if x.is_file() and x.suffix.lower() in ALLOWED_SUFFIX)
        files = list(dict.fromkeys(files))
        if not files:
            raise ValueError(f"no ingestible files; drop PDF/DOCX/TXT/MD into {INBOX}")
        if len(files) > MAX_FILES:
            raise ValueError(f"too many files ({len(files)} > {MAX_FILES})")
        return files

    def ingest(self, paths: list[str] | None,
               attachment_ids: list[str] | None = None) -> dict:
        files = self._resolve_inputs(paths, attachment_ids)
        payload: list[tuple[str, bytes]] = []
        for p in files:
            if p.stat().st_size > MAX_BYTES:
                raise ValueError(f"{p.name} exceeds 80 MB")
            payload.append((p.name, p.read_bytes()))
        sid = _new_session_id()
        root = HARNESS_ROOT / sid
        root.mkdir(parents=True, exist_ok=False)
        result = ingest_uploads(
            payload, root,
            source_names={name: str(p) for (name, _), p in zip(payload, files)})
        good = [d for d in result.get("docs", []) if d.get("ok")]
        if not good:
            shutil.rmtree(root, ignore_errors=True)
            raise ValueError("all files failed to parse: " + json.dumps(
                result.get("docs"), ensure_ascii=False))
        result["session_id"] = sid
        (root / "session.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        bundle = self._bundle(sid)
        return {
            "session_id": sid,
            "documents": [{"doc_id": d.document_id, "title": d.title,
                           "blocks": len(d.blocks), "sections": len(d.sections),
                           "tokens": d.tokens}
                          for d in bundle.pipeline.corpus.documents],
            "ingest": [{k: d.get(k) for k in
                        ("filename", "ok", "doc_id", "title", "format", "pages",
                         "blocks", "tables", "elapsed_ms", "error")}
                       for d in result.get("docs", [])],
            "warnings": result.get("warnings") or [],
        }

    def sessions(self) -> dict:
        out = []
        if self.cfg.corpus.is_dir():
            try:
                pipe = self._default_bundle().pipeline
                out.append({"session_id": "default", "title": "默认语料",
                            "root": str(self.cfg.corpus),
                            "documents": [
                                {"doc_id": d.document_id, "title": d.title}
                                for d in pipe.corpus.documents]})
            except Exception as exc:
                out.append({"session_id": "default",
                            "error": f"{type(exc).__name__}: {exc}"})
        rows = []
        for meta_file in sorted(HARNESS_ROOT.glob("*/session.json"),
                                key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except Exception:
                continue
            rows.append({
                "session_id": meta.get("session_id") or meta_file.parent.name,
                "created": time.strftime(
                    "%Y-%m-%dT%H:%M:%S",
                    time.localtime(meta_file.stat().st_mtime)),
                "documents": [{"doc_id": d.get("doc_id"), "title": d.get("title")}
                              for d in meta.get("docs", []) if d.get("ok")]})
        return {"sessions": out + rows[:MAX_SESSIONS_LISTED],
                "harness_root": str(HARNESS_ROOT), "inbox": str(INBOX)}

    # ---------------------------------------------------------- dispatch
    def handle(self, msg: dict) -> dict | None:
        method = msg.get("method")
        mid = msg.get("id")
        if method is None:  # 通知
            return None
        try:
            if method == "initialize":
                return self._ok(mid, {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}, "resources": {}},
                    "serverInfo": {"name": "combine-agent", "version": __version__},
                    "instructions": self.persona,
                })
            if method in ("notifications/initialized", "initialized"):
                return None
            if method == "ping":
                return self._ok(mid, {})
            if method == "tools/list":
                return self._ok(mid, {"tools": TOOLS})
            if method == "tools/call":
                params = msg.get("params") or {}
                return self._ok(mid, self._call_tool(params.get("name"),
                                                    params.get("arguments") or {}))
            if method == "resources/list":
                return self._ok(mid, {"resources": [{
                    "uri": "combine://persona", "name": "persona",
                    "description": "固定的文档处理工作流与禁止事项",
                    "mimeType": "text/markdown"}]})
            if method == "resources/read":
                uri = (msg.get("params") or {}).get("uri")
                if uri != "combine://persona":
                    return self._err(mid, -32602, f"unknown resource {uri}")
                return self._ok(mid, {"contents": [{
                    "uri": "combine://persona", "mimeType": "text/markdown",
                    "text": self.persona}]})
            return self._err(mid, -32601, f"unknown method {method}")
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            return self._err(mid, -32000, f"{type(exc).__name__}: {exc}")

    def _call_tool(self, name: str | None, args: dict) -> dict:
        sid = args.get("session_id")
        if name == "combine_ingest":
            payload = self.ingest(args.get("paths"), args.get("attachment_ids"))
        elif name == "combine_sessions":
            payload = self.sessions()
        elif name == "combine_catalog":
            bundle = self._bundle(sid)
            pipe = bundle.pipeline
            want_sections = bool(args.get("include_sections"))
            docs = []
            for d in pipe.corpus.documents:
                row = {"doc_id": d.document_id, "title": d.title,
                       "blocks": len(d.blocks), "sections": len(d.sections),
                       "tokens": d.tokens}
                if want_sections:
                    row["section_list"] = [
                        {"section_id": s.section_id, "title": s.title,
                         "path": list(s.path), "role": s.role, "tokens": s.tokens}
                        for s in d.sections]
                docs.append(row)
            payload = {
                "session_id": bundle.session_id,
                "documents": docs,
                "tables": pipe.tables().catalog(),
                "schema": pipe.tables().schema(),
            }
        elif name == "combine_search":
            bundle = self._bundle(sid)
            pipe = bundle.pipeline
            doc = pipe.select_document(args["query"], args.get("doc_id"), Trace())
            nav = navigate(pipe.corpus, doc, args["query"], pipe.cfg, pipe.index_dir)
            payload = nav.to_dict()
            limit = int(args.get("limit") or 8)
            payload["candidates"] = payload["candidates"][:limit]
            payload["session_id"] = bundle.session_id
        elif name == "combine_read_section":
            bundle = self._bundle(sid)
            doc = bundle.pipeline.corpus.by_id(args["doc_id"])
            sec = doc.section(args["section_id"])
            budget = int(args.get("max_tokens") or 4000)
            parts, used, cut = [], 0, False
            for bid in sec.block_ids:
                b = doc.block(bid)
                if not b.searchable:
                    continue
                if used + b.tokens > budget:
                    cut = True
                    break
                parts.append(f"[{b.block_id}] p{b.page_index}\n{b.text}")
                used += b.tokens
            payload = {"session_id": bundle.session_id,
                       "doc_id": doc.document_id, "section_id": sec.section_id,
                       "title": sec.title, "path": list(sec.path),
                       "role": sec.role, "tokens": used, "truncated": cut,
                       "text": "\n\n".join(parts)}
        elif name == "combine_query_tables":
            bundle = self._bundle(sid)
            sql = validate(args["sql"])
            res = bundle.pipeline.tables().query(sql, args.get("params") or [])
            payload = res.to_dict()
            payload["session_id"] = bundle.session_id
        elif name == "combine_ask":
            bundle = self._bundle(sid)
            r = bundle.session.ask(args["question"], doc_ids=args.get("doc_ids"))
            payload = {
                "session_id": bundle.session_id,
                "status": r["status"], "answer": r["answer"],
                "answer_source": r.get("answer_source"),
                "degraded_reason": r.get("degraded_reason"),
                "doc_ids": r["doc_ids"], "multi_doc": r["multi_doc"],
                "coverage": r["coverage"], "per_document": r.get("per_document"),
                "calculations": r.get("calculations") or [],
                "evidence": _evidence_cards(r),
                "citation_check": (r.get("llm") or {}).get("citation_check"),
                "llm_route": r.get("llm_route"),
                "elapsed_ms": r.get("elapsed_ms"),
                "turn": r["turn"],
                "trace": [{"node": t["node"], "tool": t["tool"], "ms": t["ms"],
                           "status": t["status"]} for t in r["trace"]],
            }
        else:
            raise ValueError(f"unknown tool {name}")
        return {"content": [{"type": "text",
                             "text": json.dumps(payload, ensure_ascii=False,
                                                default=str)}],
                "isError": False}

    @staticmethod
    def _ok(mid, result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    @staticmethod
    def _err(mid, code, message):
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code,
                                                       "message": message}}


def serve(cfg) -> None:
    server = Server(cfg)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            resp = {"jsonrpc": "2.0", "id": None,
                    "error": {"code": -32700, "message": f"parse error: {exc}"}}
        else:
            resp = server.handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()