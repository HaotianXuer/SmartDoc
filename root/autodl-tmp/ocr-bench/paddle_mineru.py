#!/usr/bin/env python
"""MinerU 3.x-compatible CLI backed by PaddleOCR-VL 1.8 (+vLLM server).

PaperWeave only needs a `mineru`-shaped output tree, so this shim lets it run
PaddleOCR-VL instead:

    <out>/<stem>/auto/
        <stem>.md                    markdown, image refs rewritten
        <stem>_content_list.json     v1 block list for PaperWeave
        images/                      figure/chart crops
        <stem>_origin.pdf            byte-identical copy of the input PDF
        paddle_meta.json             backend/DPI/timing provenance

The CLI accepts the MinerU 3.x flags PaperWeave passes (`-p/-o/-b/-m`) and
`--version` prints a 3.4.5-compatible version so PaperWeave accepts it.

Environment:
  PADDLE_MINERU_VL_BACKEND   vllm-server (default) | local
  PADDLE_MINERU_SERVER_URL   default http://127.0.0.1:8017/v1
  PADDLE_MINERU_DEVICE       paddle device, default gpu:0 (pick the card with
                             CUDA_VISIBLE_DEVICES; the wrapper defaults to 1)
  PADDLE_MINERU_DPI          PDF render DPI, default 200
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

os.environ.setdefault("PADDLE_PDX_MODEL_SOURCE", "bos")

VERSION = "3.4.5-paddleocr-vl-1.8"
HERE = Path(__file__).resolve().parent

TITLE_LABELS = {"doc_title", "paragraph_title"}
TEXT_LABELS = {
    "text",
    "reference_content",
    "footnote",
    "aside_text",
    "algorithm",
    "vision_footnote",
    "formula_number",
}
IMAGE_LABELS = {"image", "chart", "header_image"}
IMAGE_NAME_RE = re.compile(
    r"img_in_(?P<label>[a-z_]+)_box_(?P<x0>\d+)_(?P<y0>\d+)_(?P<x1>\d+)_(?P<y1>\d+)\.(?P<ext>jpe?g|png)$"
)


def parse_args(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        prog="mineru",
        description=(
            "MinerU 3.x-compatible batch parser backed by PaddleOCR-VL. "
            "Usage: mineru -p, --path INPUT -o OUTPUT [-b BACKEND] [-m METHOD]"
        ),
    )
    ap.add_argument("-p", "--path", required=True, help="Input PDF or a directory of PDFs.")
    ap.add_argument("-o", "--output", required=True, help="Output directory (one subdir per document).")
    ap.add_argument("-b", "--backend", default="pipeline", help="Accepted for compatibility; ignored.")
    ap.add_argument("-m", "--method", default="auto", help="Accepted for compatibility; ignored.")
    ap.add_argument("--version", action="version", version=VERSION)
    return ap.parse_args(argv)


def collect_inputs(path: Path) -> tuple[list[Path], list[Path]]:
    if path.is_file():
        files = [path]
    elif path.is_dir():
        files = sorted(p for p in path.iterdir() if p.is_file())
    else:
        raise SystemExit(f"input path does not exist: {path}")
    pdfs, skipped = [], []
    for f in files:
        if f.suffix.lower() == ".pdf" and f.resolve().is_file():
            pdfs.append(f)
        else:
            skipped.append(f)
    return pdfs, skipped


def check_server(url: str) -> None:
    if not url:
        return
    probe = url.rstrip("/") + "/models"
    deadline = time.time() + 10
    last = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(probe, timeout=3) as resp:
                if resp.status == 200:
                    return
        except Exception as exc:  # noqa: BLE001 - surface the last error
            last = exc
            time.sleep(0.5)
    raise SystemExit(
        f"PaddleOCR-VL vLLM server not reachable at {url} ({last}). "
        "Start it with: bash ocr-bench/serve_vllm.sh 8017 1"
    )


def build_pipeline(device: str, backend: str, server_url: str):
    import paddle_patch

    paddle_patch.install(verbose=False)
    from paddleocr import PaddleOCRVL

    layout_dir = os.environ.get(
        "PADDLE_MINERU_LAYOUT_DIR", "/home/user/.paddlex/official_models/PP-DocLayoutV4"
    )
    model_dir = os.environ.get(
        "PADDLE_MINERU_MODEL_DIR", str(HERE / "models" / "PaddleOCR-VL-1.8")
    )
    kwargs = dict(
        pipeline_version="v1.8",
        device=device,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_chart_recognition=False,
        use_seal_recognition=False,
    )
    if Path(layout_dir).is_dir():
        kwargs["layout_detection_model_dir"] = layout_dir
    if backend == "vllm-server":
        kwargs["vl_rec_backend"] = "vllm-server"
        kwargs["vl_rec_server_url"] = server_url
    elif Path(model_dir).is_dir():
        kwargs["vl_rec_model_dir"] = model_dir
    return PaddleOCRVL(**kwargs)


def render_pdf(pdf: Path, dst: Path, dpi: int) -> list[Path]:
    import pymupdf

    doc = pymupdf.open(pdf)
    dst.mkdir(parents=True, exist_ok=True)
    pages = []
    for i, page in enumerate(doc):
        png = dst / f"p{i + 1:03d}.png"
        page.get_pixmap(dpi=dpi).save(png)
        pages.append(png)
    return pages


NUMBERING_RE = re.compile(r"^\s*(\d+(?:\.\d+)*)")


def title_level(label: str, content: str) -> int:
    """MinerU-style heading levels: title=1, top-level sections=2, then nesting.

    PaddleX's own markdown shifts every level by one when a doc_title exists
    (sections become ### and PaperWeave would nest them under "Abstract"), so
    the level is derived from the section numbering instead.
    """
    if label == "doc_title":
        return 1
    m = NUMBERING_RE.match(content or "")
    if m:
        return 2 + m.group(1).count(".")
    return 2


def map_images(pagedir: Path) -> dict[tuple[str, tuple[int, int, int, int]], str]:
    """Index saved Paddle images by (label, bbox) from their filenames."""
    index = {}
    imgs = pagedir / "imgs"
    if not imgs.is_dir():
        return index
    for f in imgs.iterdir():
        m = IMAGE_NAME_RE.search(f.name)
        if not m:
            continue
        bbox = tuple(int(m.group(k)) for k in ("x0", "y0", "x1", "y1"))
        index[(m.group("label"), bbox)] = f.name
    return index


def convert_page(block: dict, page_idx: int, img_lookup, crop_fallback) -> dict:
    label = block.get("block_label") or "text"
    content = (block.get("block_content") or "").strip()
    bbox = [int(v) for v in block.get("block_bbox") or []]
    out: dict = {}
    if label in TITLE_LABELS:
        out.update(type="text", text=content, text_level=title_level(label, content))
    elif label in IMAGE_LABELS:
        name = img_lookup(label, tuple(bbox))
        if name is None:
            name = crop_fallback(label, bbox)
        out.update(type="image", img_path=f"images/{name}" if name else None)
        if content:
            out["text"] = content
    elif label == "table":
        out.update(type="table", table_body=content)
        name = crop_fallback(label, bbox)
        if name:
            out["img_path"] = f"images/{name}"
    elif label in {"display_formula", "inline_formula"}:
        out.update(type="equation", text=content)
    elif label == "number":
        out.update(type="page_number", text=content)
    elif label == "header":
        out.update(type="header", text=content)
    elif label == "footer":
        out.update(type="page_footer", text=content)
    else:
        out.update(type="text", text=content)
    out["bbox"] = bbox
    out["page_idx"] = page_idx
    return out


def parse_document(pipe, pdf: Path, out_root: Path, dpi: int, backend: str, server_url: str) -> dict:
    stem = pdf.stem
    auto = out_root / stem / "auto"
    auto.mkdir(parents=True, exist_ok=True)
    images_out = auto / "images"
    images_out.mkdir(exist_ok=True)

    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="paddle-mineru-") as tmp:
        pages = render_pdf(pdf, Path(tmp) / "pages", dpi)
        content_blocks: list[dict] = []
        md_parts: list[str] = []
        from PIL import Image

        for page_idx, png in enumerate(pages):
            pagedir = Path(tmp) / f"p{page_idx + 1:03d}"
            pagedir.mkdir()
            results = None
            last_err = None
            for _attempt in (0, 1):
                try:
                    results = pipe.predict(str(png))
                    results = list(results) if not isinstance(results, list) else results
                    break
                except Exception as exc:  # noqa: BLE001 - upstream is flaky
                    last_err = exc
            if results is None:
                raise RuntimeError(f"{pdf.name} page {page_idx + 1}: {last_err}")
            if len(results) != 1:
                raise RuntimeError(f"{pdf.name} page {page_idx + 1}: expected 1 result, got {len(results)}")
            res = results[0]
            res.save_to_markdown(str(pagedir / "doc.md"))
            md_text = (pagedir / "doc.md").read_text(encoding="utf-8", errors="ignore")
            blocks = (res.json.get("res") or {}).get("parsing_res_list") or []

            # Rename saved images with a page prefix and rewrite markdown refs.
            name_map = {}
            imgs = pagedir / "imgs"
            if imgs.is_dir():
                for f in sorted(imgs.iterdir()):
                    new_name = f"p{page_idx + 1:03d}_{f.name}"
                    shutil.copy2(f, images_out / new_name)
                    name_map[f.name] = new_name
                    md_text = md_text.replace(f"imgs/{f.name}", f"images/{new_name}")
            md_parts.append(md_text)

            saved_index = map_images(pagedir)

            def img_lookup(label: str, bbox: tuple[int, int, int, int]) -> str | None:
                name = saved_index.get((label, bbox)) or saved_index.get(("image", bbox)) or saved_index.get(("chart", bbox))
                if name and name in name_map:
                    return name_map[name]
                return None

            page_img = Image.open(png)

            def crop_fallback(label: str, bbox: list[int]) -> str | None:
                if len(bbox) != 4:
                    return None
                x0, y0, x1, y1 = [max(0, int(v)) for v in bbox]
                if x1 <= x0 or y1 <= y0:
                    return None
                name = f"p{page_idx + 1:03d}_crop_{x0}_{y0}_{x1}_{y1}.png"
                page_img.crop((x0, y0, min(x1, page_img.width), min(y1, page_img.height))).save(images_out / name)
                return name

            for idx, block in enumerate(blocks):
                converted = convert_page(block, page_idx, img_lookup, crop_fallback)
                if not (
                    converted.get("text")
                    or converted.get("img_path")
                    or converted.get("table_body")
                ):
                    continue
                content_blocks.append(converted)

    md = "\n\n".join(md_parts).strip() + "\n"
    (auto / f"{stem}.md").write_text(md, encoding="utf-8")
    (auto / f"{stem}_content_list.json").write_text(
        json.dumps(content_blocks, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    shutil.copy2(pdf.resolve(), auto / f"{stem}_origin.pdf")
    elapsed = time.perf_counter() - t0
    meta = {
        "parser": "paddleocr-vl-1.8",
        "shim_version": VERSION,
        "vl_backend": backend,
        "server_url": server_url,
        "dpi": dpi,
        "pages": len(md_parts),
        "blocks": len(content_blocks),
        "seconds": round(elapsed, 3),
        "sec_per_page": round(elapsed / max(len(md_parts), 1), 3),
        "image_files": len(list(images_out.iterdir())),
    }
    (auto / "paddle_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"event": "parsed", "document": stem, **meta}, ensure_ascii=False), flush=True)
    return meta


def run_office_fallback(skipped: list[Path], base_dir: Path, out_root: Path, backend: str, method: str) -> int:
    """Hand DOCX/PPTX/XLSX to a real MinerU 3.x binary, if configured.

    PaddleOCR-VL only parses PDFs/images; PaperWeave's office inputs still need
    MinerU. Set PADDLE_MINERU_OFFICE_MINERU to a MinerU 3.x executable.
    """
    fallback = os.environ.get("PADDLE_MINERU_OFFICE_MINERU", "")
    if not fallback or not Path(fallback).is_file():
        for f in skipped:
            print(json.dumps({"event": "skipped", "file": str(f),
                              "reason": "not a PDF and PADDLE_MINERU_OFFICE_MINERU is unset"},
                             ensure_ascii=False), flush=True)
        return 0
    if Path(fallback).resolve() == Path(__file__).resolve():
        raise SystemExit("PADDLE_MINERU_OFFICE_MINERU must point at a real MinerU, not this shim")
    import subprocess

    with tempfile.TemporaryDirectory(prefix="paddle-mineru-office-") as tmp:
        staging = Path(tmp)
        for f in skipped:
            (staging / f.name).symlink_to(f.resolve())
        print(json.dumps({"event": "office_fallback", "mineru": fallback,
                          "files": [f.name for f in skipped]}), flush=True)
        proc = subprocess.run([fallback, "-p", str(staging), "-o", str(out_root),
                               "-b", backend, "-m", method])
    return proc.returncode


def main(argv: list[str]) -> int:
    if len(argv) == 1 and argv[0] in {"-V", "--version"}:
        print(VERSION)
        return 0
    args = parse_args(argv)
    in_path = Path(args.path).expanduser()
    out_root = Path(args.output).expanduser()
    out_root.mkdir(parents=True, exist_ok=True)

    backend = os.environ.get("PADDLE_MINERU_VL_BACKEND", "vllm-server")
    server_url = os.environ.get("PADDLE_MINERU_SERVER_URL", "http://127.0.0.1:8017/v1")
    device = os.environ.get("PADDLE_MINERU_DEVICE", "gpu:0")
    dpi = int(os.environ.get("PADDLE_MINERU_DPI", "200"))

    pdfs, skipped = collect_inputs(in_path)
    if skipped:
        office_rc = run_office_fallback(skipped, in_path, out_root, args.backend, args.method)
    else:
        office_rc = 0
    if not pdfs:
        print(json.dumps({"event": "no_pdf_input", "path": str(in_path)}), flush=True)
        return 1 if office_rc else 0

    if backend == "vllm-server":
        check_server(server_url)
    # PaddleX's OpenAI client logs one INFO line per block request.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("openai").setLevel(logging.WARNING)
    pipe = build_pipeline(device, backend, server_url)
    print(json.dumps({"event": "pipeline_ready", "backend": backend, "device": device}), flush=True)

    failed = 0
    for pdf in pdfs:
        try:
            parse_document(pipe, pdf, out_root, dpi, backend, server_url)
        except Exception as exc:  # noqa: BLE001 - report and continue with other docs
            failed += 1
            print(json.dumps({"event": "error", "document": pdf.name, "error": str(exc)[:400]}, ensure_ascii=False), flush=True)
    if office_rc:
        failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
