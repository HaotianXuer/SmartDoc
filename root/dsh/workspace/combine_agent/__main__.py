"""CLI：python -m combine_agent <doctor|ask|selftest|mcp|ingest>。"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import __version__, llm
from .config import (BGE_M3, MINICHECK_MODEL, MINICHECK_VENDOR, NLI_MODEL,
                     TOKENIZER_JSON, Config)
from .corpus import counter_backend, load_corpus
from .navigation import navigate
from .pipeline import Pipeline


def _print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, default=str))


def doctor(cfg: Config) -> dict:
    checks = {}
    try:
        import duckdb
        checks["duckdb"] = {"ok": True, "version": duckdb.__version__,
                            "from": "vendor"}
        con = duckdb.connect(":memory:")
        con.execute("SET enable_external_access=false")
        checks["duckdb"]["external_access"] = False
    except Exception as exc:
        checks["duckdb"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    checks["tokenizer"] = {"backend": counter_backend(), "path": str(TOKENIZER_JSON),
                           "exists": TOKENIZER_JSON.is_file()}
    checks["paths"] = {
        "corpus": str(cfg.corpus), "corpus_exists": cfg.corpus.is_dir(),
        "search_sqlite3": (cfg.corpus / "indexes" / "search.sqlite3").is_file(),
        "dense_npz": (cfg.corpus / "indexes" / "dense.npz").is_file(),
        "bge_m3": BGE_M3.is_dir(), "minicheck_vendor": MINICHECK_VENDOR.is_dir(),
        "minicheck_model": MINICHECK_MODEL.is_dir(), "nli_model": NLI_MODEL.is_dir(),
    }
    checks["runtime"] = {
        "python": sys.version.split()[0],
        "transformers": _version("transformers"), "torch": _version("torch"),
        "cuda_available": _cuda(),
        "llm_configured": bool(cfg.llm_base_url and cfg.llm_model),
        "llm_available": llm.available(cfg),
        "llm_model": cfg.llm_model,
        "answer_mode": cfg.answer_mode,
    }
    t0 = time.perf_counter()
    try:
        corpus = load_corpus(cfg.corpus)
        checks["corpus"] = {
            "ok": True, "documents": [{"id": d.document_id, "title": d.title,
                                       "blocks": len(d.blocks), "sections": len(d.sections),
                                       "tokens": d.tokens}
                                      for d in corpus.documents],
            "load_ms": round((time.perf_counter() - t0) * 1000, 1)}
    except Exception as exc:
        checks["corpus"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    checks["compaction"] = {"context": cfg.context_window, "threshold": cfg.compact_threshold,
                            "headroom": cfg.compact_headroom,
                            "summary_max": cfg.summary_max, "retain": cfg.retain_tokens}
    return {"ok": all(v.get("ok", True) for v in checks.values() if isinstance(v, dict)),
            "version": __version__, "checks": checks}


def _version(name: str):
    try:
        mod = __import__(name)
        return getattr(mod, "__version__", "unknown")
    except Exception:
        return None


def _cuda():
    try:
        import torch
        return bool(torch.cuda.is_available())
    except Exception:
        return None


def ingest(cfg: Config) -> dict:
    pipe = Pipeline(cfg)
    out = {"documents": [], "tables": None}
    for d in pipe.corpus.documents:
        out["documents"].append({
            "id": d.document_id, "title": d.title, "blocks": len(d.blocks),
            "sections": [{"id": s.section_id, "title": s.title, "path": list(s.path),
                          "role": s.role, "tokens": s.tokens,
                          "blocks": len(s.block_ids)} for s in d.sections],
            "tokens": d.tokens,
        })
    db = pipe.tables()
    out["tables"] = {"count": len(db.tables),
                     "rows": sum(t.n_rows for t in db.tables),
                     "catalog": db.catalog()}
    return out


def ask(cfg: Config, args) -> dict:
    pipe = Pipeline(cfg)
    doc_ids = ([x.strip() for x in args.docs.split(",") if x.strip()]
               if getattr(args, "docs", None) else None)
    result = pipe.ask(args.question, doc_id=args.doc, doc_ids=doc_ids,
                      policy=args.policy, mode=args.mode,
                      prefilter_mode=args.prefilter)
    cfg.reports.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = cfg.reports / f"ask-{stamp}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str),
                    encoding="utf-8")
    result["report_path"] = str(path)
    return result


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="combine_agent")
    p.add_argument("--corpus", default=str(Config().corpus))
    p.add_argument("--dense", choices=["off", "on", "auto"], default="off")
    p.add_argument("--prefilter", default="auto",
                   choices=["auto", "lexical", "nli", "minicheck"])
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor")
    sub.add_parser("ingest")
    sa = sub.add_parser("ask")
    sa.add_argument("question")
    sa.add_argument("--doc")
    sa.add_argument("--docs", help="逗号分隔的 doc_id 列表（多文档）")
    sa.add_argument("--policy", choices=["auto", "candidates", "full"], default="auto")
    sa.add_argument("--mode", choices=["extractive", "llm"], default=None,
                    help="默认取 COMBINE_ANSWER_MODE，未设置时为 llm")
    st = sub.add_parser("selftest")
    st.add_argument("--models", choices=["none", "minicheck", "nli", "both"],
                    default="none")
    sm = sub.add_parser("mcp")
    sd = sub.add_parser("demo-page", help="把 demo-llm-*.json 渲染成静态回放页")
    sd.add_argument("--reports", default=None)
    sd.add_argument("--out", default=None)
    sw = sub.add_parser("webdemo", help="上传文档并逐步回放的交互式服务")
    sw.add_argument("--host", default="0.0.0.0")
    sw.add_argument("--port", type=int, default=8902)

    args = p.parse_args(argv)
    cfg = Config(corpus=Path(args.corpus).resolve(), dense=args.dense,
                 prefilter=args.prefilter)

    if args.cmd == "doctor":
        out = doctor(cfg)
    elif args.cmd == "ingest":
        out = ingest(cfg)
    elif args.cmd == "ask":
        out = ask(cfg, args)
    elif args.cmd == "selftest":
        from .selftest import run

        out = run(cfg, args.models)
        cfg.reports.mkdir(parents=True, exist_ok=True)
        path = cfg.reports / "selftest.json"
        path.write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str),
                        encoding="utf-8")
        out["report_path"] = str(path)
    elif args.cmd == "mcp":
        from .mcp_server import serve

        serve(cfg)
        return 0
    elif args.cmd == "demo-page":
        from .demo_page import build

        reports = Path(args.reports).resolve() if args.reports else cfg.reports
        out = Path(args.out).resolve() if args.out else reports / "COMBINE-AGENT-LLM.html"
        out = build(reports, out)
    elif args.cmd == "webdemo":
        from .webdemo import serve

        serve(host=args.host, port=args.port)
        return 0
    else:
        raise SystemExit(2)
    _print(out)
    return 0 if out.get("ok", True) else 2


if __name__ == "__main__":
    raise SystemExit(main())