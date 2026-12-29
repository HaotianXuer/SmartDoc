"""Preserve tables and images omitted by PaperWeave's HTML normalizer."""
from __future__ import annotations

import base64
import binascii
import html
import re
from html.parser import HTMLParser

IMAGE = re.compile(r"data:image/(png|jpeg|webp|gif);base64,([a-z0-9+/=\s]+)", re.I)
NON_VISIBLE = {"head", "script", "style", "template"}


def plain(value):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", value)).casefold().split())


class HTMLResources(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.source = source
        self.line_offsets = [0, *(m.end() for m in re.finditer("\n", source))]
        self.depth = 0
        self.table_start = None
        self.resources = []
        self.visible = []
        self.hidden = []

    def char_position(self):
        line, column = self.getpos()
        return self.line_offsets[line - 1] + column

    def handle_starttag(self, tag, attrs):
        if tag in NON_VISIBLE:
            self.hidden.append(tag)
        if self.hidden:
            return
        if tag == "table":
            if self.depth == 0:
                self.table_start = self.char_position()
            self.depth += 1
        if tag == "img":
            values = dict(attrs)
            self.resources.append((self.char_position(), "image", values.get("alt") or "", values.get("src") or ""))

    def handle_endtag(self, tag):
        if self.hidden:
            if self.hidden[-1] == tag:
                self.hidden.pop()
            return
        if tag == "table" and self.depth:
            self.depth -= 1
            if self.depth == 0:
                end = self.source.find(">", self.char_position()) + 1
                self.resources.append((self.table_start, "table", self.source[self.table_start:end], ""))

    def handle_data(self, value):
        if not self.hidden and (normalized := " ".join(value.casefold().split())):
            self.visible.append(normalized)


def supplement_html(source, paper, blocks):
    markup = source.read_text(encoding="utf-8-sig", errors="replace")
    # Some offline adapters supply a normalized text source with a .html name.
    if not re.search(r"<[A-Za-z][^>]*>", markup):
        return blocks, 0
    parser = HTMLResources(markup)
    parser.feed(markup)
    parser.close()
    if parser.depth:
        start = parser.table_start
        parser.resources.append((start, "table", markup[start:], ""))
    existing_tables = {plain(block["text"]) for block in blocks if block["type"] == "table"}
    existing_images = sum(block["type"] == "image" for block in blocks)
    positions = []
    cursor = 0
    for block in blocks:
        prefix = (block.get("text") or "").strip()
        # PaperWeave extracts visible text. These anchors affect only where a
        # supplementary resource is interleaved, never whether it is retained.
        pos = markup.casefold().find(html.escape(prefix[:40]).casefold(), cursor) if prefix else -1
        if pos >= 0:
            cursor = pos
        positions.append(cursor)
    tagged = list(zip(positions, blocks))
    for offset, kind, value, src in parser.resources:
        if kind == "table" and plain(value) in existing_tables:
            continue
        if kind == "image" and existing_images:
            existing_images -= 1
            continue
        asset_path = None
        block_id = f"html-{kind}-{offset}"
        if match := IMAGE.fullmatch(src):
            suffix = "." + match[1].lower()
            try:
                image = base64.b64decode("".join(match[2].split()), validate=True)
            except binascii.Error:
                image = b""
            if image:
                asset_path = f"assets/{block_id}{suffix}"
                (paper / "assets").mkdir(exist_ok=True)
                (paper / asset_path).write_bytes(image)
        tagged.append((offset, {"block_id": block_id, "type": kind, "text": value,
                                "asset_path": asset_path, "source": {"parser": "paperweave-html-resource",
                                                                      "char_offset": offset}}))
    ordered = [block for _, block in sorted(tagged, key=lambda pair: pair[0])]
    processed = plain(" ".join(block.get("text", "") for block in ordered))
    unmatched = sum(chunk not in processed for chunk in parser.visible)
    return ordered, unmatched
