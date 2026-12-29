#!/usr/bin/env python3
"""Materialize figure/chart regions as images the model can actually look at.

Why this exists: MinerU keeps a figure's *caption* as text and (on the PDF path)
a separate crop only when the block carries an img_path. Office inputs and most
PDF tables come through with ``asset_path=null``, so every figure block in the
corpus was a caption with no pixels -- vision was never usable.

This module re-crops the region from the original PDF using the block's bbox
(PDB/PDF coordinate space, origin top-left, 72 dpi units), so a figure becomes
a real PNG keyed by block_id and can be attached to a multimodal request.

Usage:
  python figures.py --corpus ../paperweave-trial                 # crop all
  python figures.py --corpus ../paperweave-trial --docs doc_2b54  # one paper
  python figures.py --corpus ... --report out/figures.json
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

DEFAULT_CORPUS = Path("/home/user/agent/DSH/workspace/paperweave-trial")
# Render at 2x so small axis labels survive; wide figures then cost ~1 MP.
ZOOM = 2.0
# Pad the crop a little: MinerU bboxes are tight and clip axis ticks.
PAD = 6.0


def pdf_for(corpus: Path, document: dict) -> Path | None:
    source = document.get("source_path") or ""
    candidate = corpus / source if source else None
    if candidate and candidate.is_file() and candidate.suffix.lower() == ".pdf":
        return candidate
    if candidate and candidate.is_file():
        # Office inputs: MinerU keeps the original package next to the output,
        # and the page->image rendering already exists in its images/ folder.
        return candidate
    return None


def iter_docs(corpus: Path, docs: set[str] | None):
    for paper in sorted((corpus / "papers").glob("doc_*")):
        document = json.loads((paper / "document.json").read_text())
        if docs and document["document_id"] not in docs:
            continue
        yield paper, document


def bbox_in_points(bbox: list[float], page_rect) -> "object":
    """Map a stored block bbox onto the page's point rectangle.

    MinerU's content-list output normalises bboxes to 0-1000 per axis, while
    `_middle.json` uses PDF points. The corpus stores the normalised form, so
    treating it as points put a figure at x=218..895 on a 612-wide page and
    cropped past the right edge. Detect both spaces instead of assuming one.
    """
    x0, y0, x1, y1 = bbox
    if max(x1, y1) > max(page_rect.width, page_rect.height) * 1.05:
        sx, sy = page_rect.width / 1000.0, page_rect.height / 1000.0
        x0, x1 = x0 * sx, x1 * sx
        y0, y1 = y0 * sy, y1 * sy
    return x0, y0, x1, y1


def mineru_asset(block: dict) -> Path | None:
    """MinerU's own crop, when the source JSON kept it.

    The parser writes the tight figure region into its images/ folder at native
    resolution (1020x415 for a two-column figure). That crop is strictly better
    than re-cropping the page ourselves: our bbox re-crop cannot know that a
    figure's real extent exceeds the block box (a diagram whose left column
    starts outside the detected region), so it produced truncated diagrams.
    """
    raw = ((block.get("source") or {}).get("asset_path") or block.get("asset_path") or "")
    return Path(raw) if raw else None


def crop_document(paper: Path, document: dict, corpus: Path, force: bool = False) -> dict:
    import fitz  # PyMuPDF, present in the paperweave venv

    blocks = [json.loads(line) for line in (paper / "blocks.jsonl").read_text().splitlines() if line.strip()]
    targets = [b for b in blocks if b.get("type") in {"image", "chart"} and b.get("bbox")]
    out_dir = paper / "assets" / "figures"
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf = pdf_for(corpus, document)
    report = {"document_id": document["document_id"], "pdf": str(pdf) if pdf else None,
              "candidates": len(targets), "cropped": 0, "skipped": 0, "failed": 0, "figures": []}
    if not pdf or pdf.suffix.lower() != ".pdf":
        report["skipped"] = len(targets)
        report["reason"] = "no_pdf_source"
        return report

    with fitz.open(pdf) as doc:
        for block in targets:
            page_index = block.get("page_index")
            native = block.get("_native_image")
            if native and Path(native).is_file():
                destination = out_dir / f"{block['block_id']}{Path(native).suffix.lower()}"
                if not destination.exists() or force:
                    shutil.copy2(native, destination)
                report["cropped"] += 1
                report["figures"].append({
                    "block_id": block["block_id"], "page": page_index,
                    "caption": (block.get("text") or "").strip()[:200],
                    "path": str(destination.relative_to(paper)), "source": "mineru_native",
                })
                continue
            if page_index is None or page_index >= len(doc):
                report["failed"] += 1
                continue
            destination = out_dir / f"{block['block_id']}.png"
            if destination.exists() and not force:
                report["cropped"] += 1
                report["figures"].append({"block_id": block["block_id"], "page": page_index,
                                          "path": str(destination.relative_to(paper)), "cached": True})
                continue
            page = doc[page_index]
            x0, y0, x1, y1 = bbox_in_points(block["bbox"], page.rect)
            rect = fitz.Rect(x0 - PAD, y0 - PAD, x1 + PAD, y1 + PAD) & page.rect
            if rect.is_empty or rect.width < 24 or rect.height < 24:
                report["failed"] += 1
                continue
            pix = page.get_pixmap(matrix=fitz.Matrix(ZOOM, ZOOM), clip=rect)
            pix.save(destination)
            report["cropped"] += 1
            report["figures"].append({
                "block_id": block["block_id"],
                "page": page_index,
                "caption": (block.get("text") or "").strip()[:200],
                "bbox": [round(v, 1) for v in block["bbox"]],
                "width": pix.width,
                "height": pix.height,
                "path": str(destination.relative_to(paper)),
            })
    return report


def write_index(corpus: Path, reports: list[dict]) -> None:
    """Keep a sidecar so docpack can attach a figure without re-cropping."""
    target = corpus / "indexes" / "figures.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    existing = {}
    if target.exists():
        existing = json.loads(target.read_text())
    for report in reports:
        for figure in report["figures"]:
            existing[figure["block_id"]] = {
                "document_id": report["document_id"],
                "page_index": figure["page"],
                "image": str(Path("papers") / report["document_id"] / figure["path"]),
                "caption": figure.get("caption", ""),
            }
    target.write_text(json.dumps(existing, indent=2, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--docs", nargs="*")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    corpus = args.corpus.resolve()
    reports = []
    for paper, document in iter_docs(corpus, set(args.docs) if args.docs else None):
        reports.append(crop_document(paper, document, corpus, args.force))
    write_index(corpus, reports)
    summary = [{k: r[k] for k in ("document_id", "candidates", "cropped", "skipped", "failed")}
               | ({"reason": r["reason"]} if r.get("reason") else {}) for r in reports]
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(reports, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
