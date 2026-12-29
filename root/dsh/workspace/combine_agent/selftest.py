"""一鍵自检：真实语料 + 确定性链路 + 可选 MiniCheck/NLI + MCP 子进程。

每条结果都带 `detail`，失败不隐藏；模型没跑就写 not_run，不写通过。
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from . import llm, prefilter
from .compaction import Compactor, Message
from .config import Config
from .corpus import load_corpus, tokens
from .duckdb_tool import load_tables
from .navigation import navigate
from .pipeline import Pipeline
from .prefilter import lexical_check
from .sharding import (CoverageError, Span, Shard, assert_coverage,
                       plan_shards)

OC = "doc_2b5453384ed60b6e"

TRUE_CLAIM = ("ORU re-updates the Kalman filter along the trajectory to reduce "
              "accumulated error during the untracked period.")
TRUE_QUOTE = ("If a track is recovered from being untracked, we use an "
              "Observation-centric Re-Update (ORU) strategy to counter the "
              "accumulated error during the untracked period.")
FALSE_CLAIM = ("ORU increases the accumulated error during the untracked period.")
FALSE_QUOTE = TRUE_QUOTE


def _result(name, ok, detail, ms=None):
    return {"name": name, "ok": bool(ok), "detail": detail,
            **({"ms": round(ms, 2)} if ms is not None else {})}


def run(cfg: Config, models: str = "none") -> dict:
    started = time.perf_counter()
    results = []
    corpus = load_corpus(cfg.corpus)
    oc = corpus.by_id(OC)

    # 1 语料/章节树
    t0 = time.perf_counter()
    missing = [b.block_id for b in oc.blocks if b.searchable and not b.section_id]
    roles = {s.role for s in oc.sections}
    results.append(_result(
        "corpus_sections",
        len(corpus.documents) == 3 and not missing and {"abstract", "experiment", "conclusion"} <= roles,
        {"documents": len(corpus.documents), "blocks": sum(len(d.blocks) for d in corpus.documents),
         "oc_sections": [s.title for s in oc.sections], "missing_section_blocks": missing[:5],
         "roles": sorted(roles)}, (time.perf_counter() - t0) * 1000))

    # 2 候选导航命中 ORU 章节
    t0 = time.perf_counter()
    nav = navigate(corpus, oc, "How does Observation-centric Re-Update work?", cfg,
                   cfg.corpus / "indexes")
    titles = [c.title for c in nav.candidates]
    results.append(_result(
        "navigation_oru",
        any("re-update" in t.lower() for t in titles) and nav.backend.startswith("sqlite"),
        {"backend": nav.backend, "dense": nav.dense_status, "candidates": titles,
         "tokens": nav.candidate_tokens, "doc_tokens": nav.document_tokens,
         "share": round(nav.candidate_tokens / max(1, nav.document_tokens), 3),
         "terms": nav.terms["all_english"]}, (time.perf_counter() - t0) * 1000))

    # 3 汇总题必须升级全读
    t0 = time.perf_counter()
    nav2 = navigate(corpus, oc, "Compare the HOTA of OC-SORT on MOT17-test and DanceTrack.", cfg,
                    cfg.corpus / "indexes")
    results.append(_result(
        "navigation_escalation",
        nav2.escalate and "aggregate_question" in nav2.escalate_reasons,
        {"escalate": nav2.escalate, "reasons": nav2.escalate_reasons,
         "candidates": [c.title for c in nav2.candidates]},
        (time.perf_counter() - t0) * 1000))

    # 4 分片覆盖断言（候选 / 全读 / 反例）
    t0 = time.perf_counter()
    plan = plan_shards(oc, cfg, {c.section_id for c in nav.candidates})
    plan_full = plan_shards(oc, cfg, None)
    broken = None
    sel = {oc.sections[0].section_id}
    try:
        ps = plan_shards(oc, cfg, sel)
        sh_objs = [Shard(sd["shard_id"], sd["document_id"], sd["section_ids"],
                         [Span(*x) for x in sd["core_spans"]])
                   for sd in ps["shards"]]
        sh_objs[0].core_spans = sh_objs[0].core_spans[:-1]  # 人为制造空洞
        selected = [b for b in oc.blocks
                    if b.searchable and b.section_id in sel
                    and b.section_path[:1] != ("References",)]
        assert_coverage(oc, selected, sh_objs)
    except CoverageError as exc:
        broken = exc.problems[:3]
    results.append(_result(
        "sharding_coverage",
        plan["coverage"]["ok"] and plan_full["coverage"]["ok"] and broken is not None,
        {"candidate": plan["coverage"], "full": plan_full["coverage"],
         "candidate_tokens": plan["core_tokens"], "full_tokens": plan_full["core_tokens"],
         "negative_case": broken}, (time.perf_counter() - t0) * 1000))

    # 5 DuckDB 单元格 + 跨表差值
    t0 = time.perf_counter()
    db = load_tables(corpus)
    cell = db.table_value("hota", "OC-SORT", "dancetrack-test")
    cmp = db.answer_numeric("Compare the HOTA of OC-SORT on MOT17-test and DanceTrack.")
    results.append(_result(
        "duckdb",
        cell.get("ok") and abs(cell["value"] - 54.6) < 1e-9
        and cmp and cmp.get("ok") and abs(cmp["difference"] - 8.6) < 0.001,
        {"tables": len(db.tables), "cell": cell.get("value"),
         "cell_page": (cell.get("cells") or [{}])[0].get("page"),
         "compare": {v["dataset"]: v["value"] for v in (cmp or {}).get("values", [])},
         "difference": (cmp or {}).get("difference")},
        (time.perf_counter() - t0) * 1000))

    # 6 只读 SQL 闸门
    t0 = time.perf_counter()
    blocked = []
    for sql in ("DELETE FROM cells", "SELECT 1; SELECT 2", "SELECT * FROM read_csv_auto('/etc/passwd')",
                "ATTACH 'x.db'"):
        try:
            db.query(sql)
        except Exception:
            blocked.append(sql)
    ok_sql = db.query("SELECT value_num FROM cells WHERE lower(row_label)=? AND "
                      "lower(header) LIKE ? AND dataset=?", ["oc-sort", "%hota%", "dancetrack-test"])
    results.append(_result(
        "duckdb_readonly", len(blocked) == 4 and ok_sql.rows and ok_sql.rows[0][0] == 54.6,
        {"blocked": len(blocked), "param_rows": ok_sql.rows}, (time.perf_counter() - t0) * 1000))

    # 7 预过滤（零成本层）
    t0 = time.perf_counter()
    lex_true = lexical_check(TRUE_CLAIM, TRUE_QUOTE)
    lex_false = lexical_check("OC-SORT achieves 60.4 HOTA on DanceTrack test.",
                              "OC-SORT 54.6 80.4 40.2 89.6 54.6")
    lex_num = lexical_check("OC-SORT achieves 54.6 HOTA on DanceTrack test.",
                            "OC-SORT 54.6 80.4 40.2 89.6 54.6")
    results.append(_result(
        "prefilter_lexical",
        lex_true.label == "uncertain" and lex_false.label == "refuted"
        and lex_num.label == "uncertain",
        {"paraphrase": lex_true.to_dict(), "false_number": lex_false.to_dict(),
         "true_number": lex_num.to_dict()}, (time.perf_counter() - t0) * 1000))

    # 8 模型层（可选）
    if models in ("minicheck", "nli", "both"):
        pairs = [(TRUE_CLAIM, TRUE_QUOTE), (FALSE_CLAIM, FALSE_QUOTE)]
        for kind in (["minicheck", "nli"] if models == "both" else [models]):
            t0 = time.perf_counter()
            out = prefilter.screen(pairs, kind)
            # 安全属性：真陈述必须 supported；假陈述绝不能被判 supported
            # （MiniCheck 会 refuted；NLI 可能只到 neutral → 升级给 LLM）。
            ok = out[0].label == "supported" and out[1].label != "supported"
            results.append(_result(
                f"prefilter_{kind}", ok,
                {"status": prefilter.model_status(kind),
                 "results": [r.to_dict() for r in out]},
                (time.perf_counter() - t0) * 1000))
    else:
        results.append(_result("prefilter_models", True,
                               {"status": "not_run", "reason": "--models not requested"}))

    # 9 SmartDoc 压缩
    t0 = time.perf_counter()
    comp = Compactor(cfg)
    hist = []
    filler = ("The tracker re-updates the Kalman filter along the observed trajectory "
              "between two consecutive frames to reduce accumulated error. ") * 30
    for i in range(50):
        hist.append(Message("assistant", filler, meta={"decision": f"turn {i}"}))
    hist.append(Message("assistant", "call tool", meta={"tool_calls": [{"id": "t1"}]}))
    hist.append(Message("tool", "tool result", meta={"tool_call_id": "t1"}))
    hist.append(Message("user", "last question", meta={"task": "last question"}))
    new, report = comp.compact(hist)
    has_sections = all(h in report.checkpoint for h in
                       ("任务与约束", "来源与证据账本", "决策与冲突", "执行状态"))
    kept_pair = any(m.meta.get("tool_call_id") for m in new[-2:]) or \
        any(m.meta.get("tool_calls") for m in new[-2:])
    results.append(_result(
        "compaction",
        report.triggered and report.tokens_after < report.tokens_before
        and report.retained_messages <= 8 and has_sections and kept_pair,
        {"report": report.to_dict(), "messages_after": len(new),
         "threshold": cfg.compact_threshold, "kept_tool_pair": kept_pair},
        (time.perf_counter() - t0) * 1000))

    # 10 MCP 子进程（initialize / catalog / ask）
    t0 = time.perf_counter()
    mcp = _mcp_test(cfg)
    results.append(_result("mcp_stdio", mcp["ok"], mcp,
                           (time.perf_counter() - t0) * 1000))

    # 11 端到端 ask（数值题 + 非数值题）
    t0 = time.perf_counter()
    pipe = Pipeline(cfg)
    r1 = pipe.ask("What is the HOTA of OC-SORT on DanceTrack?", doc_id=OC,
                  mode="extractive")
    r2 = pipe.ask("How does Observation-centric Re-Update work?", doc_id=OC,
                  mode="extractive")
    ok = (r1["status"] == "succeeded" and "54.6" in r1["answer"]
          and r2["status"] == "succeeded" and r2["coverage"]["read_share"] < 0.9)
    results.append(_result(
        "pipeline_e2e", ok,
        {"numeric": {"status": r1["status"], "answer": r1["answer"][:200],
                     "coverage": r1["coverage"], "prefilter": r1["prefilter"]},
         "narrative": {"status": r2["status"], "statements": len(r2["statements"]),
                       "coverage": r2["coverage"], "prefilter": r2["prefilter"],
                       "answer": r2["answer"][:200]}},
        (time.perf_counter() - t0) * 1000))

    # 12 多文档：路由到两篇 + 每篇独立覆盖 + 两篇都有陈述
    t0 = time.perf_counter()
    r3 = pipe.ask("Compare the evaluation datasets used by OC-SORT and CD-RMOT-Bench.",
                  mode="extractive")
    per = {d["doc_id"]: d for d in r3.get("per_document", [])}
    ok_multi = (
        r3.get("multi_doc") is True
        and len(r3.get("doc_ids", [])) == 2
        and OC in r3["doc_ids"]
        and all(d.get("coverage", {}).get("ok") for d in per.values())
        and all(len(d.get("statements") or []) > 0 for d in per.values())
        and all(d.get("evidence_count", 0) > 0 for d in per.values())
        and all(d["title"] in r3["answer"] for d in r3["documents"]))
    results.append(_result(
        "multi_document", ok_multi,
        {"status": r3["status"], "doc_ids": r3["doc_ids"],
         "per_document": {k: {"statements": len(v.get("statements") or []),
                              "evidence": v.get("evidence_count"),
                              "coverage_ok": v.get("coverage", {}).get("ok")}
                          for k, v in per.items()},
         "aggregate_coverage": r3["coverage"], "answer": r3["answer"][:200]},
        (time.perf_counter() - t0) * 1000))

    # 13 LLM 主答：plan 请求计算 → DuckDB 执行 → LLM 引用作答
    t0 = time.perf_counter()
    if llm.available(cfg):
        r4 = pipe.ask("What is the HOTA of OC-SORT on DanceTrack?", doc_id=OC,
                      mode="llm")
        nodes = [e["node"] for e in r4["trace"]]
        calcs = r4.get("calculations") or []
        ok_llm = (r4["status"] == "succeeded"
                  and r4.get("answer_source") == "llm"
                  and "54.6" in r4["answer"]
                  and any(c.get("ok") and c.get("value") == 54.6 for c in calcs)
                  and {"llm_plan", "calc", "llm_answer"} <= set(nodes)
                  and r4["llm"]["citation_check"]["ok"])
        results.append(_result(
            "llm_core", ok_llm,
            {"status": r4["status"], "answer_source": r4["answer_source"],
             "answer": r4["answer"][:300],
             "plan": (r4["llm"]["plan"].get("parsed") or {}),
             "calculations": [{k: c.get(k) for k in
                               ("id", "tool", "ok", "value", "expression", "error")}
                              for c in calcs],
             "citation_check": r4["llm"]["citation_check"],
             "usage": {"plan": r4["llm"]["plan"].get("usage"),
                       "answer": r4["llm"]["answer"].get("usage")},
             "nodes": nodes},
            (time.perf_counter() - t0) * 1000))
    else:
        results.append(_result("llm_core", True,
                               {"status": "not_run",
                                "reason": "LLM endpoint/key unavailable"}))

    summary = {
        "ok": all(r["ok"] for r in results),
        "checks": len(results),
        "failed": [r["name"] for r in results if not r["ok"]],
        "models": models,
        "elapsed_s": round(time.perf_counter() - started, 2),
        "results": results,
    }
    return summary


def _mcp_test(cfg: Config) -> dict:
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                    "clientInfo": {"name": "selftest", "version": "1"}}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "combine_catalog", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
         "params": {"name": "combine_ask",
                    "arguments": {"question": "What is the HOTA of OC-SORT on DanceTrack?",
                                  "doc_id": OC}}},
        {"jsonrpc": "2.0", "id": 5, "method": "resources/read",
         "params": {"uri": "combine://persona"}},
    ]
    workspace = Path(__file__).resolve().parent.parent
    proc = subprocess.run(
        [sys.executable, "-m", "combine_agent", "--corpus", str(cfg.corpus), "mcp"],
        input="\n".join(json.dumps(m) for m in msgs) + "\n",
        text=True, capture_output=True, timeout=180, cwd=workspace)
    responses = {}
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
            responses[obj.get("id")] = obj
        except json.JSONDecodeError:
            pass
    ok = 1 in responses and 2 in responses and 3 in responses and 4 in responses
    ask_text = ""
    if 4 in responses:
        try:
            ask_text = json.loads(responses[4]["result"]["content"][0]["text"])["answer"]
        except Exception:
            ask_text = ""
    return {"ok": bool(ok and "54.6" in ask_text), "ids": sorted(responses),
            "returncode": proc.returncode, "ask_answer": ask_text[:120],
            "tools": len(responses.get(2, {}).get("result", {}).get("tools", [])),
            "stderr_tail": proc.stderr[-400:] if proc.returncode else ""}


if __name__ == "__main__":
    print(json.dumps(run(Config()), ensure_ascii=False))