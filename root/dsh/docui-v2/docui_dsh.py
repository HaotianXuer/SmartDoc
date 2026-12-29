"""DocUI one-shot DSH runs, durable conversation state and document isolation."""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path


SESSION_ID = re.compile(r"session-[0-9a-f-]{36}")
COMPARISON = re.compile(r"分别|各自|对比|相比|哪(?:篇|个|种)|最高|最低|超过|谁|compare|each|versus|\bvs\b|highest|lowest", re.I)
AMBIGUOUS_EVIDENCE = re.compile(
    r"同名|混淆|隔离|串值|不同版本|复现|重现|基线|消融|数据集|指标|数值|准确率|精度|召回率|成功率|"
    r"原(?:文|论文).{0,18}(?:复现|报告|实现)|HOTA|MOTA|IDF1|mAP|AUROC|F1|"
    r"reproduc|same (?:name|metric)|\bbaseline\b|ablation|dataset|metric|accuracy|recall|precision", re.I)


def needs_isolation(question: str, doc_count: int) -> bool:
    return doc_count > 1 and bool(COMPARISON.search(question) and AMBIGUOUS_EVIDENCE.search(question))


def read_json(path: Path) -> dict:
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return parse_jsonl(path.read_text())


def parse_jsonl(text: str) -> list[dict]:
    rows = []
    for line in text.splitlines():
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict):
            rows.append(data)
    return rows


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def state_path(root: Path, conversation: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", conversation):
        raise ValueError("invalid DocUI conversation ID")
    return root / "conversations" / conversation / "session.json"


def run_task(launcher: str, root: Path, workspace: str, meta: dict, prompt: str,
             timeout: float, resume: str = "") -> dict:
    run_dir = root / meta["run_id"]
    write_json(run_dir / "meta.json", meta)
    args = ["/bin/bash", launcher, "--json"]
    if SESSION_ID.fullmatch(resume):
        args += ["--session-id", resume]
    env = {**os.environ, "DOCUI_RUN_ID": meta["run_id"], "DOCUI_RUN_ROOT": str(root)}
    try:
        proc = subprocess.run(args, input=prompt, cwd=workspace, env=env,
                              capture_output=True, text=True, timeout=max(timeout, 1))
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"error": f"DSH {type(exc).__name__}"}
    events = parse_jsonl(proc.stdout)
    session = next((e.get("sessionId", "") for e in events if e.get("type") == "session"), "")
    final_event = next((e for e in reversed(events) if e.get("type") == "final"), {})
    payload = read_json(run_dir / "final.json")
    steps = read_jsonl(run_dir / "steps.jsonl")
    write_json(run_dir / "transport.json", {
        "session_id": session, "resumed": bool(resume), "returncode": proc.returncode,
        "tool_results": sum(e.get("type") == "tool_result" for e in events),
        "finished": bool(final_event),
        "visual_calls": sum((e.get("args") or {}).get("images", 0) for e in steps),
    })
    result = {"returncode": proc.returncode, "session_id": session, "final": payload,
              "answer": (payload.get("answer") or final_event.get("text") or "").strip(),
              "steps": steps, "sources": read_jsonl(run_dir / "sources.jsonl")}
    if proc.returncode:
        result["error"] = f"DSH exit {proc.returncode}"
        (run_dir / "stderr.log").write_text(proc.stderr[-6000:], encoding="utf-8")
    return result
