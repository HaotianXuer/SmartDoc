"""Hybrid retrieval over immutable blocks: FTS5 trigram BM25 + literal navigation + optional dense rerank.

The lexical layers are always available (SQLite only).  The dense layer is a
reranker over lexical candidates and activates only when DOCUMENT_EMBED_ENDPOINT
points at an OpenAI-compatible /v1/embeddings service; it never blocks the
pipeline when absent.
"""
from __future__ import annotations

import json
import math
import os
import re
import urllib.request

TOKEN = re.compile(r"[A-Za-z0-9_]+|[一-鿿]+")


def _gram_terms(query):
    """Trigram-friendly terms; CJK runs become overlapping 3-grams."""
    terms = []
    for piece in TOKEN.findall(query):
        if piece.isascii():
            if len(piece) >= 2:
                terms.append(piece)
        elif len(piece) <= 3:
            terms.append(piece)
        else:
            terms.extend(piece[i:i + 3] for i in range(0, len(piece) - 2, 2))
    return list(dict.fromkeys(terms))[:24]


def _match(query):
    terms = _gram_terms(query)
    if not terms:
        return None
    return " OR ".join('"' + term.replace('"', '""') + '"' for term in terms)


def _rrf(rank, k=60):
    return 1.0 / (k + rank)


def _embed(texts):
    endpoint = os.environ.get("DOCUMENT_EMBED_ENDPOINT", "").rstrip("/")
    if not endpoint or not texts:
        return None
    model = os.environ.get("DOCUMENT_EMBED_MODEL", "bge-m3")
    body = json.dumps({"model": model, "input": texts}).encode()
    request = urllib.request.Request(endpoint + "/v1/embeddings", data=body,
                                     headers={"Content-Type": "application/json"})
    key = os.environ.get("DOCUMENT_EMBED_API_KEY")
    if key:
        request.add_header("Authorization", f"Bearer {key}")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.load(response)
        return [item["embedding"] for item in payload["data"]]
    except Exception:
        return None


def _cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def search(store, workspace, version_ids, query, k=12, *, dense=True):
    """Return ranked block references with provenance of each ranking layer."""
    scores = {}
    blocks = {}

    def bump(version_id, block_id, weight, layer):
        key = (version_id, block_id)
        scores[key] = scores.get(key, 0.0) + weight
        blocks.setdefault(key, {"layers": set()})["layers"].add(layer)

    for version_id in version_ids:
        store.version(workspace, version_id)
        store.fts_refresh(version_id)
        match = _match(query)
        if match:
            with store.transaction() as db:
                rows = db.execute(
                    "SELECT block_id, bm25(blocks_fts) AS score FROM blocks_fts "
                    "WHERE version_id=? AND blocks_fts MATCH ? ORDER BY score LIMIT ?",
                    (version_id, match, max(k * 3, 30))).fetchall()
            for rank, row in enumerate(rows):
                bump(version_id, row["block_id"], _rrf(rank), "bm25")
        literal = store.search(workspace, [version_id], query, limit=max(k * 2, 20))
        for rank, block in enumerate(literal):
            bump(version_id, block["block_id"], _rrf(rank), "literal")

    if not scores:
        return []
    ranked = sorted(scores.items(), key=lambda item: -item[1])
    candidate_keys = [key for key, _ in ranked[:max(k * 3, 30)]]
    dense_used = False
    if dense:
        texts = [" ".join(store.block(workspace, key[0], key[1])["text"].split())[:3000]
                 for key in candidate_keys]
        vectors = _embed([query, *texts])
        if vectors:
            query_vec, block_vecs = vectors[0], vectors[1:]
            dense_used = True
            for (version_id, block_id), vector in zip(candidate_keys, block_vecs):
                scores[(version_id, block_id)] = 0.55 * _cosine(query_vec, vector) + \
                    0.45 * scores[(version_id, block_id)] * 60

    out = []
    for (version_id, block_id), score in sorted(scores.items(), key=lambda item: -item[1])[:k]:
        block = store.block(workspace, version_id, block_id)
        out.append({
            "version_id": version_id, "block_id": block_id, "score": round(score, 6),
            "page": block.get("page"), "type": block.get("type"),
            "section_path": block.get("section_path"),
            "layers": sorted(blocks[(version_id, block_id)]["layers"]),
            "text": " ".join(block["text"].split())[:800],
        })
    return {"query": query, "dense_used": dense_used,
            "dense_available": bool(os.environ.get("DOCUMENT_EMBED_ENDPOINT")), "blocks": out}