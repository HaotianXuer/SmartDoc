"""上传解析：把 PDF / DOCX / TXT / MD 转成 PaperWeave 兼容的 blocks.jsonl。

combine_agent 的下游（导航、分片、DuckDB、覆盖断言）只认识
`papers/<doc_id>/{document.json,blocks.jsonl}`。这里用 PyMuPDF / python-docx
做一条“够用且可核对”的快速解析链：

- PDF：按字体大小/加粗/编号识别标题；`page.find_tables()` 抽表格并输出 HTML；
  与表格 bbox 重叠的正文块丢弃（否则表格正文会被读两遍）；页眉页脚/页码丢弃。
- DOCX：按 Heading 样式与编号识别标题；按文档顺序保留段落与表格。
- TXT/MD：Markdown 标题；空行分段；pipe table 转 HTML。

不调用 MinerU（本机 4.x 与 PaperWeave 0.4.3 不兼容）。解析结果全部落盘，
原始上传文件不执行、不进入解释器路径。
"""
from __future__ import annotations

import hashlib
import html as htmlmod
import io
import json
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

CJK = re.compile(r"[㐀-鿿]")
NUM_HEADING = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+[A-Z0-9一-鿿]")
CAPTION_START = re.compile(r"^\s*(table|tab\.|表)\s*[0-9一二三四五六七八九十]", re.I)
KNOWN_HEADINGS = {
    "abstract", "introduction", "related work", "related works", "background",
    "method", "methods", "methodology", "approach", "experiments", "experiment",
    "results", "discussion", "conclusion", "conclusions", "references",
    "acknowledgments", "acknowledgements", "appendix", "supplementary",
    "摘要", "引言", "相关工作", "方法", "实验", "结果", "讨论", "结论", "参考文献",
}
PAGE_FURNITURE = re.compile(r"^\s*(?:page\s*)?\d{1,4}\s*(?:/\s*\d{1,4})?\s*$", re.I)


# ------------------------------------------------------------------ helpers
def _sha(text: str | bytes) -> str:
    if isinstance(text, str):
        text = text.encode("utf-8")
    return hashlib.sha256(text).hexdigest()


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _safe_name(name: str) -> str:
    name = Path(name or "upload").name
    name = re.sub(r"[^\w.\-()一-鿿 ]+", "_", name).strip()
    return name[:160] or "upload"


def _join_lines(lines: Iterable[str]) -> str:
    out = ""
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if not out:
            out = line
            continue
        if out.endswith("-") and line[:1].islower():
            out = out[:-1] + line
        elif CJK.search(out[-1:]) or CJK.search(line[:1]):
            out += line
        elif line[:1] in ".,;:!?%)]}":
            out += line
        else:
            out += " " + line
    return _norm(out)


def _bbox_area(b) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def _overlap_ratio(a, b) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    return inter / max(1.0, _bbox_area(a))


def _cell(text) -> str:
    if text is None:
        return ""
    if isinstance(text, (list, tuple)):
        text = " ".join(_cell(x) for x in text)
    return _norm(str(text).replace("\n", " "))


def _table_html(rows: list[list]) -> str:
    clean = [[_cell(c) for c in row] for row in rows if row]
    if not clean:
        return ""
    width = max(len(r) for r in clean)
    lines = ["<table>"]
    for ri, row in enumerate(clean):
        row = row + [""] * (width - len(row))
        tag = "th" if ri == 0 else "td"
        lines.append("<tr>" + "".join(
            f"<{tag}>{htmlmod.escape(c)}</{tag}>" for c in row) + "</tr>")
    lines.append("</table>")
    return "".join(lines)


def _page_chars(page) -> list[tuple[str, float, float, float, float]]:
    """rawdict 字符 + 原点坐标；用于按单元格 bbox 重建表格文本。"""
    out = []
    try:
        raw = page.get_text("rawdict")
    except Exception:
        return out
    for block in raw.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                for ch in span.get("chars", []):
                    text = ch.get("c") or ""
                    if not text:
                        continue
                    ox, oy = (ch.get("origin") or (0, 0))[:2]
                    bb = ch.get("bbox") or (ox, oy, ox, oy)
                    out.append((text, float(ox), float(oy),
                                float(bb[2] - bb[0]), float(bb[3] - bb[1])))
    return out


def _cell_text(chars, bbox) -> str:
    x0, y0, x1, y1 = bbox
    inside = [c for c in chars
              if x0 - 0.5 <= c[1] <= x1 + 0.5 and y0 - 0.5 <= c[2] <= y1 + 0.5]
    if not inside:
        return ""
    inside.sort(key=lambda c: (c[2], c[1]))
    lines: list[list[tuple]] = []
    for ch in inside:
        if not lines or abs(ch[2] - lines[-1][0][2]) > 2.5:
            lines.append([ch])
        else:
            lines[-1].append(ch)
    out_lines = []
    for line in lines:
        line.sort(key=lambda c: c[1])
        buf = ""
        prev = None
        for text, x, y, w, h in line:
            if prev is not None and x - prev > max(0.9, h * 0.22):
                buf += " "
            buf += text
            prev = x + w
        out_lines.append(_norm(buf))
    return "\n".join(x for x in out_lines if x)


def _table_rows_from_chars(table, chars) -> list[list[str]]:
    rows = []
    for row in getattr(table, "rows", []) or []:
        cells = []
        for cell in getattr(row, "cells", []) or []:
            cells.append(_cell_text(chars, cell) if cell else "")
        if any(c.strip() for c in cells):
            rows.append(cells)
    return rows


def _reconstruct_rows(raw_rows: list[list]) -> list[list[str]]:
    """PyMuPDF `strategy="text"` 会把相邻无横线的行合并进同一个单元格。

    它给出的单元格文本形如 ``59\\n.\\n3``（小数点单独一行）或
    ``FairMOT\\nTransCt``（多行行标签）。这里按“小数点/千分位与上一行合并”
    还原每个单元格的 token，再按最大 token 数把合并行拆开。
    """
    rows: list[list[str]] = []
    for raw in raw_rows or []:
        cells: list[list[str]] = []
        for raw_cell in raw:
            lines = [x.strip() for x in str(raw_cell or "").split("\n")]
            toks: list[str] = []
            for line in lines:
                if not line:
                    continue
                if re.fullmatch(r"[.,:;]+", line) and toks:
                    toks[-1] += line
                else:
                    toks.append(line)
            cells.append(toks or [""])
        if not cells:
            continue
        n = max(len(c) for c in cells)
        if n <= 1:
            rows.append([c[0] for c in cells])
            continue
        for k in range(n):
            out = []
            for toks in cells:
                if len(toks) == n:
                    out.append(toks[k])
                elif len(toks) == 1:
                    parts = toks[0].split()
                    if len(parts) == n:
                        out.append(parts[k])
                    else:
                        out.append(toks[0] if k == 0 else "")
                else:
                    out.append(toks[k] if k < len(toks) else "")
            if any(x.strip() for x in out):
                rows.append(out)
    return rows


def _merge_title_blocks(elements: list[Element], page_h: float) -> tuple[list[Element], str]:
    """论文标题常被 PyMuPDF 拆成 2–3 个同字号块；合并成一条 heading。"""
    cand = [e for e in elements
            if e.type == "text" and e.heading_level == 1 and e.bbox
            and e.bbox[1] < page_h * 0.38]
    if len(cand) < 2:
        return elements, (cand[0].text if cand else "")
    cand.sort(key=lambda e: e.bbox[1])
    groups: list[list[Element]] = [[cand[0]]]
    for el in cand[1:]:
        prev = groups[-1][-1]
        gap = el.bbox[1] - prev.bbox[3]
        same_size = abs(el.size - prev.size) <= 3.2
        if 0 <= gap <= 30 and same_size:
            groups[-1].append(el)
        else:
            groups.append([el])
    title = ""
    drop: set[int] = set()
    for gi, group in enumerate(groups):
        if len(group) < 2:
            continue
        merged = _join_lines([e.text for e in group])
        first = group[0]
        first.text = merged
        first.bbox = [min(e.bbox[0] for e in group),
                      min(e.bbox[1] for e in group),
                      max(e.bbox[2] for e in group),
                      max(e.bbox[3] for e in group)]
        for e in group[1:]:
            drop.add(id(e))
        if gi == 0:
            title = merged
    if not title:
        title = cand[0].text
    return [e for e in elements if id(e) not in drop], title


def _order_page(elements: list[Element], page_w: float) -> list[Element]:
    """两栏论文的阅读顺序：全宽块作为分隔，栏内先左后右。"""
    if not elements:
        return elements
    elements = sorted(elements, key=lambda e: (
        e.bbox[1] if e.bbox else 0, e.bbox[0] if e.bbox else 0))
    bands: list[list[Element]] = []
    cur: list[Element] = []
    for el in elements:
        width = (el.bbox[2] - el.bbox[0]) if el.bbox else 0
        if width >= page_w * 0.72:
            if cur:
                bands.append(cur)
                cur = []
            bands.append([el])
        else:
            cur.append(el)
    if cur:
        bands.append(cur)
    out: list[Element] = []
    for band in bands:
        if len(band) == 1:
            out.extend(band)
            continue
        left, right = [], []
        for el in band:
            x0, x1 = (el.bbox[0], el.bbox[2]) if el.bbox else (0, 0)
            (left if (x0 + x1) / 2 <= page_w * 0.5 else right).append(el)
        out.extend(sorted(left, key=lambda e: (e.bbox[1], e.bbox[0])))
        out.extend(sorted(right, key=lambda e: (e.bbox[1], e.bbox[0])))
    return out


def _markdown_table(lines: list[str]) -> str | None:
    if len(lines) < 2 or "|" not in lines[0]:
        return None
    sep = lines[1].strip().strip("|")
    if not re.fullmatch(r"\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*", sep or ""):
        return None
    rows = []
    for line in lines:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c or "") for c in cells):
            continue
        rows.append(cells)
    return _table_html(rows)


# ------------------------------------------------------------------ blocks
@dataclass
class Element:
    page: int | None
    bbox: list | None
    type: str
    text: str
    heading_level: int | None = None
    size: float = 0.0
    bold: bool = False
    source_index: int = 0
    order: int = 0
    meta: dict = field(default_factory=dict)


def _heading_level(text: str, size: float, bold: bool, body: float,
                   first_page: bool = False, page_h: float = 0.0,
                   y0: float = 0.0) -> int | None:
    t = _norm(text)
    if not t or len(t) > 220:
        return None
    if not re.search(r"[A-Za-z一-鿿]", t):
        return None
    if re.search(r"(University|Laboratory|Institute|Department|School of|"
                 r"Corresponding author|@)", t, re.I):
        return None
    low = t.lower().rstrip(" :：")
    m = NUM_HEADING.match(t)
    if m:
        depth = m.group(1).count(".") + 2
        if bold or size >= body * 1.03:
            return min(4, depth)
    if low in KNOWN_HEADINGS:
        return 2
    # 论文首页大标题
    if first_page and page_h and y0 < page_h * 0.45 and size >= body * 1.35:
        return 1
    if size >= body * 1.22 and len(t) <= 140:
        return 1 if size >= body * 1.45 else 2
    if size >= body * 1.1 and bold and len(t) <= 140 and not t.endswith("."):
        return 2
    if bold and size >= body * 1.03 and len(t) <= 90 and not t.endswith("."):
        # 形如 “3.2.1 Sensitive to State Noise” 已被编号规则覆盖；
        # 这里只接受全大写/首字母大写且没有句号的短行，降低误判。
        if t.isupper() or re.match(r"^[A-Z一-鿿][^.!?]{2,88}$", t):
            return 2
    return None


def _pdf_parse(data: bytes, filename: str) -> tuple[list[Element], dict, list[str]]:
    import fitz

    doc = fitz.open(stream=data, filetype="pdf")
    warnings: list[str] = []
    sizes: Counter = Counter()
    for page in doc:
        d = page.get_text("dict")
        for b in d.get("blocks", []):
            if b.get("type") != 0:
                continue
            for line in b.get("lines", []):
                for sp in line.get("spans", []):
                    t = (sp.get("text") or "").strip()
                    if len(t) >= 12:
                        sizes[round(float(sp.get("size") or 0), 1)] += len(t)
    body = sizes.most_common(1)[0][0] if sizes else 10.0

    elements: list[Element] = []
    first_page_title: str | None = None
    for pno, page in enumerate(doc):
        page_h = float(page.rect.height)
        page_w = float(page.rect.width)
        table_objs = []
        for strategy in ("text", "lines"):
            try:
                found = page.find_tables(strategy=strategy)
                table_objs = list(getattr(found, "tables", []) or [])
            except Exception as exc:
                warnings.append(f"page {pno + 1}: table detection ({strategy}) "
                                f"failed: {exc}")
            if table_objs:
                break
        table_boxes = [list(t.bbox) for t in table_objs]
        page_chars = _page_chars(page) if table_objs else []

        text_blocks = []
        for b in page.get_text("dict").get("blocks", []):
            if b.get("type") != 0:
                continue
            bbox = list(b.get("bbox") or [0, 0, 0, 0])
            lines, span_sizes, bold_n, span_n = [], [], 0, 0
            for line in b.get("lines", []):
                parts = []
                for sp in line.get("spans", []):
                    txt = sp.get("text") or ""
                    if txt:
                        parts.append(txt)
                        span_sizes.append(float(sp.get("size") or 0))
                        span_n += 1
                        flags = int(sp.get("flags") or 0)
                        font = (sp.get("font") or "").lower()
                        if flags & 16 or any(k in font for k in
                                             ("bold", "black", "semibold", "demi")):
                            bold_n += 1
                if parts:
                    lines.append("".join(parts))
            text = _join_lines(lines)
            if not text:
                continue
            if PAGE_FURNITURE.match(text) and (bbox[1] < 32 or bbox[3] > page_h - 28):
                continue
            if bbox[3] < 30 or bbox[1] > page_h - 18:
                continue
            if any(_overlap_ratio(bbox, tb) > 0.38 for tb in table_boxes):
                continue
            size = max(span_sizes or [body])
            bold = span_n > 0 and bold_n / span_n >= 0.5
            text_blocks.append(Element(
                page=pno, bbox=bbox, type="text", text=text, size=size, bold=bold))

        # 表题：表格上方 80pt 内、以 Table/表 开头的短块
        used_caption: set[int] = set()
        tables: list[Element] = []
        for tob in table_objs:
            try:
                rows = _table_rows_from_chars(tob, page_chars)
                if not rows:
                    rows = _reconstruct_rows(tob.extract() or [])
            except Exception as exc:
                warnings.append(f"page {pno + 1}: table extract failed: {exc}")
                continue
            rows = _reconstruct_rows(rows)
            # 质量门：表头至少 2 个非空格，数据行至少 1 行
            if len(rows) < 2 or sum(1 for c in rows[0] if c.strip()) < 2:
                warnings.append(f"page {pno + 1}: skipped a low-quality table")
                continue
            html = _table_html(rows)
            if not html:
                continue
            tb = list(tob.bbox)
            cap_i = None
            best = None
            for i, el in enumerate(text_blocks):
                if i in used_caption or not CAPTION_START.match(el.text):
                    continue
                if len(el.text) > 400:
                    continue
                above = tb[1] - el.bbox[3]
                below = el.bbox[1] - tb[3]
                if -6 <= above <= 90:
                    score = above
                elif -6 <= below <= 90:
                    score = below + 20
                else:
                    continue
                if best is None or score < best:
                    best, cap_i = score, i
            caption = ""
            if cap_i is not None:
                caption = text_blocks[cap_i].text
                used_caption.add(cap_i)
            tables.append(Element(
                page=pno, bbox=tb, type="table",
                text=html + (("\n" + caption) if caption else ""),
                meta={"caption": caption}))

        page_elements: list[Element] = []
        for i, el in enumerate(text_blocks):
            if i in used_caption:
                continue
            level = _heading_level(el.text, el.size, el.bold, body,
                                   first_page=(pno == 0), page_h=page_h,
                                   y0=el.bbox[1])
            el.heading_level = level
            page_elements.append(el)
        page_elements.extend(tables)
        page_elements = _order_page(page_elements, page_w)
        if pno == 0:
            page_elements, merged_title = _merge_title_blocks(page_elements, page_h)
            if merged_title:
                first_page_title = merged_title
        for oi, el in enumerate(page_elements):
            el.order = oi
        elements.extend(page_elements)

    # 丢掉跨页重复的短页眉/页脚
    if len(doc) >= 3:
        freq: Counter = Counter()
        for el in elements:
            if el.type == "text" and el.heading_level is None and len(el.text) <= 100:
                freq[el.text] += 1
        repeated = {t for t, n in freq.items() if n >= max(3, len(doc) * 0.5)}
        if repeated:
            elements = [el for el in elements
                        if not (el.type == "text" and el.heading_level is None
                                and el.text in repeated)]

    elements.sort(key=lambda e: (e.page if e.page is not None else 0, e.order))
    for i, el in enumerate(elements):
        el.source_index = i

    meta = dict(doc.metadata or {})
    title = _norm(first_page_title or "")
    if len(title) < 8:
        title = _norm(meta.get("title") or "")
    if len(title) < 4:
        title = Path(filename).stem
    info = {
        "title": title,
        "authors": [x.strip() for x in re.split(r"[;,]", meta.get("author") or "")
                    if x.strip()][:20],
        "year": (re.search(r"(19|20)\d{2}", meta.get("creationDate") or "") or
                 [None])[0] if meta.get("creationDate") else None,
        "format": "pdf",
        "pages": len(doc),
        "body_font_size": body,
        "pdf_metadata": {k: meta.get(k) for k in
                         ("title", "author", "subject", "creator", "producer")
                         if meta.get(k)},
        "parser": {"name": "pymupdf", "version": getattr(fitz, "VersionBind", "?")},
    }
    return elements, info, warnings


def _docx_parse(data: bytes, filename: str) -> tuple[list[Element], dict, list[str]]:
    from docx import Document as DocxDocument
    from docx.oxml.ns import qn
    from docx.table import Table as DocxTable
    from docx.text.paragraph import Paragraph as DocxParagraph

    doc = DocxDocument(io.BytesIO(data))
    warnings: list[str] = []
    elements: list[Element] = []

    def style_level(style_name: str) -> int | None:
        s = (style_name or "").lower()
        m = re.match(r"(?:heading|标题)\s*([1-6])", s)
        if m:
            return int(m.group(1))
        if s in ("title", "标题"):
            return 1
        return None

    parent = doc
    body = doc.element.body
    for child in body.iterchildren():
        if child.tag == qn("w:p"):
            p = DocxParagraph(child, parent)
            text = _norm(p.text)
            if not text:
                continue
            level = style_level(getattr(p.style, "name", "") or "")
            bold = any(r.bold for r in p.runs if r.text.strip())
            if level is None:
                level = _heading_level(text, 12.0, bold, 10.0)
            elements.append(Element(page=None, bbox=None, type="text",
                                    text=text, heading_level=level, bold=bold))
        elif child.tag == qn("w:tbl"):
            t = DocxTable(child, parent)
            rows = [[_cell(c.text) for c in row.cells] for row in t.rows]
            html = _table_html(rows)
            if not html:
                continue
            caption = ""
            if elements and elements[-1].type == "text" \
                    and elements[-1].heading_level is None \
                    and CAPTION_START.match(elements[-1].text) \
                    and len(elements[-1].text) < 400:
                caption = elements.pop().text
            elements.append(Element(page=None, bbox=None, type="table",
                                    text=html + (("\n" + caption) if caption else ""),
                                    meta={"caption": caption}))

    props = doc.core_properties
    title = _norm(props.title or "")
    if len(title) < 4:
        title = next((e.text for e in elements
                      if e.heading_level == 1 and len(e.text) >= 8), "")
    if len(title) < 4:
        title = Path(filename).stem
    info = {
        "title": title, "authors": [a.strip() for a in (props.author or "").split(";")
                                    if a.strip()][:20],
        "year": (props.created.year if getattr(props, "created", None) else None),
        "format": "docx", "pages": None,
        "parser": {"name": "python-docx", "version": "1.x"},
    }
    return elements, info, warnings


def _text_parse(data: bytes, filename: str) -> tuple[list[Element], dict, list[str]]:
    warnings: list[str] = []
    text = None
    for enc in ("utf-8", "gb18030", "utf-16"):
        try:
            text = data.decode(enc)
            if enc != "utf-8":
                warnings.append(f"decoded as {enc}")
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = data.decode("utf-8", errors="replace")
        warnings.append("decoded with replacement characters")

    is_md = Path(filename).suffix.lower() in (".md", ".markdown")
    elements: list[Element] = []
    lines = text.splitlines()
    i = 0
    para: list[str] = []

    def flush():
        if not para:
            return
        joined = _join_lines(para)
        if joined:
            level = _heading_level(joined, 12.0, False, 10.0)
            elements.append(Element(page=None, bbox=None, type="text",
                                    text=joined, heading_level=level))
        para.clear()

    while i < len(lines):
        line = lines[i].rstrip()
        md = re.match(r"^(#{1,6})\s+(.+)$", line) if is_md else None
        if md:
            flush()
            elements.append(Element(page=None, bbox=None, type="text",
                                    text=_norm(md.group(2)),
                                    heading_level=len(md.group(1))))
            i += 1
            continue
        if is_md and i + 1 < len(lines) and "|" in line:
            j = i
            tbl = []
            while j < len(lines) and "|" in lines[j] and lines[j].strip():
                tbl.append(lines[j])
                j += 1
            html = _markdown_table(tbl) if len(tbl) >= 2 else None
            if html:
                flush()
                caption = para[-1] if para and CAPTION_START.match(para[-1]) else ""
                if caption:
                    para.pop()
                elements.append(Element(page=None, bbox=None, type="table",
                                        text=html + (("\n" + caption) if caption else ""),
                                        meta={"caption": caption}))
                i = j
                continue
        if not line.strip():
            flush()
            i += 1
            continue
        if not is_md and not para:
            # 纯文本里独立的短行 + 编号/已知标题，直接当标题
            level = _heading_level(line, 12.0, False, 10.0)
            if level and len(line) <= 100 and not line.rstrip().endswith("."):
                elements.append(Element(page=None, bbox=None, type="text",
                                        text=_norm(line), heading_level=level))
                i += 1
                continue
        para.append(line)
        i += 1
    flush()

    title = next((e.text for e in elements if e.heading_level == 1 and
                  len(e.text) >= 6), "") or Path(filename).stem
    info = {"title": title, "authors": [], "year": None,
            "format": "md" if is_md else "txt", "pages": None,
            "parser": {"name": "text", "version": "builtin"}}
    return elements, info, warnings


def _parse_one(data: bytes, filename: str) -> tuple[list[Element], dict, list[str]]:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        return _pdf_parse(data, filename)
    if suffix == ".docx":
        return _docx_parse(data, filename)
    if suffix in (".txt", ".md", ".markdown", ".rst"):
        return _text_parse(data, filename)
    if suffix in (".html", ".htm"):
        raise ValueError("暂不支持 HTML 上传；请转成 PDF/DOCX/TXT/MD")
    raise ValueError(f"不支持的格式 {suffix or '(无扩展名)'}；"
                     "支持 PDF/DOCX/TXT/MD")


def _cards_for(doc_dir: Path, doc_id: str, title: str, elements: list[Element]) -> dict:
    """生成最小 doc_cards，用于标题/方法/数据集/指标路由。"""
    tables, headers, datasets = [], set(), set()
    for el in elements:
        if el.type != "table":
            continue
        cap = (el.meta or {}).get("caption") or ""
        if cap:
            tables.append({"label": (re.match(r"(?:table|表)\s*([0-9]+)", cap, re.I) or
                                     [None, ""])[1], "caption": cap, "page": el.page})
        from .tables import parse_html_table, dataset_of
        rows, _ = parse_html_table(el.text)
        if rows:
            headers.update(h for h in rows[0] if h)
        ds = dataset_of(cap)
        if ds:
            datasets.add(ds)
    metrics = {h for h in headers
              if re.fullmatch(r"[A-Za-z][A-Za-z0-9 @()/%\-]{0,24}", h or "")
              and h.lower() not in ("method", "methods", "tracker", "model", "year")}
    method = re.split(r"[:：]", title, maxsplit=1)[0].strip()[:160]
    roles = []
    for el in elements:
        if el.heading_level:
            from .corpus import section_role
            roles.append(section_role((el.text,), el.heading_level))
    return {
        "document_id": doc_id, "title": title, "year": None,
        "method": method, "abstract": "", "datasets": sorted(datasets),
        "metrics": sorted(metrics)[:40], "tables": tables[:30],
        "sections": list(dict.fromkeys(roles))[:20],
    }


def ingest_uploads(files: list[tuple[str, bytes]], session_dir: Path,
                   source_names: dict[str, str] | None = None) -> dict:
    """解析多个上传文件，落盘为会话语料；返回会话元数据。"""
    session_dir = Path(session_dir)
    papers = session_dir / "papers"
    papers.mkdir(parents=True, exist_ok=True)
    (session_dir / "indexes").mkdir(exist_ok=True)
    source_names = source_names or {}
    docs: list[dict] = []
    cards: dict[str, dict] = {}
    warnings_all: list[str] = []
    for filename, data in files:
        t0 = time.perf_counter()
        safe = _safe_name(filename)
        try:
            elements, info, warnings = _parse_one(data, safe)
        except Exception as exc:
            docs.append({"filename": safe, "ok": False,
                         "error": f"{type(exc).__name__}: {exc}"})
            continue
        if not elements:
            docs.append({"filename": safe, "ok": False,
                         "error": "解析结果为空（扫描版 PDF 可能没有文本层）"})
            continue
        doc_id = "doc_" + _sha(data)[:16]
        doc_dir = papers / doc_id
        doc_dir.mkdir(parents=True, exist_ok=True)
        blocks = []
        for i, el in enumerate(elements):
            text = el.text or ""
            bid = "blk_" + _sha(f"{doc_id}|{i}|{text[:120]}")[:20]
            blocks.append({
                "block_id": bid, "document_id": doc_id, "type": el.type,
                "heading_level": el.heading_level, "page_index": el.page,
                "section_path": [], "text": text, "bbox": el.bbox,
                "asset_path": None,
                "source": {"parser": "combine_agent.ingest",
                           "parser_version": "1.0",
                           "source_file": source_names.get(safe, safe),
                           "source_index": i}})
        tables = sum(1 for e in elements if e.type == "table")
        chars = sum(len(e.text) for e in elements)
        title = info.get("title") or Path(safe).stem
        meta = {
            "document_id": doc_id, "work_id": "work_" + _sha(doc_id)[:16],
            "sha256": _sha(data), "format": info.get("format"),
            "version": "unknown", "title": title,
            "authors": info.get("authors") or [], "year": info.get("year"),
            "doi": None, "arxiv_id": None, "source_path": f"uploads/{safe}",
            "parser": dict(info.get("parser") or {}, processed_at=time.strftime(
                "%Y-%m-%dT%H:%M:%S")),
            "block_count": len(blocks), "asset_count": 0,
            "upload_filename": safe,
            "stats": {"pages": info.get("pages"), "blocks": len(blocks),
                      "tables": tables, "sections": None,
                      "chars": chars, "body_font_size": info.get("body_font_size")},
            "warnings": warnings,
        }
        (doc_dir / "document.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        with (doc_dir / "blocks.jsonl").open("w", encoding="utf-8") as fh:
            for row in blocks:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        cards[doc_id] = _cards_for(doc_dir, doc_id, title, elements)
        docs.append({
            "doc_id": doc_id, "ok": True, "filename": safe, "title": title,
            "format": info.get("format"), "pages": info.get("pages"),
            "blocks": len(blocks), "tables": tables, "chars": chars,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
            "warnings": warnings,
            "parser": (info.get("parser") or {}).get("name"),
        })
        warnings_all.extend(f"{safe}: {w}" for w in warnings)
    (session_dir / "indexes" / "doc_cards.json").write_text(
        json.dumps(cards, ensure_ascii=False, indent=1), encoding="utf-8")
    session = {
        "ok": all(d.get("ok") for d in docs) and bool(docs),
        "docs": docs, "warnings": warnings_all,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "root": str(session_dir),
    }
    (session_dir / "session.json").write_text(
        json.dumps(session, ensure_ascii=False, indent=1), encoding="utf-8")
    return session