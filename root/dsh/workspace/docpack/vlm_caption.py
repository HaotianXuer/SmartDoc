#!/usr/bin/env python3
"""Describe figure crops with a local vision model, once, into the corpus.

Why this exists: a figure block carries only its caption ("Fig. 1: An overview
structure..." ). Nothing in the text says which components the diagram has, so
any question that needs the *content* of a chart is unanswerable from text
retrieval alone. A one-off pass that turns each crop into a few sentences of
structured description makes those blocks retrievable and quotable.

Design choices:
- local model, offline (no vendor API): Qwen2.5-VL-7B-Instruct on an idle GPU.
- descriptions are cached to papers/<doc>/figure_text.jsonl so re-runs cost
  nothing and the corpus stays reproducible.
- output is injected as *block text prefix*, never replacing the caption: the
  caption is the ground truth for citation, the description is an aid.

Usage:
  python vlm_caption.py --corpus ../paperweave-trial --port 8011
  python vlm_caption.py --corpus ... --model /data/zt/models/Qwen2.5-VL-7B-Instruct
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_CORPUS = Path("/home/user/agent/DSH/workspace/paperweave-trial")
DEFAULT_MODEL = "/data/zt/models/Qwen2.5-VL-7B-Instruct"
DEFAULT_PORT = 8011
VLLM = "/home/user/miniconda3/envs/dev/bin/vllm"

PROMPT = """You are reading a figure from a multi-object tracking paper.
Describe only what the image itself shows, in English, as 3-6 short factual
lines. Cover, when present: the pipeline/components and their arrows, axis
labels and units, legend entries, dataset names, and any numbers printed in the
figure. Do not guess values that are not printed. Do not restate the caption."""


def start_server(model: str, port: int, gpu: str) -> subprocess.Popen:
    cmd = [
        VLLM, "serve", model,
        "--served-model-name", "qwen-vl-local",
        "--host", "127.0.0.1", "--port", str(port),
        "--api-key", "REPLACE_MODEL_KEY",
        "--max-model-len", "8192",
        "--gpu-memory-utilization", "0.55",
        "--limit-mm-per-prompt", json.dumps({"image": 1, "video": 0}),
        "--trust-remote-code",
    ]
    # The engine core re-execs subprocesses (ninja/flashinfer builds) and needs
    # the conda bin directory on PATH; inheriting only the caller's PATH made it
    # fail with "No such file or directory: 'ninja'".
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": gpu,
           "PATH": f"/home/user/miniconda3/envs/dev/bin:{os.environ.get('PATH', '/usr/bin:/bin')}"}
    log = open("/home/user/agent/logs/vlm_caption_server.log", "ab")
    return subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, env=env, start_new_session=True)


def wait_ready(port: int, timeout: float = 600) -> bool:
    import urllib.request
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/models",
                                         headers={"Authorization": "Bearer REPLACE_MODEL_KEY"})
            with urllib.request.urlopen(req, timeout=3) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(3)
    return False


def describe(port: int, image: Path, prompt: str = PROMPT) -> str:
    import base64
    import urllib.request

    data = base64.b64encode(image.read_bytes()).decode()
    suffix = image.suffix.lower().lstrip(".") or "png"
    payload = {
        "model": "qwen-vl-local",
        "temperature": 0.0,
        "max_tokens": 300,
        "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:image/{suffix};base64,{data}"}},
            {"type": "text", "text": prompt},
        ]}],
    }
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer REPLACE_MODEL_KEY"},
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        body = json.load(resp)
    return body["choices"][0]["message"]["content"].strip()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--gpu", default="2")
    ap.add_argument("--docs", nargs="*")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--no-server", action="store_true", help="reuse an already running server")
    args = ap.parse_args()

    corpus = args.corpus.resolve()
    proc = None
    if not args.no_server:
        print(f"starting vision server on GPU{args.gpu} ...", flush=True)
        proc = start_server(args.model, args.port, args.gpu)
    try:
        if not wait_ready(args.port):
            print("vision server did not become ready", file=sys.stderr)
            return
        done = skipped = failed = 0
        for paper in sorted((corpus / "papers").glob("doc_*")):
            document = json.loads((paper / "document.json").read_text())
            if args.docs and document["document_id"] not in set(args.docs):
                continue
            blocks = [json.loads(l) for l in (paper / "blocks.jsonl").read_text().splitlines() if l.strip()]
            cache_path = paper / "figure_text.jsonl"
            cache = {}
            if cache_path.exists() and not args.force:
                for line in cache_path.read_text().splitlines():
                    if line.strip():
                        row = json.loads(line)
                        cache[row["block_id"]] = row
            changed = False
            for block in blocks:
                if block.get("type") not in ("image", "chart") or not block.get("asset_path"):
                    continue
                if block["block_id"] in cache and not args.force:
                    skipped += 1
                    continue
                image = paper / block["asset_path"]
                if not image.is_file():
                    failed += 1
                    continue
                try:
                    text = describe(args.port, image)
                except Exception as exc:  # noqa: BLE001
                    print(f"[fail] {block['block_id']}: {exc}", flush=True)
                    failed += 1
                    continue
                cache[block["block_id"]] = {
                    "block_id": block["block_id"],
                    "document_id": document["document_id"],
                    "page_index": block.get("page_index"),
                    "asset": block["asset_path"],
                    "caption": (block.get("text") or "").strip(),
                    "description": text,
                    "model": args.model,
                }
                done += 1
                changed = True
                print(f"[ok] {document['document_id']} p{block.get('page_index')} "
                      f"{len(text)} chars", flush=True)
            if changed:
                cache_path.write_text(
                    "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in cache.values()))
        print(json.dumps({"described": done, "cached": skipped, "failed": failed}, indent=2))
    finally:
        if proc is not None:
            proc.terminate()


if __name__ == "__main__":
    main()
