#!/usr/bin/env python3
"""Hybrid retrieval for Chinese questions over English papers.

Why this exists: BM25 matches literal tokens, so a question like
"MOT20 上各 tracker 的数值" finds nothing when the table rows are named
"IoU / Mahalanobis" instead of any tracker. A bilingual embedding model
(bge-m3) matches meaning across languages instead of tokens.

Three stages, each independently switchable so an A/B never needs a rerun
of the others:

1. query expansion -- a small bilingual glossary turns Chinese domain words
   into the English terms the papers actually use (轨迹 -> tracker/tracking).
2. BM25 -- unchanged lexical search over the existing FTS5 index.
3. dense -- bge-m3 embeddings, L2-normalised, cached to disk per document set.

Scores are fused with reciprocal-rank fusion, which needs no calibration
between two incomparable score scales.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np

DEFAULT_EMBEDDER = Path("/data/zt/models/BAAI_bge-m3")
CACHE_NAME = "dense.npz"

# Domain glossary. Not a general translator: only terms that appear in
# MOT / tracking papers, chosen so the English side is what a paper would
# actually print. Values are OR-ed into the BM25 query and added to the
# dense query text.
GLOSSARY: dict[str, tuple[str, ...]] = {
    "轨迹": ("track", "tracker", "tracking", "trajectory"),
    "跟踪": ("tracking", "tracker", "track"),
    "追踪": ("tracking", "tracker", "track"),
    "多目标": ("multi-object", "multi-object tracking", "MOT"),
    "数据集": ("dataset", "benchmark"),
    "基准": ("benchmark", "baseline"),
    "指标": ("metric", "HOTA", "MOTA", "IDF1"),
    "精度": ("accuracy", "HOTA", "MOTA"),
    "准确率": ("accuracy", "HOTA"),
    "消融": ("ablation",),
    "基线": ("baseline",),
    "方法": ("method", "approach"),
    "模型": ("model",),
    "实验": ("experiment", "evaluation"),
    "结果": ("result",),
    "提升": ("improve", "improvement", "gain"),
    "下降": ("decrease", "degradation"),
    "速度": ("speed", "FPS", "faster"),
    "检测": ("detection", "detector"),
    "关联": ("association", "associate"),
    "匹配": ("matching", "match"),
    "遮挡": ("occlusion", "occluded"),
    "卡尔曼": ("Kalman", "filter"),
    "表": ("table",),
    "图": ("figure", "fig"),
    "公式": ("equation",),
    "参考文献": ("reference", "bibliography"),
    "结论": ("conclusion",),
    "局限": ("limitation",),
    "初始化": ("initialization", "initialisation"),
    "外观": ("appearance", "feature"),
    "特征": ("feature",),
    "置信度": ("confidence",),
    "阈值": ("threshold",),
    "跨域": ("cross-domain",),
    "指代": ("referring",),
    "视频": ("video", "sequence"),
    "帧": ("frame",),
    "训练": ("training",),
    "验证": ("validation", "val"),
    "测试": ("test",),
    "参数量": ("parameters", "params"),
}

CJK_RE = re.compile(r"[\u4e00-\u9fff]+")

# Words too generic to help a lexical query: they appear on nearly every page,
# so expanding to them buries the specific terms the question did contain.
GENERIC_TERMS = {"table", "figure", "fig", "equation", "reference", "conclusion",
                 "method", "model", "result", "experiment", "evaluation", "dataset",
                 "benchmark", "video", "frame", "training", "validation", "test"}


def expand_query(question: str) -> tuple[list[str], str]:
    """Return (extra English terms, dense query text).

    The dense query keeps generic terms: in "how many videos" the word *video*
    is the discriminating signal, and a bilingual model uses it well. Generic
    terms are dropped only from the BM25 expansion (see ``_keywords_en``), where
    an OR-query of fifty common nouns buries the one term that mattered.
    """
    found: list[str] = []
    for zh, en in GLOSSARY.items():
        if zh in question:
            found.extend(en)
    latin = re.findall(r"[A-Za-z][A-Za-z0-9.\-]+|\d+(?:\.\d+)?", question)
    # Keep the original Chinese: bge-m3 is cross-lingual, and dropping it
    # throws away word order and particles that still carry intent.
    english = " ".join(dict.fromkeys(found + latin))
    return list(dict.fromkeys(found)), (f"{question} {english}".strip())


def _clean_for_embedding(text: str) -> str:
    """Turn a block into text whose *meaning* survives, not its markup.

    Raw table HTML embeds as "<table><tr><td>" noise: every table looks alike.
    Flatten cells and keep the caption, headers and row labels instead.
    """
    if "<table" in text.lower():
        from docpack import table_caption, table_to_rows
        caption = table_caption(text)
        header, body = table_to_rows(text)
        parts = [caption, " | ".join(h for h in header if h)]
        for row in body[:12]:
            label = row[0].strip() if row else ""
            if label:
                parts.append(label)
        return re.sub(r"\s+", " ", " ".join(p for p in parts if p)).strip()[:1200]
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


@dataclass
class DenseIndex:
    ids: list[str]
    vectors: np.ndarray  # (n, d), L2-normalised
    model_path: Path = DEFAULT_EMBEDDER
    # Digest of the exact (id, text) pairs that were encoded. A block count is
    # not enough: appending a vision description to an existing figure block
    # changes what its vector should be yet leaves the count unchanged, so the
    # stale index was silently reused and figure content stayed unsearchable.
    fingerprint: str = ""

    @staticmethod
    def fingerprint_of(items: Sequence[tuple[str, str]]) -> str:
        digest = hashlib.sha1()
        for block_id, text in items:
            digest.update(block_id.encode())
            digest.update(b"\x00")
            digest.update(text.encode())
            digest.update(b"\x01")
        return digest.hexdigest()

    @classmethod
    def build(cls, items: Sequence[tuple[str, str]], model_path: Path = DEFAULT_EMBEDDER,
              batch_size: int = 16, device: str | None = None) -> "DenseIndex":
        """Encode the corpus. Prefers the resident server; else loads in-process."""
        ids = [i for i, _ in items]
        texts = [t for _, t in items]
        fingerprint = cls.fingerprint_of(items)
        try:
            vecs = embed_texts(texts)
            return cls(ids=ids, vectors=vecs, model_path=model_path,
                       fingerprint=fingerprint)
        except RuntimeError:
            pass
        import torch
        from transformers import AutoModel, AutoTokenizer

        tokenizer = AutoTokenizer.from_pretrained(str(model_path))
        model = AutoModel.from_pretrained(str(model_path), dtype=torch.bfloat16)
        if device is None:
            device = "cuda" if torch.cuda.is_available() else "cpu"
        model = model.to(device).eval()

        ids = [i for i, _ in items]
        vecs: list[np.ndarray] = []
        with torch.no_grad():
            for start in range(0, len(items), batch_size):
                chunk = [t for _, t in items[start:start + batch_size]]
                batch = tokenizer(chunk, padding=True, truncation=True,
                                  max_length=512, return_tensors="pt").to(device)
                out = model(**batch).last_hidden_state[:, 0]
                out = torch.nn.functional.normalize(out.float(), p=2, dim=-1)
                vecs.append(out.cpu().numpy().astype(np.float32))
        return cls(ids=ids, vectors=np.vstack(vecs) if vecs else np.zeros((0, 1), np.float32),
                   model_path=model_path, fingerprint=fingerprint)

    def save(self, path: Path) -> None:
        np.savez_compressed(path, ids=np.array(self.ids, dtype=object),
                            vectors=self.vectors,
                            fingerprint=np.array([self.fingerprint], dtype=object))

    @classmethod
    def load(cls, path: Path, model_path: Path = DEFAULT_EMBEDDER) -> "DenseIndex":
        data = np.load(path, allow_pickle=True)
        raw = (data["fingerprint"] if "fingerprint" in data.files
               else np.array([""], dtype=object))
        return cls(ids=[str(x) for x in data["ids"]], vectors=data["vectors"],
                   model_path=model_path, fingerprint=str(raw[0]))

    def search(self, query: str, k: int = 40) -> dict[str, float]:
        """Encode one query via the resident server, then dot-product the cache."""
        q = embed_texts([query])[0]
        scores = self.vectors @ q
        order = np.argsort(-scores)[:k]
        return {self.ids[i]: float(scores[i]) for i in order}


EMBED_URL = "http://127.0.0.1:8010/embed"


def embed_texts(texts: Sequence[str], url: str = EMBED_URL) -> np.ndarray:
    """Encode texts through the resident server (falls back to in-process load)."""
    import urllib.request

    req = urllib.request.Request(
        url,
        data=json.dumps({"texts": list(texts)}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            payload = json.load(resp)
        return np.asarray(payload["vectors"], dtype=np.float32)
    except Exception as exc:  # noqa: BLE001 - fall back rather than fail a pack
        raise RuntimeError(
            f"embedding server unavailable at {url} ({exc}). "
            "Start it with: CUDA_VISIBLE_DEVICES=3 python embed_server.py --port 8010"
        ) from exc


def rrf_fuse(rankings: Iterable[dict[str, float]], k: int = 60,
             limit: int = 40, weights: Sequence[float] | None = None) -> dict[str, float]:
    """Reciprocal-rank fusion; robust to incomparable score scales.

    ``weights`` lets a caller trust one ranking more. A Chinese question that had
    to be rewritten through a local model already carries literal English terms,
    so lexical hits on those terms are more trustworthy than a fuzzy dense
    neighbour; unweighted fusion let the dense side pull gold blocks out of the
    top 40.
    """
    fused: dict[str, float] = {}
    rankings = list(rankings)
    if weights is None:
        weights = [1.0] * len(rankings)
    assert len(weights) == len(rankings)
    for ranking, weight in zip(rankings, weights):
        for rank, (bid, _score) in enumerate(
            sorted(ranking.items(), key=lambda kv: kv[1], reverse=True)
        ):
            fused[bid] = fused.get(bid, 0.0) + weight / (k + rank + 1)
    return dict(sorted(fused.items(), key=lambda kv: kv[1], reverse=True)[:limit])


def cache_path(corpus: Path) -> Path:
    return corpus / "indexes" / CACHE_NAME


def ensure_dense_index(corpus: Path, blocks: Sequence, force: bool = False,
                       model_path: Path = DEFAULT_EMBEDDER) -> DenseIndex:
    """Build or reuse the dense index; invalidated when the encoded text changes."""
    items = []
    for b in blocks:
        if not b.text.strip():
            continue
        body = _clean_for_embedding(b.text)
        # Keep the caption/headers for tables: they carry dataset and metric names.
        items.append((b.block_id, f"{b.title} {b.section} {body}"[:4000]))
    fingerprint = DenseIndex.fingerprint_of(items)
    path = cache_path(corpus)
    if not force and path.exists():
        idx = DenseIndex.load(path, model_path)
        # "" means the cache predates fingerprints and must be rebuilt once.
        if idx.fingerprint == fingerprint:
            return idx
    idx = DenseIndex.build(items, model_path=model_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    idx.save(path)
    return idx


def _keywords_en(terms: Sequence[str]) -> list[str]:
    """Split glossary phrases into BM25-usable tokens."""
    out: list[str] = []
    for t in terms:
        if t.lower() in GENERIC_TERMS:
            continue
        out.extend(re.findall(r"[A-Za-z][A-Za-z0-9.\-]+", t))
    return list(dict.fromkeys(out))
