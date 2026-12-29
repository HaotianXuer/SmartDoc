"""SQLite registry, task snapshots, evidence and coverage. Files are immutable."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .model import encode


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def contained(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root.resolve()):
        raise ValueError("path is outside the document store")
    return candidate


class Missing(LookupError):
    pass


class Store:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        with self.transaction() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(Path(__file__).with_name("schema.sql").read_text())

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.root / "registry.sqlite3", timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def publish(self, version, sections, blocks, assets):
        with self.transaction() as db:
            db.execute("INSERT OR IGNORE INTO documents(doc_id, workspace) VALUES(?, ?)",
                       (version["doc_id"], version["workspace_id"]))
            doc = db.execute("SELECT workspace, archived FROM documents WHERE doc_id=?",
                             (version["doc_id"],)).fetchone()
            if not doc or doc["workspace"] != version["workspace_id"] or doc["archived"]:
                raise Missing("document is unavailable")
            db.execute("INSERT INTO versions VALUES(?,?,?,?,?,?)",
                       (version["version_id"], version["doc_id"], version["content_hash"],
                        version["status"], version["created_at"], encode(version)))
            db.executemany("INSERT INTO sections VALUES(?,?,?,?)",
                           ((s["section_id"], version["version_id"], s["ordinal"], encode(s)) for s in sections))
            db.executemany("INSERT INTO blocks VALUES(?,?,?,?,?,?)",
                           ((b["block_id"], version["version_id"], b["ordinal"], b["type"],
                             b["text"], encode({k: v for k, v in b.items() if k != "text"})) for b in blocks))
            db.executemany("INSERT INTO assets VALUES(?,?,?,?)",
                           ((a["asset_id"], version["version_id"], a["block_id"], encode(a)) for a in assets))

    def list_versions(self, workspace, doc_id=None, *, current=True):
        with self.transaction() as db:
            rows = db.execute(
                "SELECT v.metadata FROM versions v JOIN documents d USING(doc_id) "
                "WHERE d.workspace=? AND NOT d.archived AND (? IS NULL OR d.doc_id=?) "
                "ORDER BY v.created_at DESC, v.version_id",
                (workspace, doc_id, doc_id),
            )
            result = [json.loads(row["metadata"]) for row in rows]
        if not current:
            return result
        latest = {}
        for version in result:
            latest.setdefault(version["doc_id"], version)
        return list(latest.values())

    def version(self, workspace, version_id, *, historical=False):
        with self.transaction() as db:
            row = db.execute(
                "SELECT v.metadata FROM versions v JOIN documents d USING(doc_id) "
                "WHERE v.version_id=? AND d.workspace=? AND (? OR NOT d.archived)",
                (version_id, workspace, historical),
            ).fetchone()
        if row is None:
            raise Missing("document version is unavailable")
        return json.loads(row["metadata"])

    def archive(self, workspace, doc_id):
        with self.transaction() as db:
            if not db.execute("UPDATE documents SET archived=1 WHERE workspace=? AND doc_id=?",
                              (workspace, doc_id)).rowcount:
                raise Missing("document is unavailable")

    def index(self, workspace, version_id, *, historical=False):
        self.version(workspace, version_id, historical=historical)
        with self.transaction() as db:
            blocks = [
                {**json.loads(row["metadata"]), "text": row["text"]}
                for row in db.execute("SELECT metadata, text FROM blocks WHERE version_id=? ORDER BY ordinal",
                                      (version_id,))
            ]
            sections = [json.loads(row[0]) for row in db.execute(
                "SELECT metadata FROM sections WHERE version_id=? ORDER BY ordinal", (version_id,))]
            assets = [json.loads(row[0]) for row in db.execute(
                "SELECT metadata FROM assets WHERE version_id=?", (version_id,))]
        return blocks, sections, assets

    def asset(self, workspace, version_id, asset_id, *, historical=False):
        self.version(workspace, version_id, historical=historical)
        with self.transaction() as db:
            row = db.execute("SELECT metadata FROM assets WHERE version_id=? AND asset_id=?",
                             (version_id, asset_id)).fetchone()
        if row is None:
            raise Missing("asset is unavailable")
        return json.loads(row[0])

    def sections(self, workspace, version_id):
        self.version(workspace, version_id)
        with self.transaction() as db:
            return [json.loads(row[0]) for row in db.execute(
                "SELECT metadata FROM sections WHERE version_id=? ORDER BY ordinal", (version_id,))]

    def section(self, workspace, version_id, section_id, offset, limit):
        self.version(workspace, version_id)
        with self.transaction() as db:
            row = db.execute("SELECT metadata FROM sections WHERE version_id=? AND section_id=?",
                             (version_id, section_id)).fetchone()
            if row is None:
                raise Missing("section is unavailable")
            section = json.loads(row[0])
            start, end = section["block_range"]
            blocks = [{**json.loads(row["metadata"]), "text": row["text"]}
                      for row in db.execute(
                          "SELECT metadata,text FROM blocks WHERE version_id=? AND ordinal BETWEEN ? AND ? "
                          "ORDER BY ordinal LIMIT ?", (version_id, start + offset, end, limit + 1))]
            return {"section": section, "blocks": blocks[:limit],
                    "next_offset": offset + limit if len(blocks) > limit else None}

    def block(self, workspace, version_id, block_id, *, historical=False):
        self.version(workspace, version_id, historical=historical)
        with self.transaction() as db:
            row = db.execute("SELECT metadata,text FROM blocks WHERE version_id=? AND block_id=?",
                             (version_id, block_id)).fetchone()
        if row is None:
            raise Missing("block is unavailable")
        return {**json.loads(row["metadata"]), "text": row["text"]}

    def search(self, workspace, version_ids, term, limit=30, *, historical=False):
        """Literal substring navigation works for Chinese without a word segmenter."""
        out = []
        for version_id in version_ids:
            self.version(workspace, version_id, historical=historical)
            with self.transaction() as db:
                rows = db.execute(
                    "SELECT metadata,text FROM blocks WHERE version_id=? AND instr(lower(text), lower(?)) > 0 "
                    "ORDER BY ordinal LIMIT ?", (version_id, term, limit + 1 - len(out)))
                out.extend({**json.loads(row["metadata"]), "text": row["text"]} for row in rows)
            if len(out) > limit:
                break
        return out

    def asset_path(self, version, asset):
        if asset["version_id"] != version["version_id"] or not asset.get("path"):
            raise Missing("asset is unavailable")
        return contained(contained(self.root, version["parsed_path"]), asset["path"])

    def session(self, workspace, session_id):
        with self.transaction() as db:
            row = db.execute("SELECT metadata FROM sessions WHERE workspace=? AND session_id=?",
                             (workspace, session_id)).fetchone()
        return json.loads(row[0]) if row else {}

    def session_versions(self, workspace, session_id):
        session = self.session(workspace, session_id)
        if "active_version_ids" in session:
            return session["active_version_ids"]
        if task_id := session.get("last_task_id"):
            return [v["version_id"] for v in self.task(workspace, task_id)["plan"]["snapshot"]]
        return []

    def select_session_versions(self, workspace, session_id, version_ids):
        with self.transaction() as db:
            doc_ids = []
            for version_id in version_ids:
                row = db.execute(
                    "SELECT v.doc_id FROM versions v JOIN documents d USING(doc_id) "
                    "WHERE d.workspace=? AND NOT d.archived AND v.version_id=?", (workspace, version_id),
                ).fetchone()
                if not row:
                    raise Missing("selected document version is unavailable")
                if row["doc_id"] not in doc_ids:
                    doc_ids.append(row["doc_id"])
            db.execute("INSERT OR REPLACE INTO sessions VALUES(?,?,?)", (
                workspace, session_id, encode({"active_version_ids": version_ids, "active_doc_ids": doc_ids}),
            ))

    def create_task(self, plan):
        task_id = plan["task_id"]
        stamp = now()
        with self.transaction() as db:
            db.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?,NULL)",
                       (task_id, plan["workspace_id"], plan["session_id"], "pending", stamp, stamp, encode(plan)))
            rows = db.execute("SELECT metadata FROM sessions WHERE workspace=? AND session_id=?",
                              (plan["workspace_id"], plan["session_id"])).fetchone()
            session = json.loads(rows[0]) if rows else {}
            turns = [*session.get("recent_turns", []), {"task_id": task_id, "question": plan["query"]}][-5:]
            db.execute("INSERT OR REPLACE INTO sessions VALUES(?,?,?)",
                       (plan["workspace_id"], plan["session_id"], encode({
                           "last_task_id": task_id, "recent_turns": turns,
                           "active_doc_ids": [v["doc_id"] for v in plan["snapshot"]],
                           "active_version_ids": [v["version_id"] for v in plan["snapshot"]],
                           "constraints": plan["constraints"],
                       })))
            for version in plan["snapshot"]:
                if db.execute("SELECT 1 FROM versions v JOIN documents d USING(doc_id) "
                              "WHERE d.workspace=? AND v.version_id=? AND v.doc_id=?",
                              (plan["workspace_id"], version["version_id"], version["doc_id"])).fetchone() is None:
                    raise Missing("task snapshot includes an unavailable version")
                db.execute(
                    "INSERT INTO coverage(task_id,version_id,object_id,kind) "
                    "SELECT ?,version_id,block_id,'text' FROM blocks WHERE version_id=? AND text!=''",
                    (task_id, version["version_id"]),
                )
                db.execute(
                    "INSERT INTO coverage(task_id,version_id,object_id,kind,input_state,extraction_state,error) "
                    "SELECT ?,version_id,asset_id,'visual',"
                    "CASE WHEN ready THEN 'parsed' ELSE 'unresolved' END,"
                    "CASE WHEN ready THEN 'pending' ELSE 'unresolved' END,"
                    "CASE WHEN ready THEN NULL ELSE 'asset is missing' END "
                    "FROM (SELECT version_id,asset_id,json_extract(metadata,'$.extraction_status')='ready' AS ready "
                    "FROM assets WHERE version_id=? AND json_extract(metadata,'$.visual_required'))",
                    (task_id, version["version_id"]),
                )

    def task(self, workspace, task_id):
        with self.transaction() as db:
            row = db.execute("SELECT * FROM tasks WHERE workspace=? AND task_id=?",
                             (workspace, task_id)).fetchone()
        if row is None:
            raise Missing("task is unavailable")
        return {**dict(row), "plan": json.loads(row["plan"]),
                "result": json.loads(row["result"]) if row["result"] else None}

    def task_state(self, task_id, state, *, plan=None, result=None):
        with self.transaction() as db:
            db.execute("UPDATE tasks SET status=?, updated_at=?, plan=coalesce(?,plan), result=coalesce(?,result) "
                       "WHERE task_id=?", (state, now(), encode(plan) if plan else None,
                                           encode(result) if result is not None else None, task_id))

    def interrupt(self):
        """A single API process owns execution. Preserve state after a process restart."""
        with self.transaction() as db:
            db.execute("UPDATE tasks SET status='interrupted',updated_at=? "
                       "WHERE status IN ('pending','running','verifying','synthesizing')", (now(),))
            db.execute("UPDATE jobs SET state='interrupted' "
                       "WHERE state IN ('pending','ready','running','retry_wait')")

    def job(self, task_id, job_id, state, attempt, metadata):
        with self.transaction() as db:
            db.execute("INSERT INTO jobs VALUES(?,?,?,?,?) ON CONFLICT(task_id,job_id) "
                       "DO UPDATE SET state=excluded.state,attempt=excluded.attempt,metadata=excluded.metadata",
                       (task_id, job_id, state, attempt, encode(metadata)))

    def jobs(self, workspace, task_id):
        self.task(workspace, task_id)
        with self.transaction() as db:
            return [{**dict(row), "metadata": json.loads(row["metadata"])}
                    for row in db.execute("SELECT * FROM jobs WHERE task_id=? ORDER BY rowid", (task_id,))]

    def mark_coverage(self, task_id, object_ids, state, job_id=None, *, error=None, extraction=None):
        with self.transaction() as db:
            self._update_coverage(db, task_id, object_ids, state, job_id, error, extraction)

    @staticmethod
    def _update_coverage(db, task_id, ids, state, job_id, error, extraction):
        db.executemany(
            "UPDATE coverage SET input_state=?, extraction_state=coalesce(?,extraction_state), "
            "job_id=?, error=? WHERE task_id=? AND object_id=? AND input_state!='processed' "
            "AND NOT (input_state='failed' AND ?='submitted')",
            ((state, extraction, job_id, error, task_id, key, state) for key in ids),
        )

    def commit_reader(self, task_id, job_id, evidence, completed, *, partial=()):
        with self.transaction() as db:
            db.executemany("INSERT INTO evidence VALUES(?,?,?,?) "
                           "ON CONFLICT(task_id,evidence_id) DO NOTHING",
                           ((task_id, job_id, e["evidence_id"], encode(e)) for e in evidence))
            self._update_coverage(db, task_id, partial, "processed", job_id,
                                  "part of the reader output failed validation", "partial_output")
            self._update_coverage(db, task_id, completed, "processed", job_id, None, "valid_output")

    def coverage(self, workspace, task_id, *, details=False):
        self.task(workspace, task_id)
        with self.transaction() as db:
            rows = db.execute("SELECT * FROM coverage WHERE task_id=? ORDER BY version_id,object_id"
                              if details else
                              "SELECT version_id,kind,input_state,extraction_state,count(*) AS count "
                              "FROM coverage WHERE task_id=? GROUP BY version_id,kind,input_state,extraction_state",
                              (task_id,))
            return [dict(row) for row in rows]

    def evidence(self, workspace, task_id):
        self.task(workspace, task_id)
        with self.transaction() as db:
            return [json.loads(row[0]) for row in db.execute(
                "SELECT metadata FROM evidence WHERE task_id=? ORDER BY rowid", (task_id,))]

    def evidence_jobs(self, workspace, task_id):
        self.task(workspace, task_id)
        with self.transaction() as db:
            return dict(db.execute("SELECT evidence_id,job_id FROM evidence WHERE task_id=?", (task_id,)))

    def update_evidence(self, task_id, evidence):
        with self.transaction() as db:
            db.executemany("UPDATE evidence SET metadata=? WHERE task_id=? AND evidence_id=?",
                           ((encode(e), task_id, e["evidence_id"]) for e in evidence))

    def cached(self, key):
        with self.transaction() as db:
            row = db.execute("SELECT value FROM evidence_cache WHERE cache_key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def cache(self, key, value):
        with self.transaction() as db:
            db.execute("INSERT OR IGNORE INTO evidence_cache VALUES(?,?)", (key, encode(value)))

    # ---- additive extensions -------------------------------------------------

    def audit(self, workspace, action, *, actor="workspace", object_type=None, object_id=None, detail=None):
        with self.transaction() as db:
            db.execute("INSERT INTO audit_log(workspace,at,actor,action,object_type,object_id,detail) "
                       "VALUES(?,?,?,?,?,?,?)",
                       (workspace, now(), actor, action, object_type, object_id,
                        encode(detail) if detail is not None else None))

    def audit_log(self, workspace, *, action=None, limit=200):
        with self.transaction() as db:
            rows = db.execute(
                "SELECT * FROM audit_log WHERE workspace=? AND (? IS NULL OR action=?) "
                "ORDER BY id DESC LIMIT ?", (workspace, action, action, min(max(limit, 1), 1000)))
            return [{**dict(row), "detail": json.loads(row["detail"]) if row["detail"] else None}
                    for row in rows]

    def kg_clear(self, workspace, version_id):
        self.version(workspace, version_id, historical=True)
        with self.transaction() as db:
            db.execute("DELETE FROM kg_edges WHERE version_id=?", (version_id,))
            db.execute("DELETE FROM kg_nodes WHERE version_id=?", (version_id,))

    def kg_add(self, workspace, version_id, nodes, edges):
        self.version(workspace, version_id, historical=True)
        with self.transaction() as db:
            db.executemany(
                "INSERT INTO kg_nodes(node_id,version_id,kind,key,label,value,metadata) VALUES(?,?,?,?,?,?,?) "
                "ON CONFLICT(node_id) DO UPDATE SET label=excluded.label, value=excluded.value, metadata=excluded.metadata",
                ((n["node_id"], version_id, n["kind"], n["key"], n["label"], n.get("value"), encode(n.get("metadata", {})))
                 for n in nodes))
            db.executemany(
                "INSERT OR IGNORE INTO kg_edges(edge_id,version_id,src,dst,type,evidence_block_id,metadata) "
                "VALUES(?,?,?,?,?,?,?)",
                ((e["edge_id"], version_id, e["src"], e["dst"], e["type"], e.get("evidence_block_id"),
                  encode(e.get("metadata", {}))) for e in edges))
        return {"nodes": len(nodes), "edges": len(edges)}

    KIND_ORDER = ("CASE kind WHEN 'document' THEN 0 WHEN 'section' THEN 1 WHEN 'table' THEN 2 "
                  "WHEN 'block' THEN 3 WHEN 'definition' THEN 4 WHEN 'clause' THEN 5 "
                  "WHEN 'entity' THEN 6 ELSE 9 END")

    def kg_nodes(self, workspace, version_id, *, term=None, kind=None, kinds=None, limit=200):
        self.version(workspace, version_id, historical=True)
        where, args = ["version_id=?"], [version_id]
        selected = [k for k in (kinds or []) if k]
        if selected:
            where.append("kind IN (%s)" % ",".join("?" * len(selected)))
            args.extend(selected)
        elif kind:
            where.append("kind=?")
            args.append(kind)
        if term:
            where.append("(instr(lower(label), lower(?))>0 OR instr(lower(value), lower(?))>0)")
            args.extend([term, term])
        args.append(min(max(limit, 1), 1000))
        with self.transaction() as db:
            rows = db.execute(
                "SELECT * FROM kg_nodes WHERE " + " AND ".join(where) +
                " ORDER BY " + self.KIND_ORDER + ", label LIMIT ?", args)
            return [{**dict(row), "metadata": json.loads(row["metadata"])} for row in rows]

    def kg_edges(self, workspace, version_id, *, node_id=None, types=None, limit=1000):
        self.version(workspace, version_id, historical=True)
        types = list(types or [])
        with self.transaction() as db:
            rows = db.execute(
                "SELECT * FROM kg_edges WHERE version_id=? AND (? IS NULL OR src=? OR dst=?) "
                "AND (?=0 OR type IN (SELECT value FROM json_each(?))) ORDER BY type, edge_id LIMIT ?",
                (version_id, node_id, node_id, node_id, len(types), json.dumps(types), min(max(limit, 1), 5000)))
            return [{**dict(row), "metadata": json.loads(row["metadata"])} for row in rows]

    def kg_stats(self, workspace, version_id):
        self.version(workspace, version_id, historical=True)
        with self.transaction() as db:
            nodes = [dict(row) for row in db.execute(
                "SELECT kind, count(*) AS count FROM kg_nodes WHERE version_id=? GROUP BY kind", (version_id,))]
            edges = [dict(row) for row in db.execute(
                "SELECT type, count(*) AS count FROM kg_edges WHERE version_id=? GROUP BY type", (version_id,))]
        return {"version_id": version_id, "nodes": nodes, "edges": edges,
                "node_total": sum(row["count"] for row in nodes),
                "edge_total": sum(row["count"] for row in edges)}

    def report_create(self, report_id, workspace, flow_id, request):
        stamp = now()
        with self.transaction() as db:
            db.execute("INSERT INTO reports VALUES(?,?,?,?,?,?,?,NULL)",
                       (report_id, workspace, flow_id, "pending", stamp, stamp, encode(request)))

    def report_update(self, report_id, status, result=None):
        with self.transaction() as db:
            db.execute("UPDATE reports SET status=?, updated_at=?, result=coalesce(?,result) WHERE report_id=?",
                       (status, now(), encode(result) if result is not None else None, report_id))

    def report(self, workspace, report_id):
        with self.transaction() as db:
            row = db.execute("SELECT * FROM reports WHERE workspace=? AND report_id=?",
                             (workspace, report_id)).fetchone()
        if row is None:
            raise Missing("report is unavailable")
        return {**dict(row), "request": json.loads(row["request"]),
                "result": json.loads(row["result"]) if row["result"] else None}

    def reports(self, workspace, limit=50):
        with self.transaction() as db:
            rows = db.execute("SELECT report_id,flow_id,status,created_at,updated_at,request FROM reports "
                              "WHERE workspace=? ORDER BY created_at DESC LIMIT ?",
                              (workspace, min(max(limit, 1), 500)))
            return [{**dict(row), "request": json.loads(row["request"])} for row in rows]

    def metric_add(self, workspace, flow_id, object_type, object_id, metrics):
        with self.transaction() as db:
            db.execute("INSERT INTO metrics(workspace,flow_id,object_type,object_id,at,metrics) "
                       "VALUES(?,?,?,?,?,?) ON CONFLICT(flow_id,object_type,object_id) "
                       "DO UPDATE SET at=excluded.at, metrics=excluded.metrics",
                       (workspace, flow_id, object_type, object_id, now(), encode(metrics)))

    def metrics(self, workspace, flow_id=None, limit=200):
        with self.transaction() as db:
            rows = db.execute("SELECT * FROM metrics WHERE workspace=? AND (? IS NULL OR flow_id=?) "
                              "ORDER BY id DESC LIMIT ?",
                              (workspace, flow_id, flow_id, min(max(limit, 1), 2000)))
            return [{**dict(row), "metrics": json.loads(row["metrics"])} for row in rows]

    def fts_refresh(self, version_id):
        with self.transaction() as db:
            have = db.execute("SELECT count(*) AS n FROM blocks_fts WHERE version_id=?", (version_id,)).fetchone()["n"]
            total = db.execute("SELECT count(*) AS n FROM blocks WHERE version_id=? AND text!=''",
                               (version_id,)).fetchone()["n"]
            if have != total:
                db.execute("DELETE FROM blocks_fts WHERE version_id=?", (version_id,))
                db.execute("INSERT INTO blocks_fts(block_id,version_id,text) "
                           "SELECT block_id,version_id,text FROM blocks WHERE version_id=? AND text!=''",
                           (version_id,))
        return total
