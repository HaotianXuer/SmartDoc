"""docui MCP server：把我们的文档工具暴露给 DSH（stdio，JSON-RPC 逐行）。

工具：search_docs / read_block / read_section / inventory / table_lookup /
web_search / list_documents / finalize。

一次问答 = 一个 run 目录（DOCUI_RUN_ROOT/<run_id>）：
  meta.json    问题、doc_ids、net（docui 写入）
  steps.jsonl  每次工具调用（本服务写，docui 读来做 trace）
  final.json   finalize 的答案与来源（本服务写）

服务是 DSH 每次提问 spawn 的子进程；语料按需加载。
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import sys
import time
import traceback
from functools import lru_cache
from pathlib import Path

ROOT = Path(os.environ.get("DOCUI_RUN_ROOT", "/root/dsh/docui-runs"))
CORPUS = Path(os.environ.get("DOCUI_CORPUS") or os.environ.get("COMBINE_CORPUS", "/root/dsh/combine-corpus"))
WORKSPACE = os.environ.get("COMBINE_SRC", "/root/dsh/workspace")

_TABLES = None
_SOURCES: dict[str, dict] = {}
_STEP = 0
_WEB_TEXT = ""
_META: dict = {}
VISUAL_TYPES = {"figure", "image", "chart"}


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def current_run() -> dict:
    run_id = os.environ.get("DOCUI_RUN_ID", "")
    if not re.fullmatch(r"cb-[0-9a-f]{12}(?:-d\d+)?", run_id):
        raise ValueError("DOCUI_RUN_ID is missing or invalid")
    meta = json.loads((ROOT / run_id / "meta.json").read_text())
    if meta.get("run_id") != run_id or not meta.get("doc_ids"):
        raise ValueError("run scope is missing")
    return meta


def run_dir(meta: dict) -> Path:
    d = ROOT / str(meta.get("run_id") or "default")
    d.mkdir(parents=True, exist_ok=True)
    return d


def record(meta: dict, name: str, args: dict, obs: str, ms: int,
           external: bool = False, ok: bool = True) -> None:
    global _STEP
    _STEP += 1
    row = {"step": _STEP, "tool": name, "args": args, "ms": ms,
           "obs_chars": len(obs or ""), "external": external, "ok": ok}
    try:
        with (run_dir(meta) / "steps.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        log("record failed: " + traceback.format_exc(limit=1))


@lru_cache(maxsize=16)
def scoped_document(version: str, doc_id: str):
    if WORKSPACE not in sys.path:
        sys.path.insert(0, WORKSPACE)
    from combine_agent.corpus import load_document

    document = load_document(version_root(version, doc_id))
    if document.document_id != doc_id:
        raise ValueError("parsed document does not match run scope")
    return document


def tables(meta):
    global _TABLES
    if _TABLES is None:
        documents = docs_for(meta)
        from combine_agent.corpus import Corpus
        from combine_agent.duckdb_tool import load_tables

        _TABLES = load_tables(Corpus(CORPUS, documents))
    return _TABLES


def docs_for(meta: dict):
    return [scoped_document(meta["versions"][doc_id], doc_id) for doc_id in meta["doc_ids"]]


def clip(text: str, n: int = 520) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def terms(query: str) -> list[str]:
    q = (query or "").lower()
    latin = [t for t in re.findall(r"[a-z0-9][a-z0-9\-_.]{1,}", q) if len(t) > 1]
    cjk = re.findall(r"[一-鿿]", q)
    bigrams = ["".join(cjk[i:i + 2]) for i in range(len(cjk) - 1)]
    out, seen = [], set()
    for t in latin + bigrams + cjk:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


CAP_RE = re.compile(r"^\s*(?:Figure|Fig\.?)\s*([A-Z]?[.\-]?\d+(?:\.\d+)?)\s*[.:：]", re.I)
PANEL_CAP_RE = re.compile(r"^\s*(?:\([a-z]\)\s+[^\n]{1,180}?\s+){2,}"
                          r"((?:Figure|Fig\.?)\s*[A-Z]?[.\-]?\d+(?:\.\d+)?\s*[.:：])", re.I)


def figure_caption(text: str):
    text = text.strip()
    panel = PANEL_CAP_RE.match(text)
    if panel:
        text = text[panel.start(1):]
    return CAP_RE.match(text), text


TABLE_CAP_RE = re.compile(
    r"^\s*(?:Table\s+|表\s*)([A-Z]?[.\-]?\d+(?:[.\-]\d+)*|[IVXLCDM]+|[一二三四五六七八九十]+)"
    r"(?:\s*[.:：]\s*|\s*\n\s*|\s*$)",
    re.I,
)


def table_records(doc):
    """Return one entry per numbered table, with the original caption block."""
    records = {}
    for block in doc.blocks:
        if block.type != "text" or not block.text:
            continue
        text = block.text.strip()
        match = TABLE_CAP_RE.match(text)
        if not match:
            continue
        number = match[1].upper()
        key = re.sub(r"[.\-]", "", number)
        records.setdefault(key, (number, block, text, match.end()))
    return list(records.values())
FIG_Q = re.compile(r"图\s*[A-Za-z]?[.\-]?\d+(?:\.\d+)?|figure\s*[A-Za-z]?[.\-]?\d+(?:\.\d+)?|fig\.?\s*[A-Za-z]?[.\-]?\d+(?:\.\d+)?|"
                   r"架构图|示意图|流程图|插图|图片|diagram|illustration|architecture", re.I)


def norm_num(num) -> str:
    """图号归一：'A.1' / 'a.1' / 'A1' → 'A1'；数字原样。"""
    return str(num or "").upper().replace(".", "").replace("-", "").strip()


def num_key(num):
    m = re.match(r"^([A-Z]?)(\d+(?:\.\d+)?)$", str(num or ""))
    if not m:
        return ("", 1e9)
    return (m.group(1), float(m.group(2)))


def fig_number(query: str) -> str | None:
    m = re.search(r"(?:图|figure|fig\.?)\s*([A-Za-z]?[.\-]?\d+(?:\.\d+)?)", query or "", re.I)
    return norm_num(m.group(1)) if m else None


def is_fig_query(query: str) -> bool:
    return bool(FIG_Q.search(query or ""))


def fig_expand(query: str) -> str:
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


def figure_records(doc):
    """图块与图注配对：同页、bbox 纵向最近，全局贪心（避免小徽标抢走真图注）。"""
    caps, seen = [], set()
    for b in doc.blocks:
        if b.type == "text" and (b.text or "").strip():
            m, _ = figure_caption(b.text)
            if m:
                key = norm_num(m.group(1))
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
                             num_key(r["num"]), norm_num(r["num"])))
    return recs


def figure_candidates(docs, query: str, k: int = 6):
    """问图时的候选：指定图号优先；没写图号就把图注都列出来。"""
    num = fig_number(query)
    out = []
    for d in docs:
        for rec in figure_records(d):
            cap = rec["cap"]
            if not cap:
                continue
            if num is not None and norm_num(rec["num"]) != num:
                continue
            out.append((100.0, d, cap))
    return out[:max(k, 1)]


def search(docs, query: str, k: int = 6):
    ts = terms(query)
    scored = []
    for d in docs:
        for b in d.blocks:
            if not b.text or not b.text.strip() or b.type in ("image", "chart"):
                continue
            low = b.text.lower()
            score = 0.0
            for t in ts:
                c = low.count(t)
                if c:
                    score += c * (2.0 if len(t) > 3 else 1.0)
            if score > 0:
                scored.append((score / (1.0 + len(low) / 1200.0), d, b))
    scored.sort(key=lambda x: -x[0])
    return scored[:k]


def remember_source(meta: dict, source: dict) -> str:
    tag = source["tag"]
    if tag in _SOURCES:
        return tag
    _SOURCES[tag] = source
    with (run_dir(meta) / "sources.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(source, ensure_ascii=False) + "\n")
    scope = meta.get("evidence_scope", "")
    if re.fullmatch(r"[0-9a-f]{32}", scope):
        directory = ROOT / "conversations" / scope / "evidence"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{tag}.json").write_text(json.dumps(source, ensure_ascii=False))
    return tag


def add_source(doc, block, kind: str, quote: str, **extra) -> str:
    version = (_META.get("versions") or {}).get(doc.document_id, "")
    identity = f"{version}:{doc.document_id}:{block.block_id}:{kind}"
    if kind == "section":
        identity += f":{quote}"
    tag = "S" + str(int.from_bytes(hashlib.blake2s(identity.encode(), digest_size=5).digest(), "big"))
    meta = {
        "tag": tag, "evidence_id": identity, "kind": kind, "version_id": version,
        "doc_id": doc.document_id, "doc_title": doc.title,
        "block_id": block.block_id, "section_id": getattr(block, "section_id", ""),
        "page": getattr(block, "page_index", None),
        "verification": "structural" if kind == "listing" else "verified",
        "claim": f"{kind}: {clip(quote, 90)}", "quote": clip(quote, 420),
        "context": clip(quote, 520), **extra,
    }
    return remember_source(_META, meta)


def find_doc(docs, doc_id: str):
    for d in docs:
        if d.document_id == doc_id or d.title == doc_id:
            return d
    return None


class FakeBlock:
    def __init__(self, block_id: str, page_index, section_id: str = ""):
        self.block_id = block_id
        self.page_index = page_index
        self.section_id = section_id


OBS_LIMIT = 520


def tool_search(meta, args):
    docs = docs_for(meta)
    q = str(args.get("query") or "")
    k = max(1, min(int(args.get("k") or 6), 10))
    hits = search(docs, fig_expand(q), k)
    if is_fig_query(q):
        extra = figure_candidates(docs, q, k)
        if fig_number(q) is not None:
            # 明确图号：图注命中排最前，再补齐普通片段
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
        return ("（没有命中；换关键词，或直接用 read_section / inventory。"
                "问图请用 inventory 看 figures 清单，或搜 'Figure N'）", False)
    lines = []
    for _score, d, b in hits:
        tag = add_source(d, b, "search", b.text or "")
        lines.append(f"[{tag}] doc={d.document_id} | {d.title} | "
                     f"p{(b.page_index or 0) + 1} | block_id={b.block_id} | "
                     f"section={b.section_id}\n"
                     f"quote: {clip(b.text)}")
    return "\n\n".join(lines), False


def tool_read_block(meta, args):
    docs = docs_for(meta)
    bid = str(args.get("block_id") or "")
    for d in docs:
        if bid in d._by_id:
            b = d.block(bid)
            if b.type in ("image", "chart"):
                rec = next((r for r in figure_records(d)
                            if r["img"] is not None and r["img"].block_id == bid), None)
                cap = rec["cap"] if rec else None
                page = (b.page_index or 0) + 1
                if cap:
                    tag = add_source(d, cap, "figure", cap.text or "")
                    return (f"[{tag}] doc={d.document_id} | figure {rec['num']} | p{page}\n"
                            f"quote: {clip(cap.text or '', 1400)}\n"
                            f"图像像素请调用 read_figure，block_id={bid}"), False
                tag = add_source(d, b, "figure", "（该图块没有文字图注，只能定位到页面）")
                return (f"[{tag}] doc={d.document_id} | p{page}\n"
                        f"quote: （该图块没有文字图注，只能定位到页面）"), False
            tag = add_source(d, b, "block", b.text or "")
            return (f"[{tag}] doc={d.document_id} | p{(b.page_index or 0) + 1}\n"
                    f"quote: {clip(b.text or '', 1400)}"), False
    return "（没有这个 block_id）", False


@lru_cache(maxsize=16)
def version_root(version: str, doc_id: str):
    mapping = json.loads((CORPUS / "doc_map.json").read_text())
    entry = mapping[version]
    if entry["combine_doc_id"] != doc_id:
        raise ValueError("document version does not match")
    root = Path(entry["dir"]).resolve()
    base = Path(os.environ.get("DOCUI_DATA_DIR", "/root/dsh/document-agent-data")).resolve()
    if not root.is_relative_to(base / "versions"):
        raise ValueError("asset root is outside the document store")
    return root


@lru_cache(maxsize=16)
def asset_index(version: str, doc_id: str):
    root = version_root(version, doc_id)
    index = json.loads((root / "indexed.json").read_text())
    if index["version"]["version_id"] != version:
        raise ValueError("asset manifest version does not match")
    blocks = {}
    with (root / "indexed_blocks.jsonl").open() as fh:
        for line in fh:
            row = json.loads(line)
            if row.get("parser_block_id"):
                blocks[row["parser_block_id"]] = row
    return root, blocks, {a["asset_id"]: a for a in index.get("assets", [])}


def image_content(root, row, assets):
    from PIL import Image

    for asset_id in row.get("asset_ids") or []:
        asset = assets.get(asset_id) or {}
        if asset.get("block_id") != row["block_id"] or not asset.get("path"):
            continue
        path = (root / asset["path"]).resolve()
        if path.is_relative_to(root / "assets") and path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
            with Image.open(path) as image:
                return encode_image(image), asset_id
    return None, None


def encode_image(image):
    from PIL import Image

    image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    image.convert("RGB").save(output, format="JPEG", quality=90, optimize=True)
    return {"type": "image", "mimeType": "image/jpeg",
            "data": base64.b64encode(output.getvalue()).decode("ascii")}


def figure_panels(doc, record, records):
    image, caption = record["img"], record["cap"]
    if not (image and caption and image.bbox and caption.bbox):
        return [image]
    prefix = PANEL_CAP_RE.match((caption.text or "").strip())
    if not prefix:
        return [image]
    count = len(re.findall(r"\([a-z]\)", prefix.string[:prefix.start(1)], re.I))
    owned = {r["img"].block_id for r in records if r is not record and r["img"] and r["cap"]}
    left, _, right, _ = caption.bbox
    _, top, _, bottom = image.bbox
    candidates = [
        b for b in doc.blocks if b.type in VISUAL_TYPES and b.page_index == image.page_index
        and b.block_id not in owned and b.bbox and b.bbox[0] >= left - 30 and b.bbox[2] <= right + 30
        and min(bottom, b.bbox[3]) - max(top, b.bbox[1]) >= (bottom - top) * .6
    ]
    return sorted(candidates, key=lambda b: b.bbox[0]) if len(candidates) == count else [image]


def tool_read_figure(meta, args):
    doc = find_doc(docs_for(meta), str(args.get("doc_id") or ""))
    if not doc:
        return "（没有这篇文档）", False
    bid = str(args.get("block_id") or "")
    number = str(args.get("figure") or "").strip()
    if number:
        number = fig_number(number) or fig_number(f"Figure {number}")
    records = figure_records(doc)
    record = next((r for r in records
                   if (bid and bid in {b.block_id for b in (r["img"], r["cap"]) if b})
                   or (not bid and number and norm_num(r["num"]) == number)), None)
    block = record["img"] if record else doc._by_id.get(bid)
    if block is None or block.type not in VISUAL_TYPES:
        return "（找不到图块；可用 inventory 查询图号）", False
    version = meta["versions"][doc.document_id]
    root, blocks, assets = asset_index(version, doc.document_id)
    row = blocks.get(block.block_id)
    if not row:
        return "（图块缺少文档资产索引）", False
    panels = figure_panels(doc, record, records) if record else [block]
    images, asset_ids, boxes = [], [], []
    for panel in panels:
        panel_row = blocks.get(panel.block_id)
        if panel_row:
            image, asset_id = image_content(root, panel_row, assets)
            if image:
                images.append(image)
                asset_ids.append(asset_id)
                if panel.bbox:
                    boxes.append(panel.bbox)
    if not images:
        return "（该图的图片资产不可用；仅可引用图注与正文）", False
    caption = record["cap"].text if record and record["cap"] else ""
    label = f"Figure {record['num']}" if record and record["num"] else "Image"
    page = row.get("page") or 1
    description = f"{label}, p. {page}. {clip(figure_caption(caption)[1], 800)}"
    extra = {}
    if len(boxes) > 1:
        extra["visual_bbox"] = [min(b[0] for b in boxes), min(b[1] for b in boxes),
                                max(b[2] for b in boxes), max(b[3] for b in boxes)]
    tag = add_source(doc, block, "visual", description, asset_id=asset_ids[0], **extra)
    return [{"type": "text", "text": (f"[{tag}] doc={doc.document_id} | "
                                     f"block_id={block.block_id} | {description}")}, *images], False


def tool_list_sections(meta, args):
    doc = find_doc(docs_for(meta), str(args.get("doc_id") or ""))
    if not doc:
        return "（没有这篇文档）", False
    offset = max(0, int(args.get("offset") or 0))
    sections = doc.sections[offset:offset + 40]
    lines = [f"section_id={s.section_id} | p{(s.page_start or 0) + 1} | {s.title}" for s in sections]
    end = offset + len(sections)
    lines.append(f"{end}/{len(doc.sections)}，next_offset={end}" if end < len(doc.sections)
                 else f"已列完（共 {len(doc.sections)} 节）")
    return "\n".join(lines), False


def tool_read_section(meta, args):
    docs = docs_for(meta)
    d = find_doc(docs, str(args.get("doc_id") or ""))
    if not d:
        return "（没有这篇文档）", False
    try:
        sec = d.section(str(args.get("section_id") or ""))
    except KeyError:
        return "（没有这一节）", False
    parts, anchors, position = [], [], 0
    for bid in sec.block_ids:
        b = d._by_id.get(bid)
        if not b or not b.text:
            continue
        anchors.append((position, b))
        parts.append(b.text)
        position += len(b.text) + 1
    if not parts:
        return "（这一节没有正文）", False
    text = "\n".join(parts)
    offset = max(0, int(args.get("offset") or 0))
    if offset >= len(text):
        return "（这一节的正文已读完）", False
    end = min(len(text), offset + 4000)
    excerpt = text[offset:end]
    anchor = next(b for start, b in reversed(anchors) if start <= offset)
    tag = add_source(d, anchor, "section", excerpt, section_offset=offset, section_id=sec.section_id)
    block_lines = []
    for start, block in anchors:
        block_end = start + len(block.text)
        lo, hi = max(offset, start), min(end, block_end)
        if hi <= lo:
            continue
        block_tag = add_source(d, block, "block", block.text)
        block_lines.append(
            f"[{block_tag}] p{(block.page_index or 0) + 1} | {block.type} | block_id={block.block_id}\n"
            + text[lo:hi]
        )
    tail = f"next_offset={end}" if end < len(text) else "本节正文已读完"
    figures = [b for b in (d._by_id.get(i) for i in sec.block_ids) if b and b.type in VISUAL_TYPES]
    figure_list = "\n".join(f"p{(b.page_index or 0) + 1} block_id={b.block_id}" for b in figures)
    if figure_list and not offset:
        tail += "\n本节图资产（用 read_figure 取）：\n" + figure_list
    observation = (f"doc={d.document_id} | {sec.title} | section_checkpoint={tag}\n"
                   "引用每段对应的原文块编号，section_checkpoint 供重读区段。\n"
                   + "\n\n".join(block_lines) + f"\n{tail}")
    if not args.get("include_figures") or not figures or offset:
        return observation, False
    content = [{"type": "text", "text": observation}]
    for block in figures[:2]:
        fig, _ = tool_read_figure(meta, {"doc_id": d.document_id, "block_id": block.block_id})
        if isinstance(fig, list):
            content.extend(fig)
    return content, False


def tool_read_evidence(meta, args):
    tag = str(args.get("evidence") or "").strip("[]")
    scope = str(meta.get("evidence_scope") or "")
    if not re.fullmatch(r"S\d+", tag) or not re.fullmatch(r"[0-9a-f]{32}", scope):
        return "（无此证据编号）", False
    path = ROOT / "conversations" / scope / "evidence" / f"{tag}.json"
    if not path.is_file():
        return "（无此证据编号）", False
    source = json.loads(path.read_text())
    doc_id = source.get("doc_id")
    if not source.get("version_id") or meta["versions"].get(doc_id) != source["version_id"]:
        return "（证据不属于当前文档版本）", False
    if source.get("kind") == "visual":
        return tool_read_figure(meta, {"doc_id": doc_id, "block_id": source["block_id"]})
    if source.get("kind") == "section":
        return tool_read_section(meta, {"doc_id": doc_id, "section_id": source["section_id"],
                                        "offset": source.get("section_offset", 0)})
    remember_source(meta, source)
    doc = find_doc(docs_for(meta), doc_id)
    block = doc._by_id.get(source["block_id"]) if doc else None
    text = block.text if block and source.get("kind") in {"search", "block", "figure"} else source["quote"]
    return f"[{tag}] doc={doc_id} | block_id={source['block_id']}\n{clip(text, 1800)}", False


def tool_isolated_findings(meta, args):
    reports = meta.get("isolated_findings") or []
    lines = []
    for report in reports:
        lines.append(f"doc_id={report['doc_id']} | {report['title']} | {report['answer']}")
        for source in report["sources"]:
            tag = remember_source(meta, source)
            lines.append(f"[{tag}] doc={source['doc_id']} | block_id={source['block_id']} | {source['quote']}")
    return "\n".join(lines) or "（此题没有委派结果）", False


def tool_inventory(meta, args):
    docs = docs_for(meta)
    d = find_doc(docs, str(args.get("doc_id") or ""))
    if not d:
        return "（没有这篇文档）", False
    page = int(args.get("page") or 0)
    blocks = [b for b in d.blocks if not page or (b.page_index or 0) + 1 == page]
    eqs = [b for b in blocks if b.type == "equation" and (b.text or "").strip()]
    tabs = [b for b in blocks if b.type == "table" and (b.text or "").strip()]
    imgs = [b for b in blocks if b.type in ("image", "chart")]
    recs = figure_records(d)
    cap_recs = [r for r in recs if r["cap"] and (not page or (r["cap"].page_index or 0) + 1 == page)]
    lines = [f"doc={d.document_id} | {d.title} | equations={len(eqs)} "
             f"tables={len(tabs)} figures={len(cap_recs)} "
             f"image_blocks={len(imgs)}"]
    for b in eqs[:8]:
        tag = add_source(d, b, "block", b.text or "")
        lines.append(f"[{tag}] equation p{(b.page_index or 0) + 1} "
                     f"block_id={b.block_id}: {clip(b.text or '', 220)}")
    for b in tabs[:8]:
        tag = add_source(d, b, "listing", b.text or "")
        rows = (b.text or "").count("<tr")
        lines.append(f"[{tag}] table p{(b.page_index or 0) + 1} rows={rows} "
                     f"block_id={b.block_id}: "
                     f"{clip(re.sub(r'<[^>]+>', ' ', b.text or ''), 220)}")
    for rec in cap_recs:
        cap = rec["cap"]
        page = (cap.page_index or 0) + 1
        tag = add_source(d, cap, "figure", cap.text or "")
        lines.append(f"[{tag}] figure {rec['num']} p{page} "
                     f"block_id={cap.block_id}: {clip(figure_caption(cap.text or '')[1], 240)}")
    if len(eqs) > 8 or len(tabs) > 8:
        lines.append("（更多条目未展开）")
    rest = len(imgs) - len(cap_recs)
    if rest > 0:
        lines.append(f"（另有 {rest} 个未带图注的图块，只能定位到页面；"
                     f"图片块没有文字，别用 read_block 读 S 编号）")
    return "\n".join(lines), False


def tool_table(meta, args):
    docs = docs_for(meta)
    d = find_doc(docs, str(args.get("doc_id") or ""))
    if not d:
        return "（没有这篇文档）", False
    got = tables(meta).table_value(str(args.get("metric") or ""),
                               str(args.get("tracker") or ""),
                               str(args.get("dataset") or ""), [d.document_id])
    if not got.get("ok"):
        return f"（表格里查不到：{got.get('reason') or 'no matching cell'}）", False
    cell = got["cells"][0]
    tag = add_source(d, FakeBlock(cell.get("block_id") or "", cell.get("page") or 0),
                     "table",
                     f"{cell.get('caption')} | {cell.get('row_label')} | "
                     f"{cell.get('header')} = {cell.get('value')}")
    return (f"[{tag}] {cell.get('caption')} | {cell.get('row_label')} | "
            f"{cell.get('header')} = {cell.get('value')}"), False


def tool_web(meta, args):
    global _WEB_TEXT
    if not meta.get("net"):
        return "（用户没有开启联网，web_search 不可用）", False
    from combine_agent.websearch import search as web_search
    out = web_search(str(args.get("query") or "")[:300], 3)
    if not out:
        return "（没有取得外部结果）", False
    _WEB_TEXT = out[:4000]
    try:
        (run_dir(meta) / "web.txt").write_text(_WEB_TEXT, encoding="utf-8")
    except Exception:
        pass
    return clip(out, 2600), True


def tool_docs(meta, args):
    docs = docs_for(meta)
    return "\n".join(f"doc_id={d.document_id} | {d.title} | "
                     f"{len(d.blocks)} blocks | {len(d.sections)} sections | "
                     f"{len([r for r in figure_records(d) if r['cap']])} figures"
                     for d in docs), False


def tool_finalize(meta, args):
    global _WEB_TEXT
    answer = str(args.get("answer") or "").strip()
    tags = [str(t) for t in (args.get("sources") or []) if str(t) in _SOURCES]
    for t in re.findall(r"\[(S\d+)\]", answer):
        if t in _SOURCES and t not in tags:
            tags.append(t)
    payload = {
        "answer": answer,
        "sources": tags,
        "source_meta": {t: _SOURCES[t] for t in tags},
        "all_sources": len(_SOURCES),
        "web_text": _WEB_TEXT,
        "ms": int(time.time() * 1000),
    }
    (run_dir(meta) / "final.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return "已记录最终答案（finalize 成功）", False


TOOLS = {
    "search_docs": {
        "desc": "块级检索：给关键词，返回带 S 编号的原文片段（doc_id/page/section）。"
                "问图用 'Figure 3' 或 '图3'（中文图词会自动补英文同义词，并优先返回图注）。",
        "schema": {"type": "object", "properties": {
            "query": {"type": "string"}, "k": {"type": "integer"}},
            "required": ["query"]},
        "fn": tool_search,
    },
    "read_block": {
        "desc": "读一个块的完整文本（block_id 见检索观察）；图片块会返回它的图注。",
        "schema": {"type": "object", "properties": {"block_id": {"type": "string"}},
                   "required": ["block_id"]},
        "fn": tool_read_block,
    },
    "read_section": {
        "desc": "分段读章节原文和图块清单；按 next_offset 继续。",
        "schema": {"type": "object", "properties": {
            "doc_id": {"type": "string"}, "section_id": {"type": "string"},
            "offset": {"type": "integer"}, "include_figures": {"type": "boolean"}},
            "required": ["doc_id", "section_id"]},
        "fn": tool_read_section,
    },
    "list_sections": {
        "desc": "按原文顺序列出章节 ID 和页码，全面阅读时用 next_offset 翻页。",
        "schema": {"type": "object", "properties": {
            "doc_id": {"type": "string"}, "offset": {"type": "integer"}},
            "required": ["doc_id"]},
        "fn": tool_list_sections,
    },
    "read_figure": {
        "desc": "获取实际图片和图注；传 doc_id 以及 figure（如 A.1）或 block_id。",
        "schema": {"type": "object", "properties": {
            "doc_id": {"type": "string"}, "figure": {"type": "string"},
            "block_id": {"type": "string"}}, "required": ["doc_id"]},
        "fn": tool_read_figure,
    },
    "read_evidence": {
        "desc": "用检查点中保留的来源编号重新读取文字或图像。",
        "schema": {"type": "object", "properties": {"evidence": {"type": "string"}},
                   "required": ["evidence"]},
        "fn": tool_read_evidence,
    },
    "isolated_findings": {
        "desc": "读取隔离文档代理返回的结论和来源，供跨文档汇总。",
        "schema": {"type": "object", "properties": {}},
        "fn": tool_isolated_findings,
    },
    "inventory": {
        "desc": "结构清单：一篇文档的公式/表格/图计数，并展开前 8 条（含图号、图注与页码）；"
                "问“几个/哪些/图”先调这个。",
        "schema": {"type": "object", "properties": {"doc_id": {"type": "string"},
                   "page": {"type": "integer", "description": "Optional PDF page number, starting at 1"}},
                   "required": ["doc_id"]},
        "fn": tool_inventory,
    },
    "table_lookup": {
        "desc": "DuckDB 精确查表：metric/tracker/dataset 必须来自表格原文。",
        "schema": {"type": "object", "properties": {
            "doc_id": {"type": "string"}, "metric": {"type": "string"},
            "tracker": {"type": "string"}, "dataset": {"type": "string"}},
            "required": ["doc_id", "metric", "tracker"]},
        "fn": tool_table,
    },
    "web_search": {
        "desc": "公开网页搜索（仅用户开启联网时可用；只发问题关键词）。",
        "schema": {"type": "object", "properties": {"query": {"type": "string"}},
                   "required": ["query"]},
        "fn": tool_web,
    },
    "list_documents": {
        "desc": "列出本次问答可用的文档（doc_id + 标题 + 规模）。",
        "schema": {"type": "object", "properties": {}},
        "fn": tool_docs,
    },
    "finalize": {
        "desc": "收尾必须调用：提交最终答案与用到的来源编号（如 [\"S3\",\"S5\"]）。",
        "schema": {"type": "object", "properties": {
            "answer": {"type": "string"},
            "sources": {"type": "array", "items": {"type": "string"}}},
            "required": ["answer"]},
        "fn": tool_finalize,
    },
}


def call_tool(name: str, args: dict, meta: dict) -> str:
    global _META
    if meta and not _META:
        # 每个 MCP 连接绑定一个由服务端指定的 run。
        _META = meta
    spec = TOOLS.get(name)
    if not spec:
        return f"未知工具 {name}"
    t0 = time.perf_counter()
    try:
        if meta.get("isolated_findings") and name not in {
            "isolated_findings", "list_documents", "read_evidence", "finalize", "web_search",
        }:
            obs, external = "请使用 isolated_findings 汇总，必要时按编号 read_evidence。", False
        else:
            obs, external = spec["fn"](meta, args)
        ok = True
    except Exception as exc:
        obs, external, ok = f"工具出错 {type(exc).__name__}: {exc}", False, False
        log(traceback.format_exc(limit=2))
    plain = " ".join(b["text"] for b in obs if b["type"] == "text") if isinstance(obs, list) else obs
    if isinstance(obs, list):
        args = {**args, "images": sum(b["type"] == "image" for b in obs)}
    record(meta, name, args, plain, int((time.perf_counter() - t0) * 1000), external, ok)
    return obs


def reply(obj) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle(msg: dict):
    method = msg.get("method")
    mid = msg.get("id")
    if method == "initialize":
        reply({"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "docui-tools", "version": "1.0.0"},
            "instructions": "文档问答工具。先用 search_docs/inventory 取材料，"
                            "收尾用 finalize 提交答案与来源编号。"}})
        return
    if method == "tools/list":
        reply({"jsonrpc": "2.0", "id": mid, "result": {"tools": [
            {"name": k, "description": v["desc"], "inputSchema": v["schema"]}
            for k, v in TOOLS.items()]}})
        return
    if method == "tools/call":
        params = msg.get("params") or {}
        name = str(params.get("name") or "")
        args = params.get("arguments") or {}
        try:
            meta = _META or current_run()
        except (OSError, ValueError):
            reply({"jsonrpc": "2.0", "id": mid, "error": {"code": -32000, "message": "unbound run"}})
            return
        out = call_tool(name, args if isinstance(args, dict) else {}, meta)
        reply({"jsonrpc": "2.0", "id": mid, "result": {
            "content": out if isinstance(out, list) else [{"type": "text", "text": out}], "isError": False}})
        return
    if method in ("notifications/initialized", "notifications/cancelled"):
        return
    if method == "ping":
        reply({"jsonrpc": "2.0", "id": mid, "result": {}})
        return
    if mid is not None:
        reply({"jsonrpc": "2.0", "id": mid,
               "error": {"code": -32601, "message": f"method not found: {method}"}})


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        try:
            handle(msg)
        except Exception:
            log(traceback.format_exc())


if __name__ == "__main__":
    main()
