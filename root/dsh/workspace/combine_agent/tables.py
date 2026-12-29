"""HTML 表格 → 结构化单元格，供 DuckDB 做跨表计算。

只做“能被 SQL 稳定查询”的必要恢复：colspan 展开、表头识别、数值列解析。
rowspan 不做合并（语料中主要出现在表头，合并后仍能按列名查询）。
"""
from __future__ import annotations

import html as htmlmod
import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

from .corpus import Block, Document

CAPTION_RE = re.compile(r"</table>\s*(.*)", re.S)
NUMERIC_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")
DATASET_RE = re.compile(r"(MOT17|MOT20|DanceTrack|KITTI)", re.I)


class _TableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows: list[list[tuple[str, int]]] = []
        self._row: list[tuple[str, int]] | None = None
        self._cell: list[str] | None = None
        self._span = 1

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
            self._span = max(1, int(a.get("colspan") or 1))
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            text = re.sub(r"\s+", " ", "".join(self._cell)).strip()
            self._row.append((text, self._span))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def parse_html_table(text: str) -> tuple[list[list[str]], str]:
    body = text.split("</table>")[0] + "</table>"
    p = _TableParser()
    p.feed(body)
    rows: list[list[str]] = []
    for raw in p.rows:
        out: list[str] = []
        for value, span in raw:
            out.append(value)
            out.extend([""] * (span - 1))
        rows.append(out)
    caption = ""
    m = CAPTION_RE.search(text)
    if m:
        caption = re.sub(r"\s+", " ", m.group(1)).strip()
    return rows, caption


def _to_number(value: str) -> float | None:
    s = value.replace(",", "").replace("%", "").strip()
    if not s or s in {"-", "–", "—", "N/A", "="}:
        return None
    m = NUMERIC_RE.search(s)
    if not m:
        return None
    # 只接受“整体是数字”的单元格，避免把 "1st" "MOT17" 当数值
    rest = NUMERIC_RE.sub("", s).strip()
    if rest and rest not in {"↑", "↓", "±"}:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


@dataclass
class TableRecord:
    table_id: str
    document_id: str
    block_id: str
    page: int | None
    caption: str
    rows: list[list[str]]
    header_rows: int = 1
    headers: list[str] = field(default_factory=list)
    dataset: str | None = None

    @property
    def n_rows(self) -> int:
        return len(self.rows)

    @property
    def n_cols(self) -> int:
        return max((len(r) for r in self.rows), default=0)

    def to_dict(self) -> dict:
        return {"table_id": self.table_id, "document_id": self.document_id,
                "block_id": self.block_id, "page": self.page,
                "caption": self.caption, "rows": self.n_rows, "cols": self.n_cols,
                "headers": self.headers, "dataset": self.dataset}


GENERIC_DATASET_STOP = {
    "test", "train", "training", "validation", "val", "results", "result",
    "table", "figure", "benchmark", "benchmarks", "dataset", "datasets",
    "ablation", "comparison", "performance", "evaluation", "experiments",
    "experiment", "method", "methods", "model", "models", "setting",
    "settings", "metrics", "metric", "task", "tasks", "video", "videos",
}
GENERIC_DATASET_RES = (
    re.compile(r"\b(?:on|over|in|for)\s+([A-Z][A-Za-z0-9][A-Za-z0-9_.+\-]{1,32})"),
    re.compile(r"\b([A-Z][A-Za-z0-9][A-Za-z0-9_.+\-]{1,32})\s+"
               r"(?:test\s*set|test|val|validation\s*set|benchmark)\b"),
)


def dataset_of(caption: str) -> str | None:
    found = list(dict.fromkeys(m.group(1).lower() for m in DATASET_RE.finditer(caption)))
    if len(found) == 1:
        split = "val" if re.search(r"-val|validation", caption, re.I) else "test"
        return f"{found[0]}-{split}"
    if len(found) > 1:
        return None
    # 任意上传文档：从 “on ToyBench”“ToyBench test set” 这类 caption 里取一个
    cands: list[str] = []
    for rx in GENERIC_DATASET_RES:
        for m in rx.finditer(caption or ""):
            raw = m.group(1).strip(" .,;:()[]")
            low = raw.lower()
            if len(raw) < 3 or low in GENERIC_DATASET_STOP:
                continue
            if not re.search(r"[A-Za-z]", raw):
                continue
            # 优先 CamelCase / 含数字 / 含连字符的名字，避免普通英文词
            if not (re.search(r"\d", raw) or re.search(r"[a-z][A-Z]", raw)
                    or "-" in raw or "_" in raw):
                continue
            cands.append(low)
    cands = list(dict.fromkeys(cands))
    if len(cands) != 1:
        return None
    split = ""
    if re.search(r"test\s*set|\btest\b", caption, re.I):
        split = "-test"
    elif re.search(r"val\b|validation", caption, re.I):
        split = "-val"
    return cands[0] + split


def build_tables(doc: Document) -> list[TableRecord]:
    out = []
    n = 0
    for b in doc.blocks:
        if b.type != "table":
            continue
        rows, caption = parse_html_table(b.text)
        if not rows:
            continue
        n += 1
        header_rows = 1
        # 第二行如果也是纯标签（非数值），算作第二层表头
        if len(rows) > 2 and all(_to_number(c) is None for c in rows[1] if c):
            header_rows = 2
        headers = []
        width = max(len(r) for r in rows)
        for c in range(width):
            parts = []
            for hr in range(header_rows):
                v = rows[hr][c] if c < len(rows[hr]) else ""
                if v:
                    parts.append(v)
            headers.append(" / ".join(parts))
        out.append(TableRecord(
            table_id=f"{doc.document_id}:t{n}", document_id=doc.document_id,
            block_id=b.block_id, page=b.page_index, caption=caption,
            rows=rows, header_rows=header_rows, headers=headers,
            dataset=dataset_of(caption)))
    return out


def table_rows_json(rec: TableRecord) -> str:
    return json.dumps(rec.rows, ensure_ascii=False)