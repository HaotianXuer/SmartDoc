"""Metrics registry and RSI regression gate.

Metrics are recorded per flow object (a QA task, a report) at completion time.
A gate compares the mean of the latest window against declared thresholds; the
same JSON can be produced offline for CI.  This is the hook RSI optimises
against per flow (e.g. citation coverage for reports, coverage for QA, rejected
share for graph extraction).
"""
from __future__ import annotations

NUMERIC_SKIP = {"seconds", "model_requests"}


def summarize(rows):
    buckets = {}
    for row in rows:
        buckets.setdefault(row["object_type"], []).append(row["metrics"])
    summary = {}
    for kind, values in buckets.items():
        keys = {key for value in values for key, item in value.items() if isinstance(item, (int, float))}
        summary[kind] = {key: round(sum(value.get(key, 0) for value in values) / len(values), 4)
                         for key in sorted(keys - NUMERIC_SKIP)}
        summary[kind]["runs"] = len(values)
    return summary


def gate(store, workspace, flow_id, thresholds, *, window=20):
    rows = store.metrics(workspace, flow_id, limit=window)
    summary = summarize(rows)
    checks, failures = [], []
    for kind, expected in thresholds.items():
        actual = summary.get(kind, {})
        for metric, minimum in expected.items():
            value = actual.get(metric)
            passed = value is not None and value >= minimum
            checks.append({"object_type": kind, "metric": metric, "threshold": minimum,
                           "actual": value, "passed": passed})
            if not passed:
                failures.append(f"{kind}.{metric}: {value} < {minimum}")
    return {"flow_id": flow_id, "window": window, "runs": len(rows), "summary": summary,
            "checks": checks, "passed": not failures, "failures": failures}


def task_metrics(store, workspace, task_id):
    """Derive QA metrics from a stored task without mutating it."""
    task = store.task(workspace, task_id)
    result = task.get("result") or {}
    coverage = result.get("coverage") or {}
    rows = coverage.get("counts") or []
    text = [row for row in rows if row.get("kind") == "text"]
    processed = sum(row.get("count", 0) for row in text if row.get("input_state") == "processed")
    total = sum(row.get("count", 0) for row in text)
    statements = result.get("statements") or []
    audit = result.get("verification_audit") or []
    rejected = sum(len(item.get("evidence_ids") or []) for item in audit)
    return {
        "status": task["status"],
        "text_coverage": round(processed / total, 4) if total else 0.0,
        "complete_input": bool(coverage.get("complete_input")),
        "statements": len(statements),
        "verification_rejections": rejected,
        "issues": len(result.get("issues") or []),
    }