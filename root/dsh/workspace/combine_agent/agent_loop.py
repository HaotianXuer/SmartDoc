"""Agent 循环：模型自己决定下一步调用哪个工具，而不是固定管道。

DSH 那套 agent 循环在这里落成一个 6 步 ReAct：

  模型 -> {"action":"tool","args":{...}} -> 后端执行 -> 观察回灌 -> 模型
  模型 -> {"action":"finish","answer":"..."} -> 收束

工具就是“我们的工具”：块检索、读块、读章节、结构清单（公式/表/图）、
表格精确取值、联网（Exa，只在用户开启时）。模型看到材料不够时可以自己
继续找（换关键词、读整节、查表、联网），最后用 [E##] 引用来源。

输出与 pipeline.ask 的结果契约一致（answer / llm.evidence_tag_meta /
llm.citation_check / trace / agent），docui-v2 不需要另写渲染。
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from . import llm
from .compaction import Message

MAX_STEPS = 6
OBS_LIMIT = 520  # 每条观察截断；证据文本够用即可，省 token

SYSTEM_PROMPT = """你是文档问答 agent，可以调用工具查找材料。规则：
- 用专家口吻直接回答用户问题；不要向用户描述检索过程。
- 材料不够就自己继续找：换关键词再次 search_docs、read_block 看上下文、
  read_section 读整节、inventory 看公式/表格清单、table_lookup 查精确数值；
  用户开启了联网时可以用 web_search 补充文档之外的信息。
- 不要以“片段不足/未提供”作为答案。只有所有工具都试过后仍缺，才在最后
  用一句话说明缺什么。
- 问“哪些/列出/分别”时逐条列出具体条目（公式写 LaTeX、表格写表题或指标），
  不要只给数量。同一个工具同样的参数不要重复调用。
- 问题涉及文档之外的事实（发布时间、版本、新闻、产品参数）时，若联网开启必须
  先用 web_search 核实，不得凭记忆作答；没有联网就明确说明文档未涉及。
- 最终答案必须给事实；文档事实用 [E3] 这样的来源编号引用工具观察里的条目
  （单层方括号，不要写 [[E3]]），联网结果不要编号，直接写明来源名或 URL。
- 只输出一个 JSON，不要 markdown 代码围栏：
  工具调用：{"thought":"一句话理由","action":"工具名","args":{...}}
  收尾：    {"thought":"一句话理由","action":"finish","answer":"最终答案"}

可用工具（args 字段）：
  search_docs   {"query": "...", "k": 6}                    块级检索，返回带 E 编号片段
                                                           （问图用 "Figure 3" 或 "图3"）
  read_block    {"block_id": "..."}                        读一个块的完整文本（图片块给图注）
  read_section  {"doc_id": "...", "section_id": "..."}     读一节全文
  inventory     {"doc_id": "..."}                          公式/表格/图计数与清单
  table_lookup  {"doc_id":"...","metric":"...","tracker":"...","dataset":"..."}
  web_search    {"query": "..."}                            Exa 公开搜索（联网时可用）
"""


def _terms(query: str) -> list[str]:
    q = (query or "").lower()
    latin = [t for t in re.findall(r"[a-z0-9][a-z0-9\-_.]{1,}", q) if len(t) > 1]
    cjk = re.findall(r"[一-鿿]", q)
    bigrams = ["".join(cjk[i:i + 2]) for i in range(len(cjk) - 1)]
    seen = set()
    out = []
    for t in latin + bigrams + cjk:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _clip(text: str, n: int = OBS_LIMIT) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[: n - 1] + "…"


CAP_RE = re.compile(r"^\s*(?:Figure|Fig\.?)\s*([A-Z]?[.\-]?\d+(?:\.\d+)?)\s*[.:：]", re.I)
FIG_Q = re.compile(r"图\s*[A-Za-z]?[.\-]?\d+(?:\.\d+)?|figure\s*[A-Za-z]?[.\-]?\d+(?:\.\d+)?|fig\.?\s*[A-Za-z]?[.\-]?\d+(?:\.\d+)?|"
                   r"架构图|示意图|流程图|插图|图片|diagram|illustration|architecture", re.I)


def _norm_num(num) -> str:
    return str(num or "").upper().replace(".", "").strip()


def _num_key(num):
    m = re.match(r"^([A-Z]?)(\d+(?:\.\d+)?)$", str(num or ""))
    if not m:
        return ("", 1e9)
    return (m.group(1), float(m.group(2)))


def _fig_number(text: str) -> str | None:
    m = re.search(r"(?:图|figure|fig\.?)\s*([A-Za-z]?[.\-]?\d+(?:\.\d+)?)", text or "", re.I)
    return _norm_num(m.group(1)) if m else None


def _fig_expand(query: str) -> str:
    """中文问图时补英文同义词（语料是英文论文）。"""
    q = query or ""
    extra = []
    if re.search(r"架构|框架", q):
        extra += ["architecture", "framework", "overview"]
    if re.search(r"流程", q):
        extra += ["pipeline", "workflow"]
    if re.search(r"示意图|插图|图片|图", q):
        extra += ["figure", "diagram", "illustration"]
    return q + (" " + " ".join(extra) if extra else "")


def _figure_records(doc):
    """图块与图注配对：同页、bbox 纵向最近，全局贪心（避免小徽标抢走真图注）。"""
    caps, seen = [], set()
    for b in doc.blocks:
        if b.type == "text" and (b.text or "").strip():
            m = CAP_RE.match(b.text.strip())
            if m:
                key = _norm_num(m.group(1))
                if key in seen:  # 同一图号重复出现（交叉引用句）只留第一条
                    continue
                seen.add(key)
                caps.append((m.group(1), b))
    imgs = [b for b in doc.blocks if b.type in ("image", "chart")]
    pairs = []
    for ix, img in enumerate(imgs):
        iy = ((img.bbox[1] + img.bbox[3]) / 2
              if img.bbox and len(img.bbox) >= 4 else None)
        for i, b in caps:
            if b.page_index != img.page_index:
                continue
            if iy is None or not (b.bbox and len(b.bbox) >= 4):
                dist = 1e6
            else:
                dist = abs((b.bbox[1] + b.bbox[3]) / 2 - iy)
            pairs.append((dist, ix, i, b))
    pairs.sort(key=lambda p: p[0])
    cap_of, used = {}, set()
    for _d, ix, i, b in pairs:
        if ix in cap_of or id(b) in used:
            continue
        cap_of[ix] = (i, b)
        used.add(id(b))
    recs = []
    for ix, img in enumerate(imgs):
        got = cap_of.get(ix)
        recs.append({"img": img, "cap": got[1] if got else None,
                     "num": got[0] if got else None})
    for i, b in caps:
        if id(b) not in used:
            recs.append({"img": None, "cap": b, "num": i})
    recs.sort(key=lambda r: ((r["cap"] or r["img"]).page_index or 0,
                             _num_key(r["num"]), _norm_num(r["num"])))
    return recs


def _fig_candidates(docs, query: str, k: int = 6):
    num = _fig_number(query)
    out = []
    for d in docs:
        for rec in _figure_records(d):
            cap = rec["cap"]
            if not cap:
                continue
            if num is not None and _norm_num(rec["num"]) != num:
                continue
            out.append((100.0, d, cap))
    return out[:max(k, 1)]


def _search(docs, query: str, k: int = 6) -> list[tuple[float, object, object]]:
    terms = _terms(query)
    scored = []
    for d in docs:
        for b in d.blocks:
            if not b.text or not b.text.strip() or b.type in ("image", "chart"):
                continue
            low = b.text.lower()
            score = 0.0
            for t in terms:
                c = low.count(t)
                if c:
                    score += c * (2.0 if len(t) > 3 else 1.0)
            if score > 0:
                scored.append((score / (1.0 + len(low) / 1200.0), d, b))
    scored.sort(key=lambda x: -x[0])
    return scored[:k]


@dataclass
class AgentState:
    docs: list
    sources: list[dict] = field(default_factory=list)   # tag -> meta
    steps: list[dict] = field(default_factory=list)
    tag_n: int = 0
    web_used: bool = False
    web_text: str = ""

    def add_source(self, doc, block, kind: str, quote: str) -> str:
        self.tag_n += 1
        tag = f"E{self.tag_n}"
        self.sources.append({
            "tag": tag, "evidence_id": f"agent:{block.block_id}:{self.tag_n}",
            "doc_id": doc.document_id, "doc_title": doc.title,
            "block_id": block.block_id, "section_id": block.section_id,
            "page": block.page_index, "verification": "structural" if kind == "listing" else "verified",
            "claim": f"{kind}: {_clip(quote, 90)}", "quote": _clip(quote, 420),
            "context": _clip(quote, OBS_LIMIT),
        })
        return tag


def _find_doc(docs, doc_id: str):
    for d in docs:
        if d.document_id == doc_id or d.title == doc_id:
            return d
    return None


def _run_tool(state: AgentState, tables, name: str, args: dict, net: bool) -> str:
    docs = state.docs
    try:
        if name == "search_docs":
            query = str(args.get("query") or "")
            k = int(args.get("k") or 6)
            hits = _search(docs, _fig_expand(query), max(1, min(k, 10)))
            if FIG_Q.search(query):
                extra = _fig_candidates(docs, query, k)
                if _fig_number(query) is not None:
                    # 明确图号：图注命中排最前（图块没有文字，普通检索命中不到）
                    seen, merged = set(), []
                    for s, d, b in extra + hits:
                        if b.block_id in seen:
                            continue
                        seen.add(b.block_id)
                        merged.append((s, d, b))
                    hits = merged[:max(k, len(extra))]
                elif len(hits) < 3:
                    # “有哪些图/架构图”之类：检索不足时把图注清单作为兜底
                    seen = {b.block_id for _s, _d, b in hits}
                    for s, d, b in extra:
                        if b.block_id not in seen:
                            seen.add(b.block_id)
                            hits.append((s, d, b))
                    hits = hits[:k]
            if not hits:
                return "（没有命中；换关键词再试，或直接读章节/查清单。问图请用 inventory 看图清单）"
            lines = []
            for score, d, b in hits:
                tag = state.add_source(d, b, "search", b.text or "")
                lines.append(f"[{tag}] doc={d.document_id} | {d.title} | "
                             f"p{(b.page_index or 0) + 1} | block_id={b.block_id} | "
                             f"section={b.section_id}\n"
                             f"quote: {_clip(b.text)}")
            return "\n\n".join(lines)

        if name == "read_block":
            bid = str(args.get("block_id") or "")
            for d in docs:
                if bid in d._by_id:
                    b = d.block(bid)
                    if b.type in ("image", "chart"):
                        rec = next((r for r in _figure_records(d)
                                    if r["img"] is not None
                                    and r["img"].block_id == bid), None)
                        cap = rec["cap"] if rec else None
                        page = (b.page_index or 0) + 1
                        if cap:
                            tag = state.add_source(d, cap, "figure", cap.text or "")
                            return f"[{tag}] doc={d.document_id} | figure {rec['num']} | p{page}\n" \
                                   f"quote: {_clip(cap.text or '', 1400)}"
                        tag = state.add_source(d, b, "figure",
                                               "（该图块没有文字图注，只能定位到页面）")
                        return f"[{tag}] doc={d.document_id} | p{page}\n" \
                               f"quote: （该图块没有文字图注，只能定位到页面）"
                    tag = state.add_source(d, b, "block", b.text or "")
                    return f"[{tag}] doc={d.document_id} | p{(b.page_index or 0) + 1}\n" \
                           f"quote: {_clip(b.text or '', 1400)}"
            return "（没有这个 block_id）"

        if name == "read_section":
            did, sid = str(args.get("doc_id") or ""), str(args.get("section_id") or "")
            d = _find_doc(docs, did)
            if not d:
                return "（没有这篇文档；doc_id 见观察里的 doc=）"
            try:
                sec = d.section(sid)
            except KeyError:
                return "（没有这一节；section_id 见观察里的 section=）"
            parts, first = [], None
            for bid in sec.block_ids:
                b = d._by_id.get(bid)
                if not b or not b.text:
                    continue
                if first is None:
                    first = b
                parts.append(b.text)
            if not parts:
                return "（这一节没有正文）"
            tag = state.add_source(d, first, "section", "\n".join(parts))
            return f"[{tag}] doc={d.document_id} | {sec.title} | p{(sec.page_start or 0) + 1}\n" \
                   f"quote: {_clip(chr(10).join(parts), 2400)}"

        if name == "inventory":
            did = str(args.get("doc_id") or "")
            d = _find_doc(docs, did)
            if not d:
                return "（没有这篇文档；doc_id 见观察里的 doc=）"
            eqs = [b for b in d.blocks if b.type == "equation" and (b.text or "").strip()]
            tabs = [b for b in d.blocks if b.type == "table" and (b.text or "").strip()]
            imgs = [b for b in d.blocks if b.type in ("image", "chart")]
            recs = _figure_records(d)
            cap_recs = [r for r in recs if r["cap"]]
            lines = [f"doc={d.document_id} | {d.title} | equations={len(eqs)} "
                     f"tables={len(tabs)} figures={len(cap_recs)} "
                     f"image_blocks={len(imgs)}"]
            for b in eqs[:8]:
                tag = state.add_source(d, b, "listing", b.text or "")
                lines.append(f"[{tag}] equation p{(b.page_index or 0) + 1} "
                             f"block_id={b.block_id}: {_clip(b.text or '', 220)}")
            for b in tabs[:8]:
                tag = state.add_source(d, b, "listing", b.text or "")
                rows = (b.text or "").count("<tr")
                lines.append(f"[{tag}] table p{(b.page_index or 0) + 1} rows={rows} "
                             f"block_id={b.block_id}: "
                             f"{_clip(re.sub(r'<[^>]+>', ' ', b.text or ''), 220)}")
            for rec in cap_recs[:12]:
                cap = rec["cap"]
                page = (cap.page_index or 0) + 1
                tag = state.add_source(d, cap, "figure", cap.text or "")
                lines.append(f"[{tag}] figure {rec['num']} p{page} "
                             f"block_id={cap.block_id}: {_clip(cap.text or '', 240)}")
            if len(eqs) > 8 or len(tabs) > 8 or len(cap_recs) > 12:
                lines.append("（更多条目未展开）")
            rest = len(imgs) - len(cap_recs)
            if rest > 0:
                lines.append(f"（另有 {rest} 个未带图注的图块，只能定位到页面；"
                             f"图片块没有文字，别用 read_block 读 S 编号）")
            return "\n".join(lines)

        if name == "table_lookup":
            did = str(args.get("doc_id") or "")
            d = _find_doc(docs, did)
            if not d:
                return "（没有这篇文档）"
            got = tables.table_value(str(args.get("metric") or ""),
                                     str(args.get("tracker") or ""),
                                     str(args.get("dataset") or ""), [d.document_id])
            if not got.get("ok"):
                return f"（表格里查不到：{got.get('reason') or 'no matching cell'}）"
            cell = got["cells"][0]
            fake = type("B", (), {"block_id": cell.get("block_id") or "",
                                  "section_id": "", "page_index": cell.get("page") or 0})()
            tag = state.add_source(d, fake, "table",
                                   f"{cell.get('caption')} | {cell.get('row_label')} | "
                                   f"{cell.get('header')} = {cell.get('value')}")
            return f"[{tag}] {cell.get('caption')} | {cell.get('row_label')} | " \
                   f"{cell.get('header')} = {cell.get('value')}"

        if name == "web_search":
            if not net:
                return "（用户没有开启联网；先用本地工具，仍缺就 finish 并在末尾说明）"
            from .websearch import search as web_search
            out = web_search(str(args.get("query") or "")[:300], 3)
            if not out:
                return "（没有取得外部结果）"
            state.web_used = True
            state.web_text = out[:4000]
            state.steps[-1]["external"] = True
            return _clip(out, 2600)

        return f"（未知工具 {name}；只能使用清单里的工具）"
    except Exception as exc:  # 工具错误回灌给模型，不打断循环
        return f"（工具出错 {type(exc).__name__}: {exc}）"


def run(pipe, cfg, question: str, doc_ids: list[str] | None,
        history: list[Message] | None = None, net: bool = False,
        max_steps: int = MAX_STEPS) -> dict:
    t_all = time.perf_counter()
    docs = pipe.select_documents(question, None, doc_ids, None)
    conv = pipe.conversation_text(history)
    state = AgentState(docs=docs)
    tables = pipe.tables()

    title_list = "\n".join(f"- doc_id={d.document_id} | {d.title} | "
                           f"{len(d.blocks)} blocks | {len(d.sections)} sections"
                           for d in docs)
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    first = [f"用户问题：{question}", f"可选文档：\n{title_list}",
             ("联网状态：已开启（需要文档之外的事实时调用 web_search）" if net
              else "联网状态：未开启（web_search 不可用）")]
    if conv:
        first.append(f"此前对话（只用于理解指代，不是事实来源）：\n{conv}")
    messages.append({"role": "user", "content": "\n\n".join(first)})
    seed = _search(docs, question, 4)
    if seed:
        lines = ["初始检索（针对原问题）"]
        for score, d, b in seed:
            tag = state.add_source(d, b, "search", b.text or "")
            lines.append(f"[{tag}] doc={d.document_id} | {d.title} | "
                         f"p{(b.page_index or 0) + 1} | section={b.section_id}\n"
                         f"quote: {_clip(b.text)}")
        messages.append({"role": "user", "content": "\n\n".join(lines)})

    answer, answer_source, degraded = "", "extractive", None
    raw_last = ""
    for step in range(1, max_steps + 1):
        t0 = time.perf_counter()
        try:
            detail = llm.chat_detail(cfg, messages, max_tokens=1200)
        except Exception as exc:
            degraded = f"llm_error:{type(exc).__name__}: {exc}"
            state.steps.append({"step": step, "action": "error", "error": degraded,
                                "ms": int((time.perf_counter() - t0) * 1000)})
            break
        raw = detail.get("content") or ""
        raw_last = raw
        parsed = llm._json(raw)
        action = str((parsed or {}).get("action") or "").lower()
        if not action:
            # 模型直接输出自然语言答案：按 finish 处理，保住可用输出
            answer, answer_source = raw.strip(), "llm"
            state.steps.append({"step": step, "action": "prose_finish",
                                "ms": int((time.perf_counter() - t0) * 1000)})
            break
        if action in ("finish", "answer"):
            answer = str((parsed or {}).get("answer") or "").strip()
            answer_source = "llm" if answer else "extractive"
            state.steps.append({"step": step, "action": "finish",
                                "ms": int((time.perf_counter() - t0) * 1000),
                                "thought": str((parsed or {}).get("thought") or "")})
            break

        args = (parsed or {}).get("args") or {}
        if not isinstance(args, dict):
            args = {}
        sig = f"{action}:{json.dumps(args, ensure_ascii=False, sort_keys=True)}"
        if any(s.get("sig") == sig for s in state.steps):
            messages.append({"role": "assistant", "content": raw})
            messages.append({"role": "user", "content":
                             "OBSERVATION\n（这一步与之前的调用完全相同，已跳过；"
                             "换关键词、换工具，或直接 finish。）"})
            state.steps.append({"step": step, "action": action, "args": args,
                                "sig": sig, "repeat": True,
                                "ms": int((time.perf_counter() - t0) * 1000)})
            continue
        state.steps.append({"step": step, "action": action, "args": args, "sig": sig,
                            "thought": str((parsed or {}).get("thought") or ""),
                            "ms": int((time.perf_counter() - t0) * 1000), "external": False})
        obs = _run_tool(state, tables, action, args, net)
        state.steps[-1]["obs_chars"] = len(obs)
        messages.append({"role": "assistant", "content": raw})
        messages.append({"role": "user", "content": "OBSERVATION\n" + obs})
        if step == max_steps:
            messages.append({"role": "user", "content":
                             "已是最后一步：只能输出 {\"action\":\"finish\",\"answer\":\"...\"}。"})

    if not answer:
        # 步数耗尽或模型未收尾：给一次强制收尾
        try:
            messages.append({"role": "user", "content":
                             "现在必须收尾：只输出 {\"action\":\"finish\",\"answer\":\"...\"}，"
                             "按已收集的材料直接回答，缺什么在末尾一句话说明。"})
            detail = llm.chat_detail(cfg, messages, max_tokens=1400)
            parsed = llm._json(detail.get("content") or "") or {}
            answer = str(parsed.get("answer") or "").strip()
            answer_source = "llm" if answer else "extractive"
            if not answer:
                answer = (detail.get("content") or "").strip()
        except Exception as exc:
            degraded = f"llm_error:{type(exc).__name__}: {exc}"

    tag_to_eid = {s["tag"]: s["evidence_id"] for s in state.sources}
    tag_meta = {s["tag"]: {k: s[k] for k in ("evidence_id", "doc_id", "doc_title",
                                             "block_id", "section_id", "page",
                                             "verification", "claim", "quote", "context")}
                for s in state.sources}
    cite = {"ok": bool(answer), "used_in_text": sorted(set(re.findall(r"\[(E\d+)\]", answer))),
            "declared": [], "calculations_in_text": [], "calculations_declared": [],
            "unknown_evidence": sorted(set(re.findall(r"\[(E\d+)\]", answer)) - set(tag_to_eid)),
            "unknown_calculations": [], "declared_but_not_in_text": [],
            "evidence_tags": len(tag_to_eid), "calculation_tags": 0}
    valid_tags = bool(cite["used_in_text"]) and not cite["unknown_evidence"]
    cited = bool(answer.strip()) and (valid_tags or bool(state.sources) or state.web_used)
    status = "succeeded" if cited else "partial"

    tools_used = [s for s in state.steps
                  if s.get("action") not in ("finish", "prose_finish", "error")
                  and not s.get("repeat")]
    trace = []
    for s in tools_used:
        name = s.get("action")
        detail = ", ".join(f"{k}={str(v)[:60]}" for k, v in (s.get("args") or {}).items())
        trace.append(["tool", f"步骤 {s['step']} · {name}",
                      f"{detail} · 观察 {s.get('obs_chars') or 0} 字", s.get("ms") or 0,
                      bool(s.get("external"))])
    trace.append(["note", "Qwen3.5-35B",
                  f"agent 收束（{len(tools_used)} 次工具调用，{len(state.sources)} 条来源）",
                  (state.steps[-1].get("ms") if state.steps else 0) or 0, False])

    per = []
    for d in docs:
        n = sum(1 for s in state.sources if s["doc_id"] == d.document_id)
        per.append({"doc_id": d.document_id, "title": d.title,
                    "blocks": len(d.blocks), "sections": len(d.sections),
                    "tokens": d.tokens, "evidence_count": n,
                    "coverage": {"ok": n > 0}, "numeric": {},
                    "statements": [], "status": "succeeded" if n else "partial"})

    result = {
        "status": status,
        "answer": answer,
        "answer_source": answer_source,
        "degraded_reason": degraded,
        "question": question,
        "doc_id": docs[0].document_id if len(docs) == 1 else None,
        "doc_ids": [d.document_id for d in docs],
        "documents": [{"doc_id": d.document_id, "title": d.title,
                       "blocks": len(d.blocks), "sections": len(d.sections),
                       "tokens": d.tokens} for d in docs],
        "multi_doc": len(docs) > 1,
        "llm": {"evidence_tag_meta": tag_meta, "citation_check": cite,
                "raw_last": _clip(raw_last, 400)},
        "calculations": [],
        "per_document": per,
        "verdicts": [],
        "coverage": {"ok": status == "succeeded", "policy": "agent",
                     "read_tokens": sum(len(s["quote"]) for s in state.sources),
                     "document_tokens": sum(d.tokens for d in docs)},
        "prefilter": {},
        "agent": {"steps": state.steps, "sources": len(state.sources),
                  "net": net},
        "trace": trace,
        "elapsed_ms": round((time.perf_counter() - t_all) * 1000, 1),
    }
    if state.web_used:
        result["web_search"] = {"ok": True, "chars": len(state.web_text),
                                "text": state.web_text, "ms": 0}
    return result