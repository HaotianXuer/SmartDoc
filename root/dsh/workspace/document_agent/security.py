"""Minimal transport-level hardening for the document service.

Upload sniffing rejects files whose extension and magic bytes disagree, and a
response-header middleware removes MIME sniffing and caching of API payloads.
Authentication and tenant isolation still come from workspace bearer tokens.
"""
from __future__ import annotations

import re

from starlette.middleware.base import BaseHTTPMiddleware

ZIP = {".docx", ".pptx", ".xlsx"}
HTML = re.compile(rb"^\s*(?:<!doctype\s+html|<html|<!--)", re.I)


def identify(head: bytes, filename: str):
    suffix = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    if suffix == ".pdf":
        return "pdf" if head.startswith(b"%PDF-") else None
    if suffix in ZIP:
        return "zip" if head.startswith(b"PK") else None
    if suffix in {".html", ".htm"}:
        return "html" if HTML.search(head[:64]) else None
    return "other"


class Headers(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith("/workspaces/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


def install_headers(app):
    app.add_middleware(Headers)