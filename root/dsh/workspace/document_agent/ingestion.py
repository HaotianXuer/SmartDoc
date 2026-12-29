"""PaperWeave adapter and immutable publication of its original reading order."""
from __future__ import annotations

import fcntl
import hashlib
import mimetypes
import os
import re
import shutil
import signal
import subprocess
import tempfile
import uuid
from collections import defaultdict
from pathlib import Path

from docpack.tables import TableBlock, find_split_tables

from .html_assets import supplement_html
from .model import encode, fingerprint
from .storage import Missing, contained, now

import json

VISUAL_TYPES = {"image", "chart", "figure", "diagram", "scan", "page_image"}
TABLE_ROW = re.compile(r"<tr\b[^>]*>.*?</tr\s*>", re.I | re.S)
REFERENCE = re.compile(
    r"(?:\b(?:fig(?:ure)?\.?|table|section|appendix|footnote)\s*[A-Z]?\d+(?:[.\-]\d+)*"
    r"|(?:图|表|脚注|附录)\s*[A-Z]?\d+(?:[.\-]\d+)*|第\s*[一二三四五六七八九十\d.]+\s*[章节页])",
    re.I,
)
DEFINITION = re.compile(r"定义为|是指|称为|\bis defined as\b|\brefers to\b", re.I)
ASSET_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tiff", ".svg"}
MERGED_TABLE_CELL = re.compile(r"<t[dh]\b[^>]*\b(?:rowspan|colspan)\s*=\s*[\"']?(?:[2-9]|[1-9][0-9]+)(?![0-9])", re.I)
PDF_TABLE_PROFILE = "pdf-table-repair-v1"


def read_json(path, default=None):
    return json.loads(path.read_text()) if path.is_file() else default


def read_lines(path):
    if path.is_file():
        with path.open() as file:
            return [json.loads(line) for line in file if line.strip()]
    return []


def file_hash(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def write_json(path, value):
    path.write_text(encode(value) + "\n", encoding="utf-8")


class PaperWeave:
    """The installed PaperWeave CLI is the parser contract."""

    def __init__(self, settings):
        self.settings = settings

    def parse(self, original, temp):
        corpus = temp / "corpus"
        command = [
            self.settings.paperweave, "run", str(original), "--corpus", str(corpus),
            "--format-policy", "all", "--rename-mode", "keep", "--assets", "all",
            "--keep-parser-output", "--semantic-provider", "deterministic",
            "--device", self.settings.parser_device, "--backend", "pipeline", "--method", "auto", "--json",
        ]
        if self.settings.mineru:
            command.extend(["--mineru-path", self.settings.mineru])
        env = os.environ.copy()
        if self.settings.parser_visible_devices is not None:
            env["CUDA_VISIBLE_DEVICES"] = self.settings.parser_visible_devices
        if self.settings.parser_library_path:
            env["LD_LIBRARY_PATH"] = os.pathsep.join(filter(None, (
                self.settings.parser_library_path, env.get("LD_LIBRARY_PATH"),
            )))
        try:
            with (temp / "paperweave.log").open("wb") as log:
                with subprocess.Popen(command, stdout=log, stderr=log, env=env, cwd=temp,
                                      start_new_session=True) as worker:
                    try:
                        result = worker.wait(timeout=self.settings.parser_timeout)
                    except subprocess.TimeoutExpired:
                        try:
                            os.killpg(worker.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        worker.wait()
                        raise
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError(f"PaperWeave invocation failed ({type(exc).__name__})") from None
        papers = sorted((corpus / "papers").glob("*/blocks.jsonl"))
        if result != 0 or len(papers) != 1:
            raise ValueError(f"PaperWeave produced {len(papers)} readable documents (exit {result})")
        return papers[0].parent, corpus


def native_images(corpus, metadata, original):
    """Resolve retained native crops by page and normalized bounding box."""
    parser = metadata.get("parser") or {}
    paths = []
    if parser.get("raw_directory") and parser.get("content_file"):
        raw = Path(parser["raw_directory"])
        try:
            paths.append(contained(corpus, str(raw / parser["content_file"])))
        except ValueError:
            pass
    paths.extend(sorted((corpus / "_mineru_raw" / original.stem).glob("*/*_content_list.json")))
    if parser.get("content_file"):
        paths.extend(sorted((corpus / "_mineru_raw").glob(f"*/*/{Path(parser['content_file']).name}")))
    for path in dict.fromkeys(paths):
        if not path.is_file() or not path.resolve().is_relative_to(corpus.resolve()):
            continue
        indexed = defaultdict(set)
        for item in read_json(path, []):
            if not item.get("img_path") or not item.get("bbox") or "page_idx" not in item:
                continue
            key = (item["page_idx"], tuple(item["bbox"]))
            image = contained(path.parent, item["img_path"])
            if image.is_file():
                indexed[key].add(image)
        return {key: next(iter(images)) for key, images in indexed.items() if len(images) == 1}, path
    return {}, None


def original_pages(original, meta, quality):
    if original.suffix.lower() == ".doc":
        return None
    if original.suffix.lower() == ".pdf":
        from pypdf import PdfReader
        return len(PdfReader(original).pages)
    return meta.get("page_count") or quality.get("page_count")

def repair_pdf_tables(original, raw):
    candidates = [(i, block) for i, block in enumerate(raw)
                  if block["type"] == "table" and type(block.get("page_index")) is int
                  and block["page_index"] >= 0 and MERGED_TABLE_CELL.search(block.get("text") or "")]
    if not candidates:
        return []
    import pymupdf
    from docpack.tools.repair_tables import repair_block
    unresolved = []
    with pymupdf.open(original) as pdf:
        for i, block in candidates:
            page = block["page_index"]
            repaired = repair_block(pdf[page], block, tolerance=0) if page < len(pdf) else None
            if repaired is None:
                unresolved.append(block["block_id"])
            else:
                raw[i] = repaired
    return unresolved


def add_relations(blocks, original_ids, raw_blocks):
    by_id = {b["block_id"]: b for b in blocks}
    for block, raw in zip(blocks, raw_blocks):
        for key in ("caption_block_id", "footnote_block_id", "related_block_ids", "reference_block_ids"):
            pointers = raw.get(key) or (raw.get("source") or {}).get(key) or []
            if isinstance(pointers, str):
                pointers = [pointers]
            for pointer in pointers:
                if isinstance(pointer, str) and pointer in original_ids:
                    other = by_id[original_ids[pointer]]
                    block["related_block_ids"].append(other["block_id"])
                    other["related_block_ids"].append(block["block_id"])
                    if key == "caption_block_id":
                        block["caption_block_id"] = other["block_id"]
    candidates = [TableBlock(b["block_id"], b["version_id"], b["page"] - 1, b["text"])
                  for b in blocks if b["type"] == "table" and b["page"] is not None]
    for relation in find_split_tables(candidates):
        first, second = (by_id[relation[key]] for key in ("first", "second"))
        first["related_block_ids"].append(second["block_id"])
        second["related_block_ids"].append(first["block_id"])
        second["continued_from"] = first["block_id"]
    labels = defaultdict(list)
    for block in blocks:
        if block["type"] in VISUAL_TYPES | {"table", "footnote", "caption"} or block["heading_level"]:
            text = block["text"]
            match = REFERENCE.match(re.sub(r"<[^>]+>", "", text).lstrip())
            if not match and block["type"] == "table":
                match = REFERENCE.search(text[text.rfind("</table>") + 8:][:200])
            if match:
                labels[re.sub(r"\s|\.", "", match[0].casefold())].append(block["block_id"])
    for block in blocks:
        for match in REFERENCE.finditer(block["text"]):
            targets = labels[re.sub(r"\s|\.", "", match[0].casefold())]
            if len(targets) == 1 and targets[0] != block["block_id"]:
                block["related_block_ids"].append(targets[0])
        block["related_block_ids"] = list(dict.fromkeys(block["related_block_ids"]))


class Ingestion:
    def __init__(self, store, tokenizer, parser):
        self.store = store
        self.tokenizer = tokenizer
        self.parser = parser

    def ingest(self, source, workspace, *, doc_id=None, original_name=None, paper=None, corpus=None):
        source = Path(source)
        filename = Path(original_name or source.name).name
        if not filename or filename in (".", ".."):
            raise ValueError("original filename is required")
        content_hash = file_hash(source)
        if doc_id:
            if not self.store.list_versions(workspace, doc_id):
                raise Missing("document is unavailable")
        else:
            doc_id = "d_" + fingerprint(workspace, content_hash)[:32]
        table_profile = paper is None and Path(filename).suffix.lower() == ".pdf"
        # 表格几何重排是 MinerU 时代的补救：PyMuPDF find_tables 每张候选表要整页
        # 重算，一篇 13 页论文实测 55s，而 Paddle 产出的 <table> HTML 已完整，
        # 重排在 Paddle 文档上几乎总是 unmatched。没有明确开启就不做。
        if table_profile and os.environ.get("DOCUMENT_TABLE_REPAIR", "auto").strip().lower() \
                in ("0", "off", "false", "no", "skip", "disabled"):
            table_profile = False
        profile = (PDF_TABLE_PROFILE,) if table_profile else ()
        version_id = "v_" + fingerprint(workspace, doc_id, content_hash, *profile)[:32]
        locks = self.store.root / "locks"
        locks.mkdir(exist_ok=True)
        with (locks / version_id).open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                return self.store.version(workspace, version_id)
            except Missing:
                pass
            with tempfile.TemporaryDirectory(prefix="ingest-", dir=self.store.root) as temp_dir:
                temp = Path(temp_dir)
                stage = temp / "bundle"
                stage.mkdir()
                original = stage / ("original" + Path(filename).suffix.lower())
                shutil.copyfile(source, original)
                if file_hash(original) != content_hash:
                    raise ValueError("source changed during upload")
                if paper is None:
                    paper, corpus = self.parser.parse(original, temp)
                key = "versions/" + version_id + "-" + uuid.uuid4().hex[:12]
                version, sections, blocks, assets = self.prepare(
                    Path(paper), Path(corpus), original, filename, stage,
                    workspace, doc_id, version_id, content_hash, key, table_profile=table_profile,
                )
                final = contained(self.store.root, key)
                final.parent.mkdir(exist_ok=True)
                os.rename(stage, final)
                try:
                    self.store.publish(version, sections, blocks, assets)
                except Exception:
                    shutil.rmtree(final)
                    raise
                return version

    def prepare(self, paper, corpus, original, filename, stage, workspace, doc_id, version_id, content_hash, key,
                *, table_profile=False):
        meta = read_json(paper / "document.json", {})
        quality = read_json(paper / "quality.json", {})
        if meta.get("sha256") and meta["sha256"] != content_hash:
            raise ValueError("PaperWeave document does not match the uploaded bytes")
        raw = read_lines(paper / "blocks.jsonl")
        source_count = len(raw)
        unmatched_html = 0
        if original.suffix in {".html", ".htm"}:
            raw, unmatched_html = supplement_html(original, stage, raw)
        if not raw:
            raise ValueError("PaperWeave returned no blocks")
        unmatched_tables = repair_pdf_tables(original, raw) if table_profile else []
        original_ids = [b["block_id"] for b in raw]
        if len(set(original_ids)) != len(raw):
            raise ValueError("PaperWeave returned duplicate block IDs")
        nav = {row["block_id"]: row for row in read_lines(paper / "sections.jsonl")}
        sections, blocks = self.index_blocks(raw, nav, version_id)
        id_map = dict(zip(original_ids, (b["block_id"] for b in blocks)))
        add_relations(blocks, id_map, raw)
        crops, raw_json = native_images(corpus, meta, Path(filename))
        if raw_json:
            shutil.copyfile(raw_json, stage / "mineru_content_list.json")
        assets = self.collect_assets(paper, stage, raw, blocks, crops)
        page_count = original_pages(original, meta, quality)
        issues = self.check_parse(original, meta, quality, source_count, blocks, assets, page_count)
        if unmatched_html:
            issues.append({"type": "html_visible_text_not_matched", "segments": unmatched_html})
        if unmatched_tables:
            issues.append({"type": "pdf_table_structure_unresolved",
                           "block_ids": [id_map[key] for key in unmatched_tables]})
        title = meta.get("title") or filename
        definitions = [b["block_id"] for b in blocks if DEFINITION.search(b["text"])]
        version = {
            "doc_id": doc_id, "workspace_id": workspace, "title": title, "original_filename": filename,
            "version_id": version_id, "content_hash": content_hash, "mime_type": mimetypes.guess_type(filename)[0],
            "status": "ready_partial" if issues else "ready", "total_text_tokens": sum(b["token_count"] for b in blocks),
            "page_count": page_count, "parsed_path": key, "created_at": now(),
            "parser_version": (meta.get("parser") or {}).get("version") or "unknown",
            "tokenizer_version": self.tokenizer.version, "original_path": original.name,
            "block_count": len(blocks), "quality": quality, "issues": issues,
            "global_context": {"title": title, "definition_block_ids": definitions,
                               "purpose_section_ids": [s["section_id"] for s in sections
                                                       if s["title"].casefold() in {"abstract", "摘要", "introduction"}]},
        }
        for normalized in paper.iterdir():
            if normalized.is_file() and normalized.suffix in {".json", ".jsonl", ".md"}:
                input_file = contained(paper, normalized.name)
                shutil.copyfile(input_file, stage / normalized.name)
        if not (stage / "paper.md").exists():
            (stage / "paper.md").write_text("\n\n".join(b["text"] for b in blocks), encoding="utf-8")
        with (stage / "indexed_blocks.jsonl").open("w", encoding="utf-8") as output:
            for block in blocks:
                output.write(encode(block) + "\n")
        (stage / "indexed.md").write_text(
            "\n\n".join(b["text"] for b in blocks if b["text"]), encoding="utf-8")
        write_json(stage / "indexed.json", {"version": version, "sections": sections, "assets": assets})
        return version, sections, blocks, assets

    def index_blocks(self, raw, nav, version_id):
        sections = {}
        blocks = []
        by_path = {}
        heading_numbers = {}
        ids = [f"{version_id}-b{i + 1}" for i in range(len(raw))]
        active = []
        for i, item in enumerate(raw):
            text = item.get("text") or ""
            heading = item.get("heading_level")
            hint = nav.get(item["block_id"], {}).get("section_path") or item.get("section_path") or []
            if heading and text:
                name = " ".join(text.split())
                level = max(1, int(heading))
                numbered = re.match(r"^(\d+(?:\.\d+)*)[.\s]", name)
                number = numbered[1] if numbered else ""
                parent = heading_numbers.get(number.rsplit(".", 1)[0]) if "." in number else None
                if parent:
                    active = [*parent, name]
                elif hint and hint[-1] == name:
                    active = list(hint)
                else:
                    active = [*active[:level - 1], name]
                if number:
                    heading_numbers[number] = tuple(active)
            elif hint and not active:
                active = list(hint)
            path = tuple(active) or ("Document",)
            if heading and path in by_path:
                for old in list(by_path):
                    if old[:len(path)] == path:
                        del by_path[old]
            for depth in range(1, len(path) + 1):
                part = path[:depth]
                if part not in by_path:
                    section_id = f"{version_id}-s{len(sections) + 1}"
                    by_path[part] = section_id
                    sections[section_id] = {
                        "section_id": section_id, "version_id": version_id,
                        "parent_id": by_path.get(part[:-1]), "title": part[-1],
                        "section_path": part, "ordinal": len(sections), "block_range": [i, i], "token_count": 0,
                    }
                sections[by_path[part]]["block_range"][1] = i
            tokens = self.tokenizer.text(text) if text else 0
            for depth in range(1, len(path) + 1):
                sections[by_path[path[:depth]]]["token_count"] += tokens
            page = item.get("page_index")
            blocks.append({
                "block_id": ids[i], "parser_block_id": item["block_id"], "version_id": version_id,
                "section_id": by_path[path], "section_path": path, "ordinal": i, "type": item["type"],
                "page": page + 1 if type(page) is int and page >= 0 else None,
                "bbox": item.get("bbox"), "text": text, "heading_level": heading,
                "prev_id": ids[i - 1] if i else None, "next_id": ids[i + 1] if i + 1 < len(raw) else None,
                "related_block_ids": [], "asset_ids": [], "token_count": tokens, "parser_source": item.get("source"),
            })
        return list(sections.values()), blocks

    def collect_assets(self, paper, stage, raw, blocks, native):
        assets = []
        for item, block in zip(raw, blocks):
            kind = block["type"]
            requires_visual = kind in VISUAL_TYPES or (kind == "table" and not TABLE_ROW.search(block["text"]))
            candidate = native.get((item.get("page_index"), tuple(item.get("bbox") or ())))
            provenance = "mineru_native" if candidate else "paperweave_asset"
            raw_path = item.get("asset_path")
            # Historical docpack bbox renders had an ambiguous coordinate system.
            if candidate is None and raw_path and not raw_path.startswith("assets/figures/"):
                asset_root = stage if (item.get("source") or {}).get("parser") == "paperweave-html-resource" and (stage / raw_path).is_file() else paper
                candidate = contained(asset_root, raw_path)
            if not requires_visual and kind != "table" and not raw_path and candidate is None:
                continue
            asset_id = block["block_id"] + "-asset"
            rel_path = digest = None
            if candidate and candidate.is_file() and candidate.suffix.lower() in ASSET_SUFFIXES:
                rel_path = f"assets/{asset_id}{candidate.suffix.lower()}"
                (stage / "assets").mkdir(exist_ok=True)
                shutil.copyfile(candidate, stage / rel_path)
                digest = file_hash(stage / rel_path)
            elif kind == "table" and TABLE_ROW.search(block["text"]):
                rel_path = f"assets/{asset_id}.html"
                (stage / "assets").mkdir(exist_ok=True)
                (stage / rel_path).write_text(block["text"], encoding="utf-8")
                digest = file_hash(stage / rel_path)
                provenance = "structured_table"
            block["asset_ids"].append(asset_id)
            assets.append({
                "asset_id": asset_id, "version_id": block["version_id"], "block_id": block["block_id"],
                "type": kind, "path": rel_path, "content_hash": digest, "provenance": provenance if rel_path else None,
                "caption_block_id": block.get("caption_block_id") or (block["block_id"] if block["text"] else None),
                "related_block_ids": block["related_block_ids"], "page": block["page"], "bbox": block["bbox"],
                "visual_required": requires_visual, "extraction_status": "ready" if rel_path else "missing",
            })
        return assets

    def check_parse(self, original, meta, quality, source_count, blocks, assets, count):
        issues = []
        short_html = (original.suffix in {".html", ".htm"} and quality.get("reasons") == ["very_low_text"]
                      and any(b["text"] for b in blocks))
        if quality.get("status") not in (None, "accepted") and not short_html:
            issues.append({"type": "parser_quality", "reasons": quality.get("reasons"), "status": quality["status"]})
        if meta.get("block_count") is not None and meta["block_count"] != source_count:
            issues.append({"type": "parser_block_count_mismatch"})
        if count is not None:
            pages = {b["page"] for b in blocks if b["type"] != "page_number" and (b["text"] or b["asset_ids"])}
            missing = sorted(set(range(1, count + 1)) - pages)
            out_of_range = sorted(p for p in pages if p is not None and p > count)
            if missing or out_of_range:
                issues.append({"type": "page_coverage", "empty_or_missing_pages": missing, "out_of_range": out_of_range})
        elif original.suffix == ".doc":
            for block in blocks:
                block["page"] = None
            for asset in assets:
                asset["page"] = None
        pages = [b["page"] for b in blocks if b["page"] is not None]
        if any(a > b for a, b in zip(pages, pages[1:])):
            issues.append({"type": "non_monotonic_page_order"})
        empties = [b["block_id"] for b in blocks if not b["text"] and b["type"] in {"text", "equation", "list"}]
        if empties:
            issues.append({"type": "empty_text_blocks", "block_ids": empties})
        if missing_assets := [a["asset_id"] for a in assets if a["extraction_status"] == "missing"]:
            issues.append({"type": "missing_assets", "asset_ids": missing_assets})
        if unstructured := [b["block_id"] for b in blocks if b["type"] == "table" and not TABLE_ROW.search(b["text"])]:
            issues.append({"type": "unstructured_tables", "block_ids": unstructured})
        return issues
