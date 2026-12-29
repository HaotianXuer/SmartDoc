"""上传即问的交互式 demo。

- 浏览器上传 PDF/DOCX/TXT/MD（可多文件）
- 每个会话一个独立语料目录：`webdemo_sessions/<session_id>/papers/...`
- 问问题时复用 combine_agent 原链路：scope → ingest/toc → navigate →
  shard/assert_coverage → read → prefilter → verify → llm_plan → calc →
  llm_answer → coverage → compact
- 返回完整 trace（每步输入/输出/工具/耗时）+ 证据 + 计算 + 原始 prompt/响应

本服务只做“会话封装 + 逐步展示”，不复制 pipeline 逻辑。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse

from .config import ROOT, Config
from .corpus import load_corpus
from .ingest import ingest_uploads
from .pipeline import Pipeline

SESSION_ROOT = Path(os.environ.get(
    "COMBINE_WEBDEMO_ROOT", str(ROOT / "webdemo_sessions")))
MAX_FILES = 12
MAX_BYTES = 80 * 1024 * 1024
SID_RE = re.compile(r"^s_[0-9]{8}-[0-9]{6}_[a-f0-9]{6}$")

app = FastAPI(title="combine_agent upload demo", docs_url=None, redoc_url=None)

_pipelines: dict[str, Pipeline] = {}
_locks: dict[str, threading.Lock] = {}
_registry_lock = threading.Lock()


# ------------------------------------------------------------------ session
def _session_dir(sid: str) -> Path:
    if not SID_RE.fullmatch(sid or ""):
        raise HTTPException(status_code=400, detail="非法 session id")
    d = (SESSION_ROOT / sid).resolve()
    if SESSION_ROOT.resolve() not in d.parents:
        raise HTTPException(status_code=400, detail="非法 session 路径")
    return d


def _read_session(sid: str) -> dict:
    d = _session_dir(sid)
    meta_file = d / "session.json"
    if not meta_file.is_file():
        raise HTTPException(status_code=404, detail="会话不存在")
    return json.loads(meta_file.read_text(encoding="utf-8"))


def _with_corpus_stats(meta: dict) -> dict:
    """补上章节数/token 数；load_corpus 有 lru_cache，重复打开很便宜。"""
    try:
        corpus = load_corpus(_session_dir(meta["session_id"]))
        by_id = {d.document_id: d for d in corpus.documents}
        for doc in meta.get("docs", []):
            cdoc = by_id.get(doc.get("doc_id"))
            if cdoc is not None:
                doc["sections"] = len(cdoc.sections)
                doc["tokens"] = cdoc.tokens
                doc["title"] = cdoc.title
    except Exception as exc:
        meta.setdefault("warnings", []).append(f"corpus reload: {exc}")
    return meta


def _new_session_id() -> str:
    return "s_" + time.strftime("%Y%m%d-%H%M%S") + "_" + uuid.uuid4().hex[:6]


def _list_sessions() -> list[dict]:
    out = []
    if not SESSION_ROOT.is_dir():
        return out
    for p in SESSION_ROOT.iterdir():
        if not p.is_dir() or not SID_RE.fullmatch(p.name):
            continue
        f = p / "session.json"
        if not f.is_file():
            continue
        try:
            m = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        m["session_id"] = p.name
        m["docs"] = [{k: d.get(k) for k in
                      ("doc_id", "ok", "filename", "title", "format", "pages",
                       "blocks", "tables", "elapsed_ms", "error")}
                     for d in m.get("docs", [])]
        out.append(m)
    out.sort(key=lambda m: m.get("created_at", ""), reverse=True)
    return out


def _get_pipeline(sid: str) -> Pipeline:
    with _registry_lock:
        pipe = _pipelines.get(sid)
        if pipe is None:
            pipe = Pipeline(Config(corpus=_session_dir(sid)))
            _pipelines[sid] = pipe
    return pipe


def _lock_for(sid: str) -> threading.Lock:
    with _registry_lock:
        return _locks.setdefault(sid, threading.Lock())


# ------------------------------------------------------------------ trace
def _clean_detail(detail: dict) -> dict:
    """去掉 trace 里重复的大 prompt，单独放到 input/output 面板。"""
    return {k: v for k, v in (detail or {}).items()
            if k not in ("prompt", "raw")}


def _step_inputs(result: dict, meta: dict) -> dict[str, dict]:
    """每步“实际输入”的简明快照；复杂内容仍在 detail.prompt 里。"""
    q = result.get("question")
    docs = result.get("documents") or []
    doc_ids = result.get("doc_ids") or []
    trace = result.get("trace") or []
    navs = [t["detail"] for t in trace if t["node"] == "navigate"]
    shards = [t["detail"] for t in trace if t["node"] == "shard"]
    reads = [t["detail"] for t in trace if t["node"] == "read"]
    ev_tags = ((result.get("llm") or {}).get("evidence_tag_meta") or {})
    calcs = result.get("calculations") or []
    return {
        "scope": {"question": q,
                  "available_documents": [{"doc_id": d.get("doc_id"),
                                           "title": d.get("title")}
                                          for d in meta.get("docs", [])
                                          if d.get("ok")],
                  "explicit_doc_ids": doc_ids or None},
        "ingest": {"doc_ids": doc_ids, "documents": docs,
                   "source": "papers/*/blocks.jsonl"},
        "toc": {"doc_ids": doc_ids},
        "llm_route": {"question": q,
                      "documents": [{"doc_id": d.get("doc_id"),
                                     "title": d.get("title"),
                                     "sections": d.get("sections"),
                                     "tokens": d.get("tokens")}
                                    for d in docs],
                      "input": "章节目录（不含正文）；由主模型选择 full / candidates 并给检索词"},
        "navigate": {"question": q, "documents": doc_ids,
                     "backend": "FTS5/BM25 + term rewrite + RRF (dense off)",
                     "candidate_policy": "章节聚合，摘要/结论强制纳入"},
        "shard": {"navigation": [{"doc_id": n.get("doc_id"),
                                  "candidates": len(n.get("candidates") or []),
                                  "escalate": n.get("escalate")}
                                 for n in navs],
                  "raw_limit": 6000, "overlap_blocks": 1},
        "table": {"question": q, "doc_ids": doc_ids, "mode": result.get("mode"),
                  "catalog": "只准备表格目录；是否查询由主模型决定"},
        "read": {"shards": [{"doc_id": s.get("doc_id"),
                             "shards": s.get("shards"),
                             "core_tokens": s.get("core_tokens")}
                            for s in shards],
                 "reader": "extractive material selection"},
        "prefilter": {"claims": [c for r in reads for c in (r.get("claims") or [])],
                      "mode": "auto（lexical → MiniCheck / NLI）"},
        "verify": {"claims": [c for r in reads for c in (r.get("claims") or [])],
                   "target": "only uncertain；table_lookup 直接 supported"},
        "llm_plan": {"question": q, "documents": docs,
                     "evidence_tags": len(ev_tags),
                     "catalog_chars": next((t["detail"].get("catalog_chars")
                                            for t in trace
                                            if t["node"] == "llm_plan"), None),
                     "prompt": "见 detail.prompt"},
        "calc": {"requests": next((t["detail"].get("requests") for t in trace
                                   if t["node"] == "calc"), [])},
        "llm_answer": {"question": q, "evidence_tags": len(ev_tags),
                       "calculations": len(calcs),
                       "prompt": "见 detail.prompt"},
        "synthesize": {"answer_source": result.get("answer_source"),
                       "calculations": len(calcs),
                       "evidence_tags": len(ev_tags)},
        "coverage": {"per_document": result.get("per_document")},
        "compact": {"messages": len(result.get("messages") or []),
                    "context_window": 32768},
    }


def _build_steps(result: dict, meta: dict) -> list[dict]:
    inputs = _step_inputs(result, meta)
    steps = []
    for i, entry in enumerate(result.get("trace") or [], 1):
        detail = entry.get("detail") or {}
        steps.append({
            "i": i, "node": entry.get("node"), "status": entry.get("status"),
            "ms": entry.get("ms"), "tool": entry.get("tool"),
            "competitors": entry.get("competitors") or [],
            "input": inputs.get(entry.get("node"), {}),
            "output": _clean_detail(detail),
            "prompt": detail.get("prompt"),
            "raw": detail.get("raw"),
            "parsed": detail.get("parsed"),
            "usage": detail.get("usage"),
        })
    return steps


def _evidence_cards(result: dict) -> list[dict]:
    llm = result.get("llm") or {}
    meta = llm.get("evidence_tag_meta") or {}
    cite = llm.get("citation_check") or {}
    used = set(cite.get("used_in_text") or [])
    cards = []
    for tag in sorted(meta, key=lambda x: int(x[1:])):
        m = meta[tag]
        cards.append({"tag": tag, "used": tag in used, **m})
    return cards


def _result_payload(result: dict, meta: dict) -> dict:
    return {
        "ok": True,
        "session_id": meta.get("session_id"),
        "question": result.get("question"),
        "status": result.get("status"),
        "answer": result.get("answer"),
        "answer_source": result.get("answer_source"),
        "degraded_reason": result.get("degraded_reason"),
        "doc_ids": result.get("doc_ids"),
        "documents": result.get("documents"),
        "multi_doc": result.get("multi_doc"),
        "mode": result.get("mode"),
        "elapsed_ms": result.get("elapsed_ms"),
        "coverage": result.get("coverage"),
        "per_document": result.get("per_document"),
        "calculations": result.get("calculations") or [],
        "evidence": _evidence_cards(result),
        "citation_check": (result.get("llm") or {}).get("citation_check"),
        "llm": {k: v for k, v in (result.get("llm") or {}).items()
                if k not in ("plan", "answer", "evidence_tag_map",
                             "evidence_tag_meta")},
        "llm_route": result.get("llm_route"),
        "llm_plan": (result.get("llm") or {}).get("plan"),
        "llm_answer": (result.get("llm") or {}).get("answer"),
        "steps": _build_steps(result, meta),
        "prefix": "DeepSeek harness 之上改进",
    }


# ------------------------------------------------------------------ routes
@app.get("/", response_class=HTMLResponse)
def index() -> str:
    page = ROOT / "webdemo.html"
    return page.read_text(encoding="utf-8")


@app.get("/report", response_class=HTMLResponse)
@app.get("/report.html", response_class=HTMLResponse)
def report() -> str:
    page = ROOT / "report.html"
    return page.read_text(encoding="utf-8")


@app.get("/api/sessions")
def sessions() -> dict:
    return {"ok": True, "sessions": _list_sessions(),
            "root": str(SESSION_ROOT)}


@app.get("/api/sessions/{sid}")
def session_detail(sid: str) -> dict:
    meta = _read_session(sid)
    return {"ok": True, "session": _with_corpus_stats(meta)}


@app.post("/api/sessions")
async def upload(files: list[UploadFile] = File(...)) -> JSONResponse:
    if not files:
        raise HTTPException(status_code=400, detail="没有收到文件")
    if len(files) > MAX_FILES:
        raise HTTPException(status_code=400, detail=f"一次最多 {MAX_FILES} 个文件")
    sid = _new_session_id()
    root = _session_dir(sid)
    up = root / "uploads"
    up.mkdir(parents=True, exist_ok=True)
    payload: list[tuple[str, bytes]] = []
    names: dict[str, str] = {}
    for f in files:
        raw = await f.read()
        if not raw:
            continue
        if len(raw) > MAX_BYTES:
            raise HTTPException(status_code=400,
                                detail=f"{f.filename} 超过 80 MB")
        name = re.sub(r"[^\w.\-()一-鿿 ]+", "_",
                      Path(f.filename or "upload").name)[:160] or "upload"
        # 同名文件加序号，避免覆盖
        base, n = name, 1
        while name in names:
            stem, dot, ext = base.rpartition(".")
            name = f"{stem or base}_{n}{dot}{ext}" if dot else f"{base}_{n}"
            n += 1
        names[name] = name
        (up / name).write_bytes(raw)
        payload.append((name, raw))
    if not payload:
        shutil.rmtree(root, ignore_errors=True)
        raise HTTPException(status_code=400, detail="上传文件为空")
    result = ingest_uploads(payload, root,
                            source_names={n: n for n in names})
    good = [d for d in result.get("docs", []) if d.get("ok")]
    if not good:
        shutil.rmtree(root, ignore_errors=True)
        return JSONResponse(status_code=400, content={
            "ok": False, "error": "所有文件解析失败",
            "docs": result.get("docs")})
    result["session_id"] = sid
    (root / "session.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return JSONResponse({"ok": True,
                         "session": _with_corpus_stats(result)})


@app.post("/api/sessions/{sid}/ask")
async def ask(sid: str, body: dict) -> JSONResponse:
    meta = _read_session(sid)
    question = str(body.get("question") or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="问题不能为空")
    # 阅读范围与作答方式都是 agent 的内部决策，不对用户暴露开关：
    # policy 默认 auto（由候选覆盖/问题类型自行升级全读），作答默认 LLM，
    # 抽取式只在 LLM 不可用或输出不可解析时内部兜底。
    # CLI 的 --mode/--policy 仅用于消融与回归，不属于 webdemo 接口。
    selected = [str(x) for x in (body.get("doc_ids") or [])
                if str(x).strip()]
    available = {d.get("doc_id") for d in meta.get("docs", []) if d.get("ok")}
    selected = [x for x in selected if x in available]
    pipe = _get_pipeline(sid)
    lock = _lock_for(sid)
    t0 = time.perf_counter()
    try:
        with lock:
            if len(selected) == 1:
                result = pipe.ask(question, doc_id=selected[0])
            elif len(selected) > 1:
                result = pipe.ask(question, doc_ids=selected)
            else:
                result = pipe.ask(question)
    except ValueError as exc:
        return JSONResponse(status_code=400, content={
            "ok": False, "error": str(exc),
            "hint": "可以在左侧勾选要阅读的文档，或改用显式多文档提问。"})
    except Exception as exc:
        return JSONResponse(status_code=500, content={
            "ok": False, "error": f"{type(exc).__name__}: {exc}"})
    meta["session_id"] = sid
    payload = _result_payload(result, meta)
    payload["wall_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    asks = _session_dir(sid) / "asks"
    asks.mkdir(exist_ok=True)
    out = asks / f"ask-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    payload["report_path"] = str(out)
    return JSONResponse(payload)


@app.delete("/api/sessions/{sid}")
def delete_session(sid: str) -> dict:
    d = _session_dir(sid)
    shutil.rmtree(d, ignore_errors=True)
    with _registry_lock:
        _pipelines.pop(sid, None)
        _locks.pop(sid, None)
    return {"ok": True, "deleted": sid}


def serve(host: str = "0.0.0.0", port: int = 8902) -> None:
    import uvicorn

    SESSION_ROOT.mkdir(parents=True, exist_ok=True)
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    serve()