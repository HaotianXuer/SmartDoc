"""Local authenticated application API for the DSH document workflow."""
from __future__ import annotations

import asyncio
import datetime
import fcntl
import hmac
import json
import os
import subprocess
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Path as RequestPath, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from .agent import DocumentAgent
from .ingestion import Ingestion, PaperWeave
from .model import LocalTokenizer, ModelError, VLLMBackend
from .storage import Missing, Store, contained
from . import kg, provenance, retrieval, rsi
from .flows import FlowRegistry
from .report import ReportService
from .routing import RoutingBackend
from .security import identify as sniff, install_headers


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=32000)
    session_id: str = Field(default="default", min_length=1, max_length=120)
    mode: Literal["auto", "selected", "all", "active", "previous", "current", "current_and_history"] = "auto"
    doc_ids: list[str] = Field(default_factory=list)
    version_ids: list[str] = Field(default_factory=list)
    uploaded: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    constraints: dict[str, str] | None = None
    follow_up: bool = False
    review_all: bool = False
    profile: str = Field(default="", max_length=40)
    flow: str = Field(default="", max_length=80)


class SessionSelection(BaseModel):
    version_ids: list[str] = Field(min_length=1, max_length=100)


class FlowRun(BaseModel):
    version_ids: list[str] = Field(min_length=1, max_length=50)
    question: str = Field(default="", max_length=32000)
    options: dict = Field(default_factory=dict)


class GraphBuild(BaseModel):
    llm_sections: int = Field(default=0, ge=0, le=32)
    profile: str = Field(default="small", max_length=40)
    flow_id: str = Field(default="", max_length=80)


class Gate(BaseModel):
    thresholds: dict[str, dict[str, float]]
    window: int = Field(default=20, ge=1, le=200)


class ModelSelect(BaseModel):
    name: Literal["35b", "27b", "4b"]


# Time-sliced single-GPU slot: only one of these weights is resident.  They all
# answer on the same endpoint under settings.model_id, so swapping needs no
# backend rebuild.
MODEL_CATALOG = (
    ("35b", "35B FP8 主力", "Qwen3.5-35B-A3B-FP8"),
    ("27b", "27B AWQ INT4", "Qwen3.8-27B-AWQ-INT4"),
    ("4b", "4B INT4", "Qwen3.5-4B-AWQ-4bit"),
)
MODEL_STATE = Path(os.environ.get("DOCUMENT_MODEL_STATE", "/root/dsh/active-model.json"))
MODEL_SWAP = os.environ.get("DOCUMENT_MODEL_SWAP", "/root/dsh/docmodel.sh")
MODEL_SWAP_LOG = os.environ.get("DOCUMENT_MODEL_SWAP_LOG", "/root/logs/model-swap.log")


def model_slot() -> dict:
    try:
        value = json.loads(MODEL_STATE.read_text())
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def effective_state(slot: dict) -> str:
    """A crashed swap must not lock the slot in `switching` forever."""
    state = slot.get("status") or ""
    if state != "switching":
        return state
    stamp = slot.get("updated") or ""
    try:
        when = datetime.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S%z")
    except (ValueError, TypeError):
        try:
            when = datetime.datetime.fromtimestamp(MODEL_STATE.stat().st_mtime)
        except OSError:
            return state
    if (datetime.datetime.now(when.tzinfo) - when).total_seconds() > 600:
        return "failed"
    return state


def create_app(settings, workspace_keys=None, *, tokenizer=None, backend=None, parser=None):
    keys = workspace_keys if workspace_keys is not None else json.loads(os.environ.get("DOCUMENT_AGENT_WORKSPACE_KEYS", "{}"))
    if not isinstance(keys, dict) or not keys or not all(isinstance(k, str) and k and isinstance(v, str) and v for k, v in keys.items()):
        raise ValueError("set DOCUMENT_AGENT_WORKSPACE_KEYS to a JSON map of workspace names to bearer tokens")
    if len(set(keys.values())) != len(keys):
        raise ValueError("workspaces must have distinct bearer tokens")
    store = Store(settings.data_dir)
    tokenizer = tokenizer or LocalTokenizer(settings.tokenizer_path, settings.template_kwargs)
    if backend is None:
        backend = VLLMBackend(settings)
        if routes := os.environ.get("DOCUMENT_MODEL_ROUTES"):
            backend = RoutingBackend(backend, json.loads(routes))
    agent = DocumentAgent(store, settings, tokenizer, backend)
    ingestion = Ingestion(store, tokenizer, parser or PaperWeave(settings))
    registry = FlowRegistry(settings)
    reports = ReportService(store, agent.context, agent.pool, settings)
    parser_slot = asyncio.Semaphore(1)

    def record(request, workspace, action, object_type=None, object_id=None, detail=None):
        actor = request.client.host if request is not None and request.client else "local"
        store.audit(workspace, action, actor=actor, object_type=object_type,
                    object_id=object_id, detail=detail)

    @asynccontextmanager
    async def lifespan(_):
        with (store.root / "api.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            store.interrupt()
            try:
                yield
            finally:
                await reports.close()
                await agent.close()
                if hasattr(backend, "close"):
                    await backend.close()

    app = FastAPI(title="DSH Document Agent", lifespan=lifespan)
    install_headers(app)
    errors = {ValueError: 400, Missing: 404, ModelError: 503, KeyError: 404}
    for error_type, status in errors.items():
        def respond(_, exc, code=status):
            return JSONResponse({"detail": str(exc)}, status_code=code)
        app.add_exception_handler(error_type, respond)

    def authorize(workspace: str, authorization: str = Header(default="")):
        token = keys.get(workspace)
        if not token or not hmac.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
            raise HTTPException(401, "invalid workspace credentials")

    def task_evidence(workspace, task_id, evidence_id):
        for item in store.evidence(workspace, task_id):
            if item["evidence_id"] == evidence_id:
                return item
        raise Missing("evidence is unavailable")

    dependencies = [Depends(authorize)]
    prefix = "/workspaces/{workspace}"

    @app.post(prefix + "/documents", dependencies=dependencies, status_code=201)
    async def upload(workspace: str, request: Request, filename: str = Query(min_length=1, max_length=255),
                     doc_id: str | None = None):
        with tempfile.TemporaryDirectory(prefix="upload-", dir=store.root) as directory:
            original = Path(directory) / "upload"
            total = 0
            head = b""
            with original.open("wb") as file:
                async for data in request.stream():
                    if not head:
                        head = data[:64]
                        if sniff(head, filename) is None:
                            raise HTTPException(415, "upload content does not match its file type")
                    total += len(data)
                    if total > settings.max_upload_bytes:
                        raise HTTPException(413, "upload exceeds configured byte limit")
                    file.write(data)
            if not total:
                raise ValueError("empty upload")
            async with parser_slot:
                worker = asyncio.create_task(asyncio.to_thread(
                    ingestion.ingest, original, workspace, doc_id=doc_id, original_name=filename,
                ))
                try:
                    version = await asyncio.shield(worker)
                except asyncio.CancelledError:
                    await asyncio.gather(worker, return_exceptions=True)
                    raise
            record(request, workspace, "document.ingest", "version", version["version_id"],
                   {"filename": filename, "title": version.get("title"),
                    "status": version.get("status"), "issues": len(version.get("issues") or [])})
            return version

    @app.get(prefix + "/documents", dependencies=dependencies)
    def documents(workspace: str):
        return store.list_versions(workspace)

    @app.get(prefix + "/documents/{doc_id}/versions", dependencies=dependencies)
    def versions(workspace: str, doc_id: str):
        if not (result := store.list_versions(workspace, doc_id, current=False)):
            raise Missing("document is unavailable")
        return result

    @app.post(prefix + "/documents/{doc_id}/archive", dependencies=dependencies)
    def archive(workspace: str, doc_id: str):
        store.archive(workspace, doc_id)
        return {"status": "archived"}

    @app.get(prefix + "/versions/{version_id}/outline", dependencies=dependencies)
    def outline(workspace: str, version_id: str):
        return store.sections(workspace, version_id)

    @app.get(prefix + "/versions/{version_id}/sections/{section_id}", dependencies=dependencies)
    def section(workspace: str, version_id: str, section_id: str,
                offset: int = Query(default=0, ge=0), limit: int = Query(default=100, ge=1, le=1000)):
        return store.section(workspace, version_id, section_id, offset, limit)

    @app.get(prefix + "/versions/{version_id}/blocks/{block_id}", dependencies=dependencies)
    def block(workspace: str, version_id: str, block_id: str):
        return store.block(workspace, version_id, block_id)

    @app.get(prefix + "/versions/{version_id}/assets/{asset_id}", dependencies=dependencies)
    def version_asset(workspace: str, version_id: str, asset_id: str):
        version = store.version(workspace, version_id)
        asset = store.asset(workspace, version_id, asset_id)
        path = store.asset_path(version, asset)
        media = {
            ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".webp": "image/webp", ".gif": "image/gif", ".svg": "image/svg+xml",
            ".html": "text/html; charset=utf-8",
        }.get(path.suffix.lower(), "application/octet-stream")
        return FileResponse(path, filename=path.name, media_type=media,
                            content_disposition_type="inline" if media.startswith("image/") else "attachment")

    def original_source(version):
        source = contained(contained(store.root, version["parsed_path"]), version["original_path"])
        if not source.is_file():
            raise Missing("original document is unavailable")
        return source

    @app.get(prefix + "/versions/{version_id}/pages/{page}", dependencies=dependencies)
    def version_page(workspace: str, version_id: str, page: int = RequestPath(ge=1),
                     dpi: int = Query(default=200, ge=72, le=300)):
        """Render a PDF page at `dpi`; block bboxes are in 200 dpi pixels, so the
        evidence overlay is exact at the default."""
        version = store.version(workspace, version_id, historical=True)
        if page > (version.get("page_count") or 0):
            raise Missing("page is unavailable")
        if not (version.get("mime_type") or "").endswith("pdf"):
            raise Missing("page preview requires a PDF source")
        cache = Path(settings.data_dir) / "pages" / version_id / f"{page}@{dpi}.png"
        if not cache.is_file():
            source = original_source(version)
            import pymupdf
            cache.parent.mkdir(parents=True, exist_ok=True)
            with pymupdf.open(source) as pdf:
                if page > len(pdf):
                    raise Missing("page is unavailable")
                staged = cache.with_name(f".{page}@{dpi}.{os.getpid()}.png")
                pdf[page - 1].get_pixmap(dpi=dpi).save(str(staged))
                os.replace(staged, cache)
        return FileResponse(cache, media_type="image/png", filename=f"{version_id}-p{page}.png",
                            content_disposition_type="inline",
                            headers={"cache-control": "private, max-age=86400"})

    @app.get(prefix + "/versions/{version_id}/search", dependencies=dependencies)
    def search(workspace: str, version_id: str, term: str = Query(min_length=1, max_length=200)):
        found = store.search(workspace, [version_id], term)
        return {"blocks": found[:30], "more": len(found) > 30}

    @app.get(prefix + "/sessions/{session_id}/selection", dependencies=dependencies)
    def session_selection(workspace: str, session_id: str = RequestPath(min_length=1, max_length=120)):
        return {"version_ids": store.session_versions(workspace, session_id)}

    @app.put(prefix + "/sessions/{session_id}/selection", dependencies=dependencies)
    def set_session_selection(workspace: str, selection: SessionSelection,
                              session_id: str = RequestPath(min_length=1, max_length=120)):
        version_ids = list(dict.fromkeys(selection.version_ids))
        store.select_session_versions(workspace, session_id, version_ids)
        return {"version_ids": version_ids}

    @app.post(prefix + "/tasks", dependencies=dependencies, status_code=202)
    async def submit(workspace: str, question: Question, request: Request):
        fields = question.model_dump()
        flow_id = fields.pop("flow", "")
        if flow_id:
            spec = registry.get(flow_id)
            if spec.function != "qa":
                raise HTTPException(400, "this flow does not run document-reading tasks")
            for key, value in spec.options.items():
                if key in fields and fields[key] in (None, "", [], {}, False):
                    fields[key] = value
        task_id = await agent.submit(workspace, fields.pop("session_id"), fields.pop("question"),
                                     flow_id=flow_id, **fields)
        record(request, workspace, "task.submit", "task", task_id,
               {"flow_id": flow_id or None, "question": question.question[:200]})
        return {"task_id": task_id, "flow_id": flow_id or None,
                "status_url": f"{prefix.format(workspace=workspace)}/tasks/{task_id}"}

    @app.get(prefix + "/tasks/{task_id}", dependencies=dependencies)
    def task(workspace: str, task_id: str, detail: bool = True):
        result = store.task(workspace, task_id)
        if not detail:
            return {"task_id": result["task_id"], "status": result["status"]}
        flow_id = (result.get("plan") or {}).get("flow_id")
        if flow_id and result["status"] in {"succeeded", "partial", "failed", "cancelled", "interrupted"}:
            store.metric_add(workspace, flow_id, "task", task_id,
                             rsi.task_metrics(store, workspace, task_id))
        return {**result, "coverage": store.coverage(workspace, task_id),
                "jobs": store.jobs(workspace, task_id)}

    @app.post(prefix + "/tasks/{task_id}/cancel", dependencies=dependencies)
    async def cancel(workspace: str, task_id: str):
        return await agent.cancel(workspace, task_id)

    @app.get(prefix + "/tasks/{task_id}/coverage", dependencies=dependencies)
    def coverage(workspace: str, task_id: str):
        return store.coverage(workspace, task_id, details=True)

    @app.get(prefix + "/tasks/{task_id}/evidence", dependencies=dependencies)
    def evidence(workspace: str, task_id: str):
        return store.evidence(workspace, task_id)

    @app.get(prefix + "/tasks/{task_id}/evidence/{evidence_id}", dependencies=dependencies)
    def citation(workspace: str, task_id: str, evidence_id: str):
        return task_evidence(workspace, task_id, evidence_id)

    @app.get(prefix + "/tasks/{task_id}/evidence/{evidence_id}/assets/{asset_id}", dependencies=dependencies)
    def citation_asset(workspace: str, task_id: str, evidence_id: str, asset_id: str):
        citation = task_evidence(workspace, task_id, evidence_id)
        if asset_id not in {s.get("asset_id") for s in citation["source_spans"]}:
            raise Missing("asset is unavailable")
        version = store.version(workspace, citation["version_id"], historical=True)
        asset = store.asset(workspace, version["version_id"], asset_id, historical=True)
        # Always download, including table HTML and SVG.
        path = store.asset_path(version, asset)
        return FileResponse(path, filename=path.name, media_type="application/octet-stream")

    # ---- additive interfaces: flows, graph, reports, provenance, retrieval, RSI ----

    @app.get(prefix + "/flows", dependencies=dependencies)
    def flows(workspace: str, domain: str | None = None, function: str | None = None):
        if function is not None and function not in {"qa", "report", "graph"}:
            raise ValueError("unknown flow function")
        return [flow.describe() for flow in registry.list(domain, function)]

    @app.get(prefix + "/flows/{flow_id}", dependencies=dependencies)
    def flow(workspace: str, flow_id: str):
        return registry.get(flow_id).describe()

    @app.post(prefix + "/flows/{flow_id}/tasks", dependencies=dependencies, status_code=202)
    async def flow_task(workspace: str, flow_id: str, question: Question, request: Request):
        spec = registry.get(flow_id)
        if spec.function != "qa":
            raise HTTPException(400, "this flow does not run document-reading tasks")
        fields = question.model_dump()
        fields.pop("flow", None)
        for key, value in spec.options.items():
            if key in fields and fields[key] in (None, "", [], {}, False):
                fields[key] = value
        task_id = await agent.submit(workspace, fields.pop("session_id"), fields.pop("question"),
                                     flow_id=flow_id, **fields)
        record(request, workspace, "flow.task", "task", task_id, {"flow_id": flow_id})
        return {"task_id": task_id, "flow_id": flow_id,
                "status_url": f"{prefix.format(workspace=workspace)}/tasks/{task_id}"}

    @app.post(prefix + "/flows/{flow_id}/run", dependencies=dependencies, status_code=202)
    async def flow_run(workspace: str, flow_id: str, body: FlowRun, request: Request):
        spec = registry.get(flow_id)
        if spec.function == "qa":
            raise HTTPException(400, "qa flows run through /tasks or /flows/{flow_id}/tasks")
        for version_id in body.version_ids:
            store.version(workspace, version_id)
        options = {**spec.options, **body.options}
        record(request, workspace, "flow.run", "flow", flow_id,
               {"version_ids": body.version_ids, "options": options})
        if spec.function == "report":
            report_id = reports.submit(workspace, flow_id, options, body.version_ids, body.question)
            return {"report_id": report_id, "flow_id": flow_id, "status": "pending",
                    "status_url": f"{prefix.format(workspace=workspace)}/reports/{report_id}"}
        if len(body.version_ids) != 1:
            raise ValueError("graph flows operate on exactly one version")
        llm = int(options.get("llm_sections") or 0)
        stats = await kg.build(
            store, workspace, body.version_ids[0],
            context=agent.context if llm else None, pool=agent.pool if llm else None,
            profile=options.get("profile", "small"), llm_sections=llm)
        store.metric_add(workspace, flow_id, "graph", body.version_ids[0], stats)
        return stats

    @app.get(prefix + "/versions/{version_id}/retrieve", dependencies=dependencies)
    async def retrieve(workspace: str, version_id: str,
                       q: str = Query(min_length=1, max_length=2000),
                       k: int = Query(default=12, ge=1, le=50), dense: bool = True):
        store.version(workspace, version_id)
        return await asyncio.to_thread(retrieval.search, store, workspace, [version_id], q, k,
                                       dense=dense)

    @app.post(prefix + "/versions/{version_id}/graph/build", dependencies=dependencies)
    async def graph_build(workspace: str, version_id: str, body: GraphBuild, request: Request):
        store.version(workspace, version_id)
        # llm_enrich sizes its requests with context.fit(); before any QA run the
        # context still holds effective=0, which would silently skip every
        # section. Initialise it first so the opt-in LLM layer actually runs.
        if body.llm_sections and agent.context.effective < 1:
            await agent.context.initialize()
        stats = await kg.build(
            store, workspace, version_id,
            context=agent.context if body.llm_sections else None,
            pool=agent.pool if body.llm_sections else None,
            profile=body.profile, llm_sections=body.llm_sections)
        store.metric_add(workspace, body.flow_id or "graph", "graph", version_id, stats)
        record(request, workspace, "graph.build", "version", version_id,
               {"llm_sections": body.llm_sections, "node_total": stats.get("node_total"),
                "edge_total": stats.get("edge_total")})
        return stats

    @app.get(prefix + "/versions/{version_id}/graph", dependencies=dependencies)
    def graph(workspace: str, version_id: str, term: str | None = None, kind: str | None = None,
              kinds: str | None = None, node_id: str | None = None,
              limit: int = Query(default=200, ge=1, le=1000)):
        selected = [k.strip() for k in (kinds or "").split(",") if k.strip()] or None
        return kg.query(store, workspace, version_id, term, kind=kind, kinds=selected,
                        node_id=node_id, limit=limit)

    @app.get(prefix + "/versions/{version_id}/graph/stats", dependencies=dependencies)
    def graph_stats(workspace: str, version_id: str):
        return store.kg_stats(workspace, version_id)

    @app.get(prefix + "/reports", dependencies=dependencies)
    def report_list(workspace: str, limit: int = Query(default=50, ge=1, le=500)):
        return store.reports(workspace, limit)

    @app.get(prefix + "/reports/{report_id}", dependencies=dependencies)
    def report(workspace: str, report_id: str):
        return store.report(workspace, report_id)

    @app.post(prefix + "/reports/{report_id}/cancel", dependencies=dependencies)
    async def report_cancel(workspace: str, report_id: str, request: Request):
        result = await reports.cancel(workspace, report_id)
        record(request, workspace, "report.cancel", "report", report_id)
        return result

    @app.get(prefix + "/reports/{report_id}/markdown", dependencies=dependencies)
    def report_markdown(workspace: str, report_id: str):
        store.report(workspace, report_id)
        path = Path(settings.data_dir) / "reports" / report_id / "report.md"
        if not path.is_file():
            raise Missing("report markdown is unavailable")
        return FileResponse(path, media_type="text/markdown; charset=utf-8",
                            filename=f"{report_id}.md")

    @app.get(prefix + "/reports/{report_id}/provenance", dependencies=dependencies)
    def report_provenance(workspace: str, report_id: str, verify: bool = True):
        store.report(workspace, report_id)
        path = Path(settings.data_dir) / "reports" / report_id / "provenance.json"
        if not path.is_file():
            raise Missing("report provenance is unavailable")
        manifest = json.loads(path.read_text())
        result = {"manifest": manifest}
        if verify:
            result["verification"] = provenance.verify(store, workspace, manifest)
        return result

    @app.get(prefix + "/tasks/{task_id}/provenance", dependencies=dependencies)
    def task_provenance(workspace: str, task_id: str, verify: bool = True):
        manifest = provenance.from_task(store, workspace, store.task(workspace, task_id))
        result = {"manifest": manifest}
        if verify:
            result["verification"] = provenance.verify(store, workspace, manifest)
        return result

    @app.get(prefix + "/tasks/{task_id}/metrics", dependencies=dependencies)
    def task_metrics(workspace: str, task_id: str, flow_id: str = "paper-qa"):
        metrics = rsi.task_metrics(store, workspace, task_id)
        store.metric_add(workspace, flow_id, "task", task_id, metrics)
        return metrics

    @app.get(prefix + "/flows/{flow_id}/metrics", dependencies=dependencies)
    def flow_metrics(workspace: str, flow_id: str, limit: int = Query(default=50, ge=1, le=2000)):
        rows = store.metrics(workspace, flow_id, limit=limit)
        return {"flow_id": flow_id, "summary": rsi.summarize(rows), "rows": rows}

    @app.post(prefix + "/flows/{flow_id}/gate", dependencies=dependencies)
    def flow_gate(workspace: str, flow_id: str, body: Gate):
        return rsi.gate(store, workspace, flow_id, body.thresholds, window=body.window)

    @app.get(prefix + "/audit", dependencies=dependencies)
    def audit_log(workspace: str, action: str | None = None,
                  limit: int = Query(default=200, ge=1, le=1000)):
        return store.audit_log(workspace, action=action, limit=limit)

    @app.get(prefix + "/models/status", dependencies=dependencies)
    async def models_status(workspace: str):
        slot = model_slot()
        state = effective_state(slot)
        target = slot.get("target") or ""
        active = slot.get("active") or ""
        switching = state == "switching"
        if switching and target:
            active = active or target
        up = False
        error = None
        max_model_len = None
        try:
            max_model_len = await backend.probe()
            up = True
        except Exception as exc:
            error = type(exc).__name__
        if not state:
            state = "ready" if up else "down"
        entries = []
        for name, label, weights in MODEL_CATALOG:
            entry = {
                "name": name,
                "label": label,
                "weights": weights,
                # Every resident model answers as settings.model_id; `weights`
                # is the only honest indication of what is loaded.
                "model_id": settings.model_id,
                "active": name == active,
                "up": bool(up and name == active),
                "status": state if name == active else "idle",
            }
            if name == active and max_model_len:
                entry["max_model_len"] = max_model_len
            if name == active and error:
                entry["error"] = error
            entries.append(entry)
        return {"active": active, "target": target or active, "status": state,
                "updated": slot.get("updated"), "models": entries}

    @app.post(prefix + "/models/select", status_code=202, dependencies=dependencies)
    def models_select(workspace: str, body: ModelSelect, request: Request):
        slot = model_slot()
        if effective_state(slot) == "switching":
            raise HTTPException(status_code=409, detail="模型切换进行中，请稍候")
        if slot.get("active") == body.name and effective_state(slot) == "ready":
            return {"status": "ready", "active": body.name}
        with store.transaction() as db:
            tasks = db.execute(
                "SELECT COUNT(*) FROM tasks WHERE workspace=? AND status IN "
                "('pending','running','verifying','synthesizing')", (workspace,)).fetchone()[0]
            reports = db.execute(
                "SELECT COUNT(*) FROM reports WHERE workspace=? AND status IN "
                "('pending','running')", (workspace,)).fetchone()[0]
        if tasks or reports:
            raise HTTPException(status_code=409, detail="有任务正在运行，请等任务结束后再切换模型")
        if not os.path.isfile(MODEL_SWAP) or not os.access(MODEL_SWAP, os.X_OK):
            raise HTTPException(status_code=500, detail="模型切换脚本不可用")
        marker = {"active": slot.get("active") or "", "target": body.name,
                  "status": "switching",
                  "updated": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S%z")}
        try:
            MODEL_STATE.write_text(json.dumps(marker))
        except OSError:
            pass
        try:
            log = open(MODEL_SWAP_LOG, "ab")
            try:
                subprocess.Popen([MODEL_SWAP, "use", body.name], stdin=subprocess.DEVNULL,
                                 stdout=log, stderr=log, start_new_session=True, close_fds=True)
            finally:
                log.close()
        except OSError as exc:
            marker["status"] = "failed"
            marker["error"] = type(exc).__name__
            try:
                MODEL_STATE.write_text(json.dumps(marker))
            except OSError:
                pass
            raise HTTPException(status_code=500, detail="模型切换进程无法启动")
        record(request, workspace, "models.select", object_type="model", object_id=body.name)
        return {"status": "switching", "target": body.name}

    @app.get(prefix + "/runtime", dependencies=dependencies)
    async def runtime(workspace: str):
        if agent.context.effective < 1:
            try:
                await agent.context.initialize()
            except Exception:
                pass
        info = {"model_id": settings.model_id, "effective_context": agent.context.effective,
                "vision": settings.vision, "embed_endpoint": bool(os.environ.get("DOCUMENT_EMBED_ENDPOINT"))}
        if isinstance(backend, RoutingBackend):
            info["routes"] = backend.describe()
        return info

    return app
