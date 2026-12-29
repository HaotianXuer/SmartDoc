"""DuckDB 计算层：只暴露只读、参数化的查询接口。

- 表格进入内存库后，跨表比较（同一 tracker 在 MOT17/DanceTrack 的 HOTA）
  就是一条 SQL；不再让模型心算。
- 所有外部输入只能走 `?` 参数；语句必须是单条 SELECT/WITH，且禁用文件、
  ATTACH、PRAGMA、COPY 等副作用。
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from .config import VENDOR
from .corpus import Corpus
from .tables import TableRecord, _to_number, build_tables

sys.path.insert(0, str(VENDOR))
import duckdb  # noqa: E402

FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|attach|detach|copy|export|import|"
    r"install|load|pragma|call|vacuum|truncate|replace|grant|revoke|"
    r"read_csv|read_csv_auto|read_parquet|read_json|read_json_auto|glob|"
    r"sqlite_scan|httpfs|postgres_scan|mysql_scan)\b", re.I)
NUM_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")


class UnsafeQuery(ValueError):
    pass


def validate(sql: str) -> str:
    s = sql.strip()
    if s.endswith(";"):
        s = s[:-1].strip()
    if ";" in s:
        raise UnsafeQuery("multiple statements are not allowed")
    if not re.match(r"^(select|with)\b", s, re.I):
        raise UnsafeQuery("only SELECT/WITH queries are allowed")
    if FORBIDDEN.search(s):
        raise UnsafeQuery("query contains a forbidden keyword")
    if "--" in s or "/*" in s:
        raise UnsafeQuery("comments are not allowed")
    return s


@dataclass
class QueryResult:
    sql: str
    params: list
    columns: list[str]
    rows: list[list]
    truncated: bool = False

    def to_dict(self) -> dict:
        return {"sql": self.sql, "params": self.params, "columns": self.columns,
                "rows": self.rows, "truncated": self.truncated}


class TableDatabase:
    def __init__(self, corpus: Corpus, max_rows: int = 500):
        self.corpus = corpus
        self.max_rows = max_rows
        self.tables: list[TableRecord] = []
        for doc in corpus.documents:
            self.tables.extend(build_tables(doc))
        self.con = duckdb.connect(":memory:")
        self.con.execute("SET enable_external_access=false")
        try:
            self.con.execute("SET autoload_known_extensions=false")
            self.con.execute("SET autoinstall_known_extensions=false")
        except Exception:
            pass
        self._load()

    # ------------------------------------------------------------ load
    def _load(self) -> None:
        self.con.execute("""
            CREATE TABLE tables (
                table_id VARCHAR, document_id VARCHAR, block_id VARCHAR,
                page INTEGER, caption VARCHAR, dataset VARCHAR,
                headers_json VARCHAR, n_rows INTEGER, n_cols INTEGER
            )""")
        self.con.execute("""
            CREATE TABLE cells (
                document_id VARCHAR, table_id VARCHAR, block_id VARCHAR,
                page INTEGER, dataset VARCHAR, row_idx INTEGER, col_idx INTEGER,
                row_label VARCHAR, header VARCHAR, value VARCHAR, value_num DOUBLE
            )""")
        trows = []
        crows = []
        for rec in self.tables:
            trows.append((rec.table_id, rec.document_id, rec.block_id, rec.page,
                          rec.caption, rec.dataset or "",
                          json.dumps(rec.headers, ensure_ascii=False),
                          rec.n_rows, rec.n_cols))
            for ri in range(rec.header_rows, len(rec.rows)):
                row = rec.rows[ri]
                label = row[0] if row else ""
                for ci, value in enumerate(row):
                    header = rec.headers[ci] if ci < len(rec.headers) else f"col{ci}"
                    if ci == 0:
                        header = header or "label"
                    crows.append((rec.document_id, rec.table_id, rec.block_id,
                                  rec.page, rec.dataset or "", ri, ci, label,
                                  header, value, _to_number(value)))
        self.con.executemany("INSERT INTO tables VALUES (?,?,?,?,?,?,?,?,?)", trows)
        self.con.executemany(
            "INSERT INTO cells VALUES (?,?,?,?,?,?,?,?,?,?,?)", crows)

    # ------------------------------------------------------------ query
    def query(self, sql: str, params: list | tuple | None = None) -> QueryResult:
        s = validate(sql)
        wrapped = f"SELECT * FROM ({s}) AS q LIMIT {self.max_rows + 1}"
        cur = self.con.execute(wrapped, list(params or []))
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
        truncated = len(rows) > self.max_rows
        rows = rows[: self.max_rows]
        return QueryResult(sql=s, params=list(params or []), columns=cols,
                           rows=[list(r) for r in rows], truncated=truncated)

    def catalog(self) -> list[dict]:
        return [t.to_dict() for t in self.tables]

    def schema(self) -> dict:
        return {
            "tables": ["tables(table_id, document_id, block_id, page, caption, "
                       "dataset, headers_json, n_rows, n_cols)",
                       "cells(document_id, table_id, block_id, page, dataset, "
                       "row_idx, col_idx, row_label, header, value, value_num)"],
            "notes": [
                "dataset 形如 mot17-test / dancetrack-test / kitti-test；"
                "同一数据集有多个表时按 caption 区分。",
                "数值比较用 value_num；标题/标签用 value。",
            ],
        }

    # ------------------------------------------------------------ lookup
    def _known_datasets(self) -> set[str]:
        """库里真实存在的数据集名；用来识别“dataset”是不是表号之类的误填。"""
        if not hasattr(self, "_dataset_keys"):
            res = self.query(
                "SELECT DISTINCT lower(dataset) AS d FROM cells "
                "WHERE dataset IS NOT NULL")
            self._dataset_keys = {str(r[0]) for r in res.rows if r[0]}
        return self._dataset_keys

    def rows_for(self, metric: str, tracker: str | None = None,
                 dataset: str | None = None,
                 doc_ids: list[str] | None = None) -> list[dict]:
        sql = ("SELECT c.table_id, c.block_id, t.caption, c.dataset, c.row_label, "
               "c.header, c.value, c.value_num, c.page, c.document_id FROM cells c "
               "JOIN tables t ON t.table_id = c.table_id "
               "WHERE lower(c.header) LIKE ? AND c.value_num IS NOT NULL")
        params: list = [f"%{metric.lower()}%"]
        if dataset:
            ds = str(dataset).strip().lower()
            # 模型常把表号（"Table 3"）填进 dataset；它不是数据集名，过滤只会
            # 得到 0 行。只对库里真实存在的 dataset 施加过滤，其余当提示忽略。
            if ds in self._known_datasets():
                sql += " AND lower(c.dataset) = ?"
                params.append(ds)
        if tracker:
            sql += " AND lower(c.row_label) LIKE ?"
            params.append(f"%{tracker.lower()}%")
        if doc_ids:
            sql += " AND c.document_id IN (" + ",".join("?" for _ in doc_ids) + ")"
            params.extend(doc_ids)
        res = self.query(sql, params)
        out = []
        for row in res.rows:
            out.append(dict(zip(res.columns, row)))
        return out

    def table_value(self, metric: str, tracker: str, dataset: str,
                    doc_ids: list[str] | None = None) -> dict:
        rows = self.rows_for(metric, tracker, dataset, doc_ids)
        # 优先精确行名，其次最短的包含匹配（避免 "OC-SORT + Linear Interp"）
        target = tracker.strip().lower()
        exact = [r for r in rows if str(r["row_label"]).strip().lower() == target]
        cand = exact or sorted(rows, key=lambda r: len(str(r["row_label"])))
        if not cand:
            return {"ok": False, "reason": "no matching cell",
                    "metric": metric, "tracker": tracker, "dataset": dataset}
        # 同表同列可能有多条（重复表头），取第一条并附全部
        picks = [c for c in cand if c["table_id"] == cand[0]["table_id"]
                 and c["header"] == cand[0]["header"]]
        return {"ok": True, "metric": metric, "tracker": tracker,
                "dataset": dataset, "value": picks[0]["value_num"],
                "cells": picks, "ambiguous": len(picks) > 1}

    def _parse_numeric(self, question: str) -> dict | None:
        """从问题里解析「指标 + tracker + 数据集」；缺一项就不触发。"""
        q = question.lower()
        metrics = [m for m in ("hota", "mota", "idf1", "assa", "assr", "deta", "frag")
                   if m in q]
        if not metrics:
            return None
        datasets = []
        for m in re.finditer(r"(mot17|mot20|dancetrack|kitti)", q):
            name = m.group(1)
            part = "val" if re.search(rf"{name}[^.]{{0,40}}(val|validation)", q) else "test"
            datasets.append(f"{name}-{part}")
        datasets = list(dict.fromkeys(datasets))
        if not datasets:
            return None
        row_names = sorted({str(t.rows[ri][0]).strip()
                            for t in self.tables for ri in range(t.header_rows, len(t.rows))
                            if t.rows[ri]})
        tracker = None
        for name in sorted(row_names, key=len, reverse=True):
            if name and name.lower() in q:
                tracker = name
                break
        if not tracker:
            return None
        return {"metric": metrics[0], "tracker": tracker, "datasets": datasets}

    def answer_numeric(self, question: str,
                       doc_ids: list[str] | None = None) -> dict | None:
        """确定性数值问答；doc_ids 有多个时做跨文档同指标比较。"""
        parsed = self._parse_numeric(question)
        if not parsed:
            return None
        metric, tracker, datasets = parsed["metric"], parsed["tracker"], parsed["datasets"]

        if doc_ids and len(doc_ids) > 1:
            # 跨文档：同一 metric × tracker × dataset，逐篇取值；至少两篇命中才成对比。
            hits = []
            for did in doc_ids:
                got = self.table_value(metric, tracker, datasets[0], [did])
                if got.get("ok"):
                    hits.append({**got, "doc_id": did})
            if len(hits) >= 2:
                values = [h["value"] for h in hits]
                hi = max(range(len(hits)), key=lambda i: values[i])
                lo = min(range(len(hits)), key=lambda i: values[i])
                return {"ok": True, "kind": "cross_doc", "metric": metric,
                        "tracker": tracker, "dataset": datasets[0],
                        "values": hits, "difference": round(values[hi] - values[lo], 4),
                        "highest": hits[hi]["doc_id"], "lowest": hits[lo]["doc_id"],
                        "sql": "table_value() × 每篇（参数化查询，doc_id 过滤）"}
            if len(hits) == 1:
                got = dict(hits[0])
                got.pop("doc_id", None)
                got["kind"] = "cell"
                got["doc_id"] = hits[0]["doc_id"]
                got["sql"] = ("SELECT value_num FROM cells WHERE lower(header) LIKE ? "
                              "AND lower(row_label)=? AND dataset=? AND document_id=? "
                              "— 全部走 ? 参数")
                return got
            return None

        if len(datasets) >= 2:
            vals = []
            for ds in datasets[:2]:
                got = self.table_value(metric, tracker, ds, doc_ids)
                if not got.get("ok"):
                    return {"ok": False, "reason": got.get("reason"),
                            "metric": metric, "tracker": tracker, "dataset": ds}
                vals.append(got)
            diff = round(vals[0]["value"] - vals[1]["value"], 4)
            return {"ok": True, "kind": "compare", "metric": metric,
                    "tracker": tracker, "values": vals, "difference": diff,
                    "sql": "table_value() × 2（参数化查询）"}
        got = self.table_value(metric, tracker, datasets[0], doc_ids)
        if not got.get("ok"):
            return None
        got["kind"] = "cell"
        got["sql"] = ("SELECT value_num FROM cells WHERE lower(header) LIKE ? "
                      "AND lower(row_label)=? AND dataset=? — 全部走 ? 参数")
        return got


def load_tables(corpus: Corpus) -> TableDatabase:
    return TableDatabase(corpus)