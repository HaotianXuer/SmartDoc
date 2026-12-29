"""Declarative flow registry: one YAML per (domain, function) pipeline.

A flow selects an existing pipeline and its options; it never re-implements
document reading.  QA flows submit to the reading agent with merged options,
report flows run the grounded report service, graph flows build the lightweight
knowledge graph.  Workspace flows override package defaults by flow_id.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

FUNCTIONS = {"qa", "report", "graph"}
OPS = {"graph.build", "graph.query", "retrieve", "report.generate", "provenance.verify", "qa.task"}
PACKAGE_FLOWS = Path(__file__).with_name("flows")


@dataclass(frozen=True)
class Flow:
    flow_id: str
    domain: str
    function: str
    description: str = ""
    options: dict = field(default_factory=dict)
    nodes: tuple = ()
    metrics: tuple = ()

    @staticmethod
    def load(path: Path):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        flow_id = data.get("flow_id") or path.stem
        domain = data.get("domain")
        function = data.get("function")
        if not isinstance(flow_id, str) or not isinstance(domain, str) or function not in FUNCTIONS:
            raise ValueError(f"invalid flow definition: {path}")
        nodes = data.get("nodes") or []
        if not isinstance(nodes, list) or any(n.get("op") not in OPS for n in nodes if isinstance(n, dict)):
            raise ValueError(f"flow {flow_id}: unknown node operation")
        if not all(isinstance(n, dict) and n.get("id") for n in nodes):
            raise ValueError(f"flow {flow_id}: every node needs an id")
        return Flow(flow_id=flow_id, domain=domain, function=function,
                    description=str(data.get("description") or ""),
                    options=dict(data.get("options") or {}),
                    nodes=tuple({"id": n["id"], "op": n["op"], "needs": tuple(n.get("needs") or ()),
                                 "config": dict(n.get("config") or {})} for n in nodes),
                    metrics=tuple(data.get("metrics") or ()))

    def describe(self):
        return {"flow_id": self.flow_id, "domain": self.domain, "function": self.function,
                "description": self.description, "options": self.options,
                "nodes": [dict(n) for n in self.nodes], "metrics": list(self.metrics)}


class FlowRegistry:
    def __init__(self, settings):
        self.flows = {}
        dirs = [PACKAGE_FLOWS]
        data_dir = Path(settings.data_dir) / "flows"
        if data_dir.is_dir():
            dirs.append(data_dir)
        for directory in dirs:
            for path in sorted(directory.glob("*.yaml")):
                try:
                    flow = Flow.load(path)
                except ValueError:
                    continue
                self.flows[flow.flow_id] = flow

    def list(self, domain=None, function=None):
        return [flow for flow in self.flows.values()
                if (domain is None or flow.domain == domain)
                and (function is None or flow.function == function)]

    def get(self, flow_id):
        flow = self.flows.get(flow_id)
        if flow is None:
            raise KeyError(flow_id)
        return flow