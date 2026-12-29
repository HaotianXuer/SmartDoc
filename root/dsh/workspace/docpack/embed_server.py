#!/usr/bin/env python3
"""Tiny persistent embedding server so query encoding costs ~10 ms, not ~10 s.

Loading bge-m3 takes several seconds; doing that per question makes hybrid
retrieval unusable interactively. This process loads the model once and
serves two endpoints on localhost:

  POST /embed   {"texts": [...]}            -> {"vectors": [[...], ...]}
  GET  /health                               -> {"ok": true, "dim": 1024}

Deliberately dependency-light (stdlib HTTP + torch/transformers), because the
main vLLM environment must not gain new packages.
"""
from __future__ import annotations

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

_state: dict = {}
_lock = threading.Lock()


def load(model_path: str, device: str):
    import torch
    from transformers import AutoModel, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(model_path)
    model = AutoModel.from_pretrained(model_path, dtype=torch.bfloat16).to(device).eval()
    _state.update(tok=tok, model=model, device=device, torch=torch)


def embed(texts: list[str]) -> list[list[float]]:
    torch = _state["torch"]
    tok, model, device = _state["tok"], _state["model"], _state["device"]
    with _lock, torch.no_grad():
        batch = tok(texts, padding=True, truncation=True, max_length=512,
                    return_tensors="pt").to(device)
        out = model(**batch).last_hidden_state[:, 0]
        out = torch.nn.functional.normalize(out.float(), p=2, dim=-1)
    return out.cpu().numpy().astype(np.float32).tolist()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # keep the log clean
        pass

    def _send(self, code: int, payload: dict):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            dim = int(_state["model"].config.hidden_size) if "model" in _state else 0
            self._send(200, {"ok": "model" in _state, "dim": dim})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/embed":
            self._send(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
            texts = payload["texts"]
            assert isinstance(texts, list) and texts
        except Exception as exc:  # noqa: BLE001 - report, don't crash the server
            self._send(400, {"error": f"bad request: {exc}"})
            return
        self._send(200, {"vectors": embed(texts)})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="/data/zt/models/BAAI_bge-m3")
    ap.add_argument("--device", default="cuda:0")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8010)
    args = ap.parse_args()
    load(args.model, args.device)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"embedding server on http://{args.host}:{args.port} dim={_state['model'].config.hidden_size}",
          flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
