"""Answer unambiguous tracking-metric lookups with exact source coordinates."""
from __future__ import annotations

import html
import re
from decimal import Decimal

from docpack.docpack import SPLITTABLE_METRICS
from docpack.tables import TABLE_NUMBER

from .evidence import validate_reader
from .ingestion import TABLE_ROW
from .planning import Shard, ShardPlanner

DATASET = re.compile(r"(?<![A-Za-z0-9])(?:MOT1[5678]|MOT20|DanceTrack|KITTI|CroHD|nuScenes|BDD100K)(?![A-Za-z0-9])", re.I)
CELL = re.compile(r"<t([dh])\b([^>]*)>(.*?)</t\1\s*>", re.I | re.S)
COMPARISON = re.compile(r"\b(?:and|or|compare|versus|difference|higher|lower|best|worst|average|why|explain)\b|相比|比较|最高|最低|差值|平均|为什么|分别", re.I)
TABLE_DETAILS = re.compile(r"(?:include|give|cite|show)\s+(?:the\s+)?(?:source\s+)?table(?:\s+(?:details|reference))?[.!]?|请?(?:注明|给出)表号[。！]?", re.I)
VALUE = re.compile(r"\d{1,9}(?:\.\d{1,9})?%?")
SPLITS = {
    "test": re.compile(r"\btest(?:ing)?\s+(?:set|split|server)\b|测试集", re.I),
    "validation": re.compile(r"\b(?:val|validation)\b|验证集", re.I),
    "private": re.compile(r"\bprivate\s+detect(?:or|ions?)\b|私有检测", re.I),
    "public": re.compile(r"\bpublic\s+detect(?:or|ions?)\b|公开检测", re.I),
}


def marks(text, patterns):
    return {name for name, pattern in patterns.items() if pattern.search(text)}


def token_present(text, word):
    return re.search(rf"(?<![A-Za-z0-9_-]){re.escape(word)}(?![A-Za-z0-9_-])", text, re.I) is not None


def cells(row):
    parsed = list(CELL.finditer(row))
    if any(re.search(r"\b(?:rowspan|colspan)\s*=", cell[2], re.I) for cell in parsed):
        return []
    return [" ".join(html.unescape(re.sub(r"<[^>]+>", "", cell[3])).split()) for cell in parsed]


def table_value(question, version, blocks):
    """Bind one exact row/column/scope. Fall back on ambiguity or complex tables."""
    parts = re.split(r"[?？]", question, maxsplit=1)
    if COMPARISON.search(parts[0]) or (len(parts) == 2 and parts[1].strip()
                                      and not TABLE_DETAILS.fullmatch(parts[1].strip())):
        return None
    datasets = {m[0].casefold() for m in DATASET.finditer(question)}
    metrics = [m for m in SPLITTABLE_METRICS if token_present(question, m)]
    tables = {m[1].casefold() for m in TABLE_NUMBER.finditer(question)}
    if len(datasets) != 1 or len(metrics) != 1 or len(tables) > 1:
        return None
    metric = metrics[0]
    if not (re.match(rf"\s*what\s+(?:(?:is|was)\s+(?:the\s+)?)?{re.escape(metric)}\b", parts[0], re.I)
            or re.search(r"多少|何值", parts[0])):
        return None
    requested_scope = marks(question, SPLITS)
    matches = []
    for block in blocks:
        if block["type"] != "table" or block.get("continued_from"):
            continue
        text = block["text"]
        closing = re.search(r"</table\s*>", text, re.I)
        if not closing or len(re.findall(r"<table\b", text, re.I)) != 1:
            continue
        caption = text[closing.end():].strip()
        number = TABLE_NUMBER.match(caption)
        if not number or (tables and number[1].casefold() not in tables):
            continue
        # A later sentence may mention another dataset's leaderboard.
        scope = re.split(r"[.!?](?=\s|$)|[。！？]", caption[number.end():].lstrip(" .:–-"), maxsplit=1)[0]
        if {m[0].casefold() for m in DATASET.finditer(scope)} != datasets or not requested_scope <= marks(scope, SPLITS):
            continue
        rows = [match[0] for match in TABLE_ROW.finditer(text, 0, closing.start())]
        if len(rows) < 2:
            continue
        header = cells(rows[0])
        columns = [i for i, label in enumerate(header)
                   if label.rstrip(" ↑↓").casefold() == metric.casefold()]
        if len(columns) != 1 or columns[0] == 0:
            continue
        for original in rows[1:]:
            row = cells(original)
            if not row:
                continue
            label = re.sub(r"(?:\s*\(ours\)|\s*\[[\d,\s]+\])+$", "", row[0], flags=re.I).strip()
            if len(label) < 2 or not token_present(question, label):
                continue
            if len(row) != len(header):
                return None
            value = row[columns[0]]
            if not VALUE.fullmatch(value):
                return None
            numeric = Decimal(value.rstrip("%"))
            if metric.casefold() not in {"fps", "fp", "fn", "ids", "idsw", "mt", "ml", "frag"} and numeric > 100:
                return None
            matches.append((block, rows[0], original, caption, label, metric, value, scope, number[1]))
    if len(matches) != 1:
        return None
    block, head, row, caption, label, metric, value, scope, number = matches[0]
    page = block.get("page")
    if re.search(r"[\u3400-\u9fff]", question):
        location = f"第 {page} 页表 {number}" if page is not None else f"表 {number}"
        statement = f"{label} 的 {metric} 为 {value}。来源为{location}（{scope}）。"
    else:
        location = f"Table {number} (page {page})" if page is not None else f"Table {number}"
        statement = f"{label} reports {metric} of {value} in {location}. {scope}."
    bid = block["block_id"]
    result, _ = validate_reader({
        "findings": [{
            "type": "observed_fact", "claim": statement, "dimension": metric, "entities": [label],
            "source_spans": [{"block_id": bid, "quote": quote} for quote in (head, row, caption)],
        }]
    }, version=version, blocks={bid: block}, shard=Shard((ShardPlanner.span(block),)))
    return {**result[0], "verification_status": "verified", "verification_method": "exact_table_cell"}
