#!/usr/bin/env python3
"""Build a scan-like PDF (image-only, no text layer) from a text PDF page.

Why this exists: OCR was the one claim we could not make honestly, because no
scanned document was on hand. Rasterising a known page and re-embedding it as
an image produces exactly the failure mode OCR has to survive -- zero extractable
characters -- while keeping a ground truth to grade against.

Run inside the paperweave venv (it owns PyMuPDF):
  /tmp/paperweave-trial.*/venv/bin/python tools/make_scan_probe.py \
      --pdf ../paperweave-trial/pdfs/Observation-Centric_SORT_*.pdf \
      --page 6 --out /tmp/scan_probe/scan.pdf
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pymupdf


def build(pdf: Path, page_index: int, out: Path, dpi: int = 200) -> dict:
    source = pymupdf.open(pdf)
    page = source[page_index]
    image = page.get_pixmap(dpi=dpi).tobytes("png")
    scanned = pymupdf.open()
    target = scanned.new_page(width=page.rect.width, height=page.rect.height)
    target.insert_image(target.rect, stream=image)
    out.parent.mkdir(parents=True, exist_ok=True)
    scanned.save(out)
    chars = sum(len(scanned[i].get_text()) for i in range(len(scanned)))
    return {"pdf": str(out), "page": page_index, "text_layer_chars": chars,
            "bytes": out.stat().st_size}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", type=Path, required=True)
    ap.add_argument("--page", type=int, required=True, help="0-based page index")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--dpi", type=int, default=200)
    args = ap.parse_args()
    print(build(args.pdf, args.page, args.out, args.dpi))


if __name__ == "__main__":
    main()
