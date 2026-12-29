"""语料加载：把 PaperWeave/MinerU 的 blocks.jsonl 变成带章节树的文档。

PaperWeave 的 blocks.jsonl 只有 `section_path`（大多数正文块为空），真正的
章节信息在标题块（heading_level>0，type='text'）上。这里像 document_agent
的 `sections` 表那样，按阅读顺序走一遍标题栈，把每个块挂到所属章节。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Iterable

from .config import TOKENIZER_JSON

CJK = re.compile(r"[㐀-鿿]")
HEADING_TYPES = {"text", "title", "heading"}
SKIP_TYPES = {"page_number", "header", "footer", "page_footnote"}


# ---------------------------------------------------------------- tokens
class TokenCounter:
    """优先用 Qwen tokenizer 精确计数；不可用时退回字符启发式。"""

    def __init__(self, path: Path = TOKENIZER_JSON):
        self._enc = None
        self._cache: dict[str, int] = {}
        self.backend = "chars/3.6"
        try:
            import tokenizers

            self._enc = tokenizers.Tokenizer.from_file(str(path))
            self.backend = "tokenizers:Qwen3.6-27B"
        except Exception:
            self._enc = None

    def count(self, text: str) -> int:
        if not text:
            return 0
        if text in self._cache:
            return self._cache[text]
        if self._enc is not None:
            n = len(self._enc.encode(text, add_special_tokens=False).ids)
        else:
            # 中文约 1.5 字符/token、英文约 4 字符/token
            cjk = len(CJK.findall(text))
            n = int(cjk / 1.6 + (len(text) - cjk) / 3.8) + 1
        self._cache[text] = n
        return n


_token_counter: TokenCounter | None = None


def tokens(text: str) -> int:
    global _token_counter
    if _token_counter is None:
        _token_counter = TokenCounter()
    return _token_counter.count(text)


def counter_backend() -> str:
    global _token_counter
    if _token_counter is None:
        _token_counter = TokenCounter()
    return _token_counter.backend


# ---------------------------------------------------------------- models
@dataclass
class Block:
    index: int
    block_id: str
    document_id: str
    type: str
    heading_level: int | None
    page_index: int | None
    section_path: tuple[str, ...]
    text: str
    bbox: list | None
    asset_path: str | None
    source: dict = field(default_factory=dict)
    section_id: str = ""
    tokens: int = 0

    @property
    def kind(self) -> str:
        if self.type == "table":
            return "table"
        if self.type in ("image", "chart"):
            return "figure"
        if self.type == "equation":
            return "equation"
        if self.type in SKIP_TYPES:
            return "skip"
        if self.heading_level:
            return "heading"
        return "text"

    @property
    def searchable(self) -> bool:
        return self.kind in ("text", "heading", "table", "figure", "equation")


@dataclass
class Section:
    section_id: str
    document_id: str
    path: tuple[str, ...]
    level: int
    block_ids: list[str] = field(default_factory=list)
    page_start: int | None = None
    tokens: int = 0

    @property
    def title(self) -> str:
        return self.path[-1] if self.path else "(front matter)"

    @property
    def role(self) -> str:
        return section_role(self.path, self.level)


@dataclass
class Document:
    document_id: str
    title: str
    path: Path
    blocks: list[Block]
    sections: list[Section]
    meta: dict = field(default_factory=dict)
    _by_id: dict[str, Block] = field(default_factory=dict)

    def __post_init__(self):
        self._by_id = {b.block_id: b for b in self.blocks}

    def block(self, block_id: str) -> Block:
        return self._by_id[block_id]

    def section(self, section_id: str) -> Section:
        for s in self.sections:
            if s.section_id == section_id:
                return s
        raise KeyError(section_id)

    @property
    def tokens(self) -> int:
        return sum(b.tokens for b in self.blocks if b.searchable)

    def section_of(self, block_id: str) -> Section | None:
        sid = self._by_id[block_id].section_id
        return next((s for s in self.sections if s.section_id == sid), None)

    def reading_blocks(self, include_references: bool = False) -> list[Block]:
        return [b for b in self.blocks
                if b.searchable and (include_references or b.section_path[:1] != ("References",))]


@dataclass
class Corpus:
    root: Path
    documents: list[Document]
    card_index: dict = field(default_factory=dict)

    def by_id(self, document_id: str) -> Document:
        for d in self.documents:
            if d.document_id == document_id:
                return d
        raise KeyError(document_id)

    def get(self, document_id: str | None) -> Document:
        if document_id:
            return self.by_id(document_id)
        if len(self.documents) != 1:
            raise ValueError("corpus 有多篇文档，请用 --doc 指定 document_id")
        return self.documents[0]


ROLE_RULES = [
    ("references", ("reference", "bibliography")),
    ("abstract", ("abstract",)),
    ("introduction", ("introduction", "intro")),
    ("related", ("related work", "related works", "background", "preliminar")),
    ("method", ("method", "approach", "model", "formulation", "algorithm", "observation-centric")),
    ("experiment", ("experiment", "benchmark", "evaluation", "result", "ablation", "implementation")),
    ("conclusion", ("conclusion", "discussion", "future work")),
    ("appendix", ("appendix", "supplement")),
]


def section_role(path: tuple[str, ...], level: int = 2) -> str:
    if level <= 1 and path:
        return "title"
    # 只看叶标题：章节 path 带着论文标题前缀，若用整条路径匹配，
    # 标题里的 "Observation-Centric" 会把 Experiments/Conclusion 都判成 method。
    leaf = (path[-1] if path else "").lower()
    for role, keys in ROLE_RULES:
        if any(k in leaf for k in keys):
            return role
    return "body"


def _heading_text(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _derive_sections(doc_id: str, blocks: list[Block]) -> list[Section]:
    """标题栈 → 章节。相邻同名标题不会重复建节。"""
    sections: list[Section] = []
    by_path: dict[tuple[str, ...], Section] = {}
    stack: list[tuple[int, str]] = []
    seq = 0
    current: tuple[str, ...] = ("(front matter)",)

    def ensure(path: tuple[str, ...], level: int) -> Section:
        nonlocal seq
        if path in by_path:
            return by_path[path]
        # 解析器直接给的 ("References",) 与标题栈建的 (title, "References")
        # 是同一节，按叶标题合并，避免出现两个 References。
        if len(path) == 1:
            hit = next((s for s in sections
                        if s.path and s.path[-1].lower() == path[0].lower()), None)
            if hit is not None:
                by_path[path] = hit
                return hit
        seq += 1
        sec = Section(section_id=f"{doc_id}:s{seq}", document_id=doc_id,
                      path=path, level=level)
        by_path[path] = sec
        sections.append(sec)
        return sec

    front = ensure(("(front matter)",), 0)
    for b in blocks:
        if b.kind == "heading":
            h = _heading_text(b.text)
            if not h:
                continue
            level = int(b.heading_level or 2)
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, h))
            current = tuple(t for _, t in stack)
            b.section_path = current
            sec = ensure(current, level)
            sec.block_ids.append(b.block_id)
            b.section_id = sec.section_id
            if sec.page_start is None:
                sec.page_start = b.page_index
            continue

        if b.section_path:  # 解析器直接给了章节（如 References）
            path = tuple(b.section_path)
            lvl = 2
        else:
            path = current
            lvl = len(path)
        sec = ensure(path, lvl)
        if not b.searchable:
            b.section_id = sec.section_id
            continue
        sec.block_ids.append(b.block_id)
        b.section_id = sec.section_id
        if sec.page_start is None:
            sec.page_start = b.page_index

    token_of = {b.block_id: b.tokens for b in blocks}
    for sec in sections:
        sec.tokens = sum(token_of.get(bid, 0) for bid in sec.block_ids)
    return [s for s in sections if s.block_ids]


def load_document(doc_dir: Path) -> Document:
    meta = json.loads((doc_dir / "document.json").read_text(encoding="utf-8"))
    doc_id = meta.get("document_id") or doc_dir.name
    rows = [json.loads(line) for line in
            (doc_dir / "blocks.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    rows.sort(key=lambda r: (r.get("page_index") if r.get("page_index") is not None else 0,
                             r.get("source", {}).get("source_index", 0)))
    blocks = []
    for i, r in enumerate(rows):
        text = r.get("text") or ""
        b = Block(
            index=i,
            block_id=r["block_id"],
            document_id=doc_id,
            type=r.get("type") or "text",
            heading_level=r.get("heading_level"),
            page_index=r.get("page_index"),
            section_path=tuple(r.get("section_path") or ()),
            text=text,
            bbox=r.get("bbox"),
            asset_path=r.get("asset_path"),
            source=r.get("source") or {},
        )
        b.tokens = tokens(text) if b.searchable else 0
        blocks.append(b)
    sections = _derive_sections(doc_id, blocks)
    title = meta.get("title") or next((b.text for b in blocks if b.kind == "heading"), doc_id)
    return Document(document_id=doc_id, title=title, path=doc_dir, blocks=blocks,
                    sections=sections, meta=meta)


@lru_cache(maxsize=8)
def load_corpus(root: str | Path) -> Corpus:
    """加载 PaperWeave 布局：papers/*/blocks.jsonl；也接受直接给单个 paper 目录。"""
    root = Path(root).resolve()
    dirs: list[Path]
    if (root / "papers").is_dir():
        dirs = sorted(p for p in (root / "papers").iterdir()
                      if (p / "blocks.jsonl").is_file())
    elif (root / "blocks.jsonl").is_file():
        dirs = [root]
    else:
        # 兼容 document_agent workspace：递归找 blocks.jsonl
        dirs = sorted({p.parent for p in root.rglob("blocks.jsonl")})
    if not dirs:
        raise FileNotFoundError(f"{root} 下没有 blocks.jsonl")
    docs = [load_document(d) for d in dirs]
    cards = {}
    card_file = root / "indexes" / "doc_cards.json"
    if card_file.is_file():
        try:
            cards = json.loads(card_file.read_text(encoding="utf-8"))
        except Exception:
            cards = {}
    return Corpus(root=root, documents=docs, card_index=cards)