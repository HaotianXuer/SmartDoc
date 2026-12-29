"""LLM 主答层：检索/计算只提供材料，最终回答由大模型完成。

两段式：
1. plan：看证据包 + 表格目录，决定是否需要精确计算（DuckDB 工具调用）；
2. answer：带 E/C 引用作答，机械校验引用是否真实存在。

每一步的 prompt、原始响应、usage、计算过程都由 pipeline 写入 trace/result。
"""
from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation

from . import llm
from .duckdb_tool import TableDatabase
from .tables import _to_number

ROUTE_PROMPT = """你是这条文档流水线的规划模型。现在还没有读正文，只根据问题和章节目录，
决定每篇文档的阅读范围。

用户问题：
{question}

文档与章节目录：
{toc}

为每篇文档选择一种范围：
- "candidates"：问题只需要局部事实、某个方法细节、具体数值，或指定表格/指标/模型的
  对比；给出 1-4 条定位查询（表题、指标名、模型名、章节名；英文文档用英文关键词）。
  数值表由 DuckDB 对全文档建索引，不需要读全文也能查。
- "full"：问题要求全局覆盖（总结、综述、枚举全部贡献/实验、跨章节比较），
  或文档本身很短（tokens 很小），或确实拿不准问题范围。

规则：先判断“是否要求全局覆盖”。只要具体数值或单表对比，选 candidates，
不要因为“数值可能分散”就一律 full；只有真正拿不准范围时才选 full。
queries 只用于检索，不是答案；不要引用正文。
只输出 JSON，不要 markdown，不要解释：
{{"reading_plan":[{{"doc_id":"<目录里的 doc_id>","scope":"candidates|full",
  "queries":["关键词"],"reason":"一句话"}}],"reason":"总体判断"}}
"""

DOC_PICK_PROMPT = """你是文档路由模型。根据问题，从“可用文档”里选出回答所需的文档。

用户问题：
{question}

可用文档：
{catalog}

规则：
- 问题点名了论文标题、方法名或数据集 → 只选对应的文档（可以多篇）。
- 问题要求对比、汇总或跨文档 → 选所有相关文档。
- 不确定就选全部文档；至少选一篇。
- 不要解释检索过程，也不要引用正文。
只输出 JSON，不要 markdown：
{{"doc_ids":["<目录里的 doc_id>"],"reason":"一句话"}}
"""

PLAN_PROMPT = """你是这条文档流水线的主答模型。检索器已经给你材料：证据句子和可查询的表格目录。
现在先不要写最终答案，只决定“是否需要精确计算”。计算由只读 DuckDB 工具执行，你负责提出查询。

用户问题：
{question}

文档：
{documents}

证据包（每条有 E 编号；只能把这些当作事实来源）：
{evidence}

表格目录（metric/tracker/dataset 必须来自这里或证据原文）：
{catalog}

只输出 JSON，不要 markdown，不要解释：
{{"reason":"一句话说明是否需要计算","calculations":[
  {{"id":"C1","tool":"table_lookup","metric":"HOTA","tracker":"OC-SORT","dataset":"dancetrack-test","doc_id":"<文档 id>"}},
  {{"id":"C2","tool":"table_difference","metric":"HOTA","tracker":"OC-SORT","datasets":["mot17-test","dancetrack-test"],"doc_id":"<文档 id>"}},
  {{"id":"C3","tool":"doc_difference","metric":"HOTA","tracker":"OC-SORT","dataset":"dancetrack-test","doc_ids":["<文档 id>","<文档 id>"]}}
]}}

规则：
- table_lookup：查一个精确值；table_difference：同一文档两个数据集的差值；
  doc_difference：同一指标在不同文档间的差值。最多 4 条。
- metric 必须与表格目录 metrics 列表中的某一项**完全一致**（包括
  "Overall / PC(↑)" 这类维度前缀），不能简写成 "PC(↑)"；tracker 必须是
  rows 里的行名原文。
- dataset 只能填表格目录里 `dataset=` 的真实值；`dataset=-` 表示该表没有数据集，
  请留空。**不要填 "Table 3" 这类表号**——表号不是 dataset，会导致查不到。
  同一张表内两个模型/两行的差值，分别做两次 table_lookup 即可。
- metric/tracker/dataset 都必须能在表格目录或证据里找到原文；找不到就不要请求。
- 不需要计算就返回 {{"reason":"...","calculations":[]}}；禁止心算，禁止编造数字。
- 不要输出最终答案。
"""

ANSWER_PROMPT = """你是这条文档流水线的主答模型。请只依据 EVIDENCE 与 CALCULATIONS 回答用户问题。

用户问题：
{question}

文档：
{documents}

EVIDENCE（事实来源；每条有 E 编号）：
{evidence}

CALCULATIONS（工具刚算出的结果；每条有 C 编号；数值只能引用这里）：
{calculations}

对话历史（同一对话此前轮次；只用来理解指代与承接，不是事实来源，
不要从中取材，也不要在答案里复述它）：
{conversation}

要求：
- {language_rule}
- 先直接回答用户问到的每一点；多篇文档时按文档分段作答。
- 多轮追问（“它/这两个/上面说的”）先结合对话历史还原指代，事实仍必须来自
  EVIDENCE 与 CALCULATIONS；历史里的旧编号不要复用。
- “哪些/几个/分别/多少”这类问题以 EVIDENCE 里 INVENTORY 的计数与逐条清单为准；
  逐条列出时用 [E##] 引用对应条目，不要把“片段不足”当结论。
- 只有 EVIDENCE 确实不含某一点时，才用一句话指出缺什么（放在答案末尾），
  不要用“提供的片段/文档片段”开头，也不要整段只讲缺失。
- 用专家口吻直接作答；禁止出现「证据包」「提供的片段」「文档片段」「EVIDENCE」
  「INVENTORY」「上下文检查点」「检索结果」这类内部用语，也不要描述你收到了哪些材料。
- 每个事实句末尾加引用，如 [E3]；每个数值/差值句加 [C1]。
- 不要使用 EVIDENCE/CALCULATIONS 之外的任何知识。
- 保持简洁、可核对。
- 只输出 JSON，不要 markdown 代码围栏：
{{"answer":"最终答案正文","citations":["E1","E3"],"calculations_used":["C1"],"confidence":"high|medium|low","caveats":["..."]}}
"""


def _clip(text: str, n: int) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def _context(doc, ev) -> str:
    block = doc.block(ev.block_id)
    text = block.text or ev.quote
    pos = text.find(ev.quote)
    if pos < 0:
        pos = text.find(ev.claim)
    if pos < 0:
        return _clip(text, 560)
    start = max(0, pos - 220)
    return _clip(text[start:start + 620], 560)


_INVENTORY_ASK = re.compile(
    r"公式|方程|等式|equation|formula|表|table|图|figure|多少|几个|哪些|列出|列举|分别|"
    r"how many|list|which|所有|全部", re.I)


def _inv_quote(block) -> str:
    text = re.sub(r"\s+", " ", block.text or "").strip()
    if block.type == "table":
        rows = text.count("<tr")
        text = re.sub(r"<[^>]+>", " ", text)
        return f"(table rows={rows}) {_clip(text, 220)}"
    return _clip(text, 240)


def inventory_pack(works, question: str, n: int, tag_to_eid, tag_meta,
                   cap: int = 24) -> tuple[list[str], int]:
    """每篇一条结构清单；列举类问题再逐条展开公式/表格块（都带 E 编号，可直接引用）。"""
    detailed = bool(_INVENTORY_ASK.search(question or ""))
    lines: list[str] = []
    for w in works:
        doc = w.doc
        eqs = [b for b in doc.blocks if b.type == "equation" and (b.text or "").strip()]
        tabs = [b for b in doc.blocks if b.type == "table" and (b.text or "").strip()]
        figs = [b for b in doc.blocks if b.type in ("image", "chart")]
        lines.append(f"INVENTORY doc={doc.document_id} | {doc.title} | "
                     f"equations={len(eqs)} tables={len(tabs)} figures={len(figs)}")
        if not detailed:
            continue
        for kind, items in (("equation", eqs), ("table", tabs)):
            for b in items[:cap]:
                n += 1
                tag = f"E{n}"
                tag_to_eid[tag] = f"inventory:{b.block_id}"
                tag_meta[tag] = {"evidence_id": f"inventory:{b.block_id}",
                                 "doc_id": doc.document_id, "doc_title": doc.title,
                                 "block_id": b.block_id, "section_id": b.section_id,
                                 "page": b.page_index, "verification": "structural",
                                 "claim": f"{kind} at p{(b.page_index or 0) + 1}",
                                 "quote": _inv_quote(b),
                                 "context": "structural inventory (not a claim)"}
                lines.append(f"[{tag}] doc={doc.document_id} | {doc.title} | "
                             f"p{b.page_index} | section={b.section_id} | "
                             f"status=structural | kind={kind}\n"
                             f"quote: {_inv_quote(b)}")
            if len(items) > cap:
                lines.append(f"(… {doc.title}: {len(items) - cap} more {kind}s not listed)")
    return lines, n


def evidence_pack(corpus, works, question: str = "") -> tuple[str, dict[str, str], dict[str, dict]]:
    """返回 (prompt 文本, E 标签→evidence_id, E 标签→元数据)。"""
    lines: list[str] = []
    tag_to_eid: dict[str, str] = {}
    tag_meta: dict[str, dict] = {}
    n = 0
    for w in works:
        for ev in w.evidence:
            n += 1
            tag = f"E{n}"
            tag_to_eid[tag] = ev.evidence_id
            tag_meta[tag] = {"evidence_id": ev.evidence_id, "doc_id": ev.doc_id,
                             "doc_title": w.doc.title, "block_id": ev.block_id,
                             "section_id": ev.section_id, "page": ev.page,
                             "verification": ev.verification_status,
                             "claim": ev.claim, "quote": ev.quote,
                             "context": _context(w.doc, ev)}
            lines.append(
                f"[{tag}] doc={ev.doc_id} | {w.doc.title} | p{ev.page} | "
                f"section={ev.section_id} | status={ev.verification_status or 'unverified'}\n"
                f"quote: {_clip(ev.quote, 420)}\n"
                f"context: {_context(w.doc, ev)}")
    inv_lines, n = inventory_pack(works, question, n, tag_to_eid, tag_meta)
    lines.extend(inv_lines)
    return "\n\n".join(lines), tag_to_eid, tag_meta


def table_catalog(db: TableDatabase, doc_ids: list[str],
                  max_rows: int = 10) -> str:
    """把选中文档的表格压成 LLM 可读目录；不暴露原始 SQL 或文件。"""
    lines: list[str] = []
    k = 0
    for rec in db.tables:
        if rec.document_id not in doc_ids:
            continue
        k += 1
        metrics = []
        for ci, header in enumerate(rec.headers):
            if ci == 0:
                continue
            if any(_to_number(row[ci]) is not None
                   for row in rec.rows[rec.header_rows:]
                   if ci < len(row)):
                metrics.append(header)
        labels = [str(row[0]).strip() for row in rec.rows[rec.header_rows:]
                  if row and str(row[0]).strip()]
        lines.append(
            f"[T{k}] doc={rec.document_id} table={rec.table_id} page={rec.page} "
            f"dataset={rec.dataset or '-'}\n"
            f"caption: {_clip(rec.caption, 160)}\n"
            f"metrics: {metrics or ['(none)']}\n"
            f"rows: {labels[:max_rows]}{' …' if len(labels) > max_rows else ''}")
    return "\n\n".join(lines) if lines else "(no numeric tables for selected documents)"


def documents_text(ingest_docs: list[dict]) -> str:
    return "\n".join(
        f"- doc_id={d['doc_id']} | {d['title']} | {d['blocks']} blocks | "
        f"{d['tokens']} tokens" for d in ingest_docs)


def _calc_label(req: dict, idx: int) -> str:
    return str(req.get("id") or f"C{idx}")


def run_calculations(db: TableDatabase, requests: list[dict],
                     doc_ids: list[str]) -> list[dict]:
    """执行 LLM 提出的只读查询；每个结果都保留请求、操作数、算式和来源。"""
    out: list[dict] = []
    allowed = set(doc_ids)
    for i, req in enumerate(requests or [], 1):
        cid = _calc_label(req, i)
        tool = str(req.get("tool") or "table_lookup")
        metric = str(req.get("metric") or "").strip()
        tracker = str(req.get("tracker") or "").strip()
        item = {"id": cid, "request": req, "tool": tool, "ok": False}
        if not metric or not tracker:
            item["error"] = "metric and tracker are required"
            out.append(item)
            continue

        def one(dataset: str, doc_id: str) -> dict:
            if doc_id not in allowed:
                return {"ok": False, "reason": "doc_id not in selected documents"}
            return db.table_value(metric, tracker, dataset, [doc_id])

        if tool == "table_lookup":
            dataset = str(req.get("dataset") or "")
            doc_id = str(req.get("doc_id") or "")
            got = one(dataset, doc_id)
            item.update({"ok": bool(got.get("ok")), "dataset": dataset,
                         "doc_id": doc_id, "result": got})
            if got.get("ok"):
                item["value"] = got["value"]
                item["source"] = {
                    "table_id": got["cells"][0]["table_id"],
                    "page": got["cells"][0]["page"],
                    "caption": got["cells"][0]["caption"]}
                item["expression"] = f"{metric}({tracker}, {dataset}) = {got['value']}"
            else:
                item["error"] = got.get("reason") or "no matching cell"
            out.append(item)
            continue

        if tool == "table_difference":
            datasets = [str(x) for x in (req.get("datasets") or [])]
            doc_id = str(req.get("doc_id") or "")
            if len(datasets) != 2:
                item["error"] = "table_difference needs exactly 2 datasets"
                out.append(item)
                continue
            vals = [one(ds, doc_id) for ds in datasets]
            operands = [{"dataset": ds, "ok": bool(v.get("ok")),
                         "value": v.get("value"), "source": (
                             v["cells"][0].get("table_id") if v.get("ok") else None)}
                        for ds, v in zip(datasets, vals)]
            item.update({"doc_id": doc_id, "operands": operands})
            if all(v.get("ok") for v in vals):
                a, b = Decimal(str(vals[0]["value"])), Decimal(str(vals[1]["value"]))
                diff = a - b
                item.update({
                    "ok": True, "value": float(diff),
                    "expression": f"{metric}({tracker}, {datasets[0]}) - "
                                  f"{metric}({tracker}, {datasets[1]}) = "
                                  f"{vals[0]['value']} - {vals[1]['value']} = {diff}",
                    "sql": "table_value() × 2，全部走 ? 参数（只读）"})
            else:
                item["error"] = "one or both dataset values not found"
            out.append(item)
            continue

        if tool == "doc_difference":
            dataset = str(req.get("dataset") or "")
            ids = [str(x) for x in (req.get("doc_ids") or [])]
            hits = []
            for did in ids:
                got = one(dataset, did)
                hits.append({"doc_id": did, "ok": bool(got.get("ok")),
                             "value": got.get("value"),
                             "source": (got["cells"][0].get("table_id")
                                        if got.get("ok") else None)})
            item.update({"dataset": dataset, "operands": hits})
            good = [h for h in hits if h["ok"]]
            if len(good) >= 2:
                a, b = Decimal(str(good[0]["value"])), Decimal(str(good[1]["value"]))
                diff = a - b
                item.update({
                    "ok": True, "value": float(diff),
                    "highest": good[0]["doc_id"] if a >= b else good[1]["doc_id"],
                    "lowest": good[1]["doc_id"] if a >= b else good[0]["doc_id"],
                    "expression": f"{metric}({tracker}, {dataset}) across docs: "
                                  f"{good[0]['value']} - {good[1]['value']} = {diff}",
                    "sql": "table_value() × 每篇（document_id 参数过滤，只读）"})
            elif len(good) == 1:
                item["partial"] = good[0]
                item["error"] = "only one document has this cell"
            else:
                item["error"] = "no document has this cell"
            out.append(item)
            continue

        item["error"] = f"unknown tool: {tool}"
        out.append(item)
    return out


def calculations_text(results: list[dict]) -> str:
    if not results:
        return "(no calculations requested)"
    lines = []
    for r in results:
        if r.get("ok"):
            lines.append(f"[{r['id']}] {r.get('expression')} | tool={r['tool']} "
                         f"| source={json.dumps(r.get('source') or r.get('operands'), ensure_ascii=False)}")
        else:
            lines.append(f"[{r['id']}] FAILED: {r.get('error')} | request="
                         f"{json.dumps(r.get('request'), ensure_ascii=False)}")
    return "\n".join(lines)


def pick_documents(cfg, question: str, catalog: str) -> dict:
    """启发式无法唯一确定文档时，交给主模型按标题/方法/任务选文档。"""
    prompt = DOC_PICK_PROMPT.format(question=question, catalog=catalog)
    try:
        detail = llm.chat_detail(cfg, [{"role": "user", "content": prompt}],
                                 max_tokens=500)
        parsed = llm._json(detail["content"])
        return {"ok": bool(parsed), "prompt": prompt, "raw": detail["content"],
                "parsed": parsed, "usage": detail["usage"],
                "model": detail["model"], "ms": detail["ms"]}
    except Exception as exc:
        return {"ok": False, "prompt": prompt, "raw": "",
                "parsed": {}, "error": f"{type(exc).__name__}: {exc}",
                "usage": {}, "ms": 0}


def reading_plan(cfg, question: str, toc: str) -> dict:
    """主模型只看章节目录，先决定每篇文档读 full 还是 candidates。"""
    prompt = ROUTE_PROMPT.format(question=question, toc=toc)
    try:
        detail = llm.chat_detail(cfg, [{"role": "user", "content": prompt}],
                                 max_tokens=700)
        parsed = llm._json(detail["content"])
        return {"ok": bool(parsed), "prompt": prompt, "raw": detail["content"],
                "parsed": parsed, "usage": detail["usage"],
                "model": detail["model"], "ms": detail["ms"]}
    except Exception as exc:
        return {"ok": False, "prompt": prompt, "raw": "",
                "parsed": {}, "error": f"{type(exc).__name__}: {exc}",
                "usage": {}, "ms": 0}


def plan(cfg, question: str, documents: str, evidence: str,
         catalog: str) -> dict:
    prompt = PLAN_PROMPT.format(question=question, documents=documents,
                                evidence=evidence, catalog=catalog)
    try:
        detail = llm.chat_detail(cfg, [{"role": "user", "content": prompt}],
                                 max_tokens=700)
        parsed = llm._json(detail["content"])
        return {"ok": bool(parsed), "prompt": prompt, "raw": detail["content"],
                "parsed": parsed, "usage": detail["usage"],
                "model": detail["model"], "ms": detail["ms"]}
    except Exception as exc:
        return {"ok": False, "prompt": prompt, "raw": "",
                "parsed": {}, "error": f"{type(exc).__name__}: {exc}",
                "usage": {}, "ms": 0}


def _language_rule(question: str) -> str:
    if re.search(r"[一-鿿]", question or ""):
        return ("用户用中文提问：答案正文必须全部用中文；论文标题、方法名、数据集名、"
                "原文引用可保留英文，但不得整段英文作答。")
    return ("The user asked in English: answer in English only, even though this "
            "instruction and the evidence may be in Chinese.")


def answer(cfg, question: str, documents: str, evidence: str,
           calculations: str, conversation: str = "") -> dict:
    prompt = ANSWER_PROMPT.format(question=question, documents=documents,
                                  evidence=evidence, calculations=calculations,
                                  conversation=conversation.strip() or "（无，首轮）",
                                  language_rule=_language_rule(question))
    try:
        detail = llm.chat_detail(cfg, [{"role": "user", "content": prompt}],
                                 max_tokens=2400)
        parsed = llm._json(detail["content"])
        return {"ok": bool(parsed), "prompt": prompt, "raw": detail["content"],
                "parsed": parsed, "usage": detail["usage"],
                "model": detail["model"], "ms": detail["ms"]}
    except Exception as exc:
        return {"ok": False, "prompt": prompt, "raw": "",
                "parsed": {}, "error": f"{type(exc).__name__}: {exc}",
                "usage": {}, "ms": 0}


def citation_check(text: str, parsed: dict, tag_to_eid: dict[str, str],
                   calc_ids: set[str]) -> dict:
    used_e: set[str] = set()
    used_c: set[str] = set()
    for group in re.findall(r"\[([^\]]+)\]", text or ""):
        for tag in re.findall(r"\b([EC]\d+)\b", group):
            (used_e if tag.startswith("E") else used_c).add(tag)
    used_e, used_c = sorted(used_e), sorted(used_c)
    declared_e = [str(x) for x in (parsed.get("citations") or [])]
    declared_c = [str(x) for x in (parsed.get("calculations_used") or [])]
    bad_e = sorted(set(used_e + declared_e) - set(tag_to_eid))
    bad_c = sorted(set(used_c + declared_c) - calc_ids)
    # 答案正文没写引用但声明了引用，也算不完整，交给调用方决定是否降级。
    missing_in_text = sorted(set(declared_e) - set(used_e) - set(bad_e))
    return {"ok": not bad_e and not bad_c and bool((text or "").strip()),
            "used_in_text": used_e, "declared": declared_e,
            "calculations_in_text": used_c,
            "calculations_declared": declared_c,
            "unknown_evidence": bad_e, "unknown_calculations": bad_c,
            "declared_but_not_in_text": missing_in_text,
            "evidence_tags": len(tag_to_eid), "calculation_tags": len(calc_ids)}