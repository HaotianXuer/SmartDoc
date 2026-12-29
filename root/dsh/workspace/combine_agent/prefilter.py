"""验证层预过滤：先用零成本检查（逐字引文 / 数字一致性 / 词重叠）分流，
只有“不确定”的句子才进入 MiniCheck 或 NLI，最后只剩极少数交给 LLM 复核。

三个后端都按需懒加载，加载失败会明确返回 unavailable，调用方据此降级。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from .config import MINICHECK_MODEL, MINICHECK_VENDOR, NLI_MODEL
from .navigation import STOPWORDS

NUM_RE = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?![\w.])")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-]*|[㐀-鿿]")


def _content_tokens(text: str) -> list[str]:
    out = []
    for t in WORD_RE.findall(text.lower()):
        if len(t) < 2 and not re.match(r"[㐀-鿿]", t):
            continue
        if t in STOPWORDS:
            continue
        out.append(t)
    return out


def _numbers(text: str) -> list[float]:
    vals = []
    for m in NUM_RE.findall(text):
        try:
            vals.append(float(m))
        except ValueError:
            pass
    return vals


def _num_equal(a: float, b: float) -> bool:
    return abs(a - b) <= max(1e-6, 1e-4 * max(abs(a), abs(b)))


@dataclass
class ScreenResult:
    label: str          # supported | refuted | uncertain
    score: float
    method: str
    reason: str = ""
    sent_to_llm: bool = False

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def lexical_check(claim: str, quote: str) -> ScreenResult:
    c = " ".join(claim.split()).lower()
    q = " ".join(quote.split()).lower()
    if not q:
        return ScreenResult("uncertain", 0.0, "lexical", "empty_source")
    if c and c in q:
        return ScreenResult("supported", 1.0, "lexical", "verbatim_quote")

    claim_nums = _numbers(c)
    quote_nums = _numbers(q)
    missing = [n for n in claim_nums
               if not any(_num_equal(n, m) for m in quote_nums)]
    if missing and "sum" not in c and "difference" not in c and "total" not in c:
        return ScreenResult("refuted", 1.0, "lexical",
                            f"numbers_not_in_source:{missing[:3]}")

    c_toks = _content_tokens(c)
    q_set = set(_content_tokens(q))
    if not c_toks:
        return ScreenResult("uncertain", 0.0, "lexical", "no_content_tokens")
    covered = sum(1 for t in c_toks if t in q_set)
    ratio = covered / len(c_toks)
    # 高词重叠不等于语义支持：反义词/否定同样能高重叠（“increases” vs “reduce”）。
    # 只有逐字出现才零成本判 supported；其余交给 MiniCheck/NLI。
    if ratio >= 0.8:
        return ScreenResult("uncertain", ratio, "lexical", "high_overlap_needs_model")
    if ratio <= 0.34:
        return ScreenResult("uncertain", ratio, "lexical", "low_token_overlap")
    return ScreenResult("uncertain", ratio, "lexical", "partial_token_overlap")


class _MiniCheck:
    def __init__(self, model_path: Path = MINICHECK_MODEL):
        self.status = "not_loaded"
        self.model_path = model_path
        self._tok = None
        self._model = None
        self._torch = None

    def load(self) -> bool:
        if self._model is not None:
            return True
        try:
            import torch
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

            self._tok = AutoTokenizer.from_pretrained(str(self.model_path),
                                                      local_files_only=True)
            self._model = AutoModelForSeq2SeqLM.from_pretrained(
                str(self.model_path), local_files_only=True)
            self._model.eval()
            self._torch = torch
            self.status = "ready"
            return True
        except Exception as exc:
            self.status = f"unavailable: {type(exc).__name__}: {exc}"
            return False

    def score(self, pairs: Sequence[tuple[str, str]], batch_size: int = 4) -> list[float]:
        if not self.load():
            return []
        torch = self._torch
        out: list[float] = []
        for i in range(0, len(pairs), batch_size):
            batch = pairs[i:i + batch_size]
            texts = [doc + self._tok.eos_token + claim for doc, claim in batch]
            enc = self._tok(texts, padding=True, truncation=True, max_length=2048,
                            return_tensors="pt")
            dec = torch.zeros((enc["input_ids"].size(0), 1), dtype=torch.long)
            with torch.no_grad():
                logits = self._model(input_ids=enc["input_ids"],
                                     attention_mask=enc["attention_mask"],
                                     decoder_input_ids=dec).logits.squeeze(1)
            probs = torch.nn.functional.softmax(logits[:, torch.tensor([3, 209])], dim=-1)
            out.extend(float(x) for x in probs[:, 1].cpu())
        return out


class _NLI:
    """mDeBERTa-v3-base-mnli-xnli：0=entailment, 1=neutral, 2=contradiction。"""

    def __init__(self, model_path: Path = NLI_MODEL):
        self.status = "not_loaded"
        self.model_path = model_path
        self._tok = None
        self._model = None
        self._torch = None

    def load(self) -> bool:
        if self._model is not None:
            return True
        try:
            import torch
            from transformers import AutoModelForSequenceClassification, AutoTokenizer

            self._tok = AutoTokenizer.from_pretrained(str(self.model_path),
                                                      local_files_only=True)
            self._model = AutoModelForSequenceClassification.from_pretrained(
                str(self.model_path), local_files_only=True)
            self._model.eval()
            self._torch = torch
            self.status = "ready"
            return True
        except Exception as exc:
            self.status = f"unavailable: {type(exc).__name__}: {exc}"
            return False

    def probabilities(self, pairs: Sequence[tuple[str, str]],
                      batch_size: int = 4) -> list[tuple[float, float, float]]:
        if not self.load():
            return []
        torch = self._torch
        out = []
        for i in range(0, len(pairs), batch_size):
            batch = pairs[i:i + batch_size]
            enc = self._tok([p for p in batch], padding=True, truncation=True,
                            max_length=512, return_tensors="pt")
            with torch.no_grad():
                logits = self._model(**enc).logits
            probs = torch.nn.functional.softmax(logits, dim=-1)
            out.extend(tuple(float(x) for x in row) for row in probs)
        return out


_models: dict[str, object] = {}


def get_model(kind: str):
    if kind not in _models:
        _models[kind] = _MiniCheck() if kind == "minicheck" else _NLI()
    return _models[kind]


def model_status(kind: str) -> str:
    m = _models.get(kind)
    return getattr(m, "status", "not_loaded") if m else "not_loaded"


def screen(pairs: Sequence[tuple[str, str]], mode: str = "auto") -> list[ScreenResult]:
    """pairs = [(claim, quote)]。返回与输入等长的分流结果。"""
    results = [lexical_check(c, q) for c, q in pairs]
    todo = [i for i, r in enumerate(results) if r.label == "uncertain"]

    kind = "minicheck" if mode in ("auto", "minicheck") else "nli"
    if mode == "lexical" or not todo:
        for i in todo:
            results[i].sent_to_llm = True
        return results

    model = get_model(kind)
    if kind == "minicheck":
        scores = model.score([pairs[i] for i in todo])
        if scores:
            for i, s in zip(todo, scores):
                r = results[i]
                r.method = "minicheck"
                r.score = s
                if s >= 0.5:
                    r.label, r.reason = "supported", "minicheck_support"
                elif s <= 0.15:
                    r.label, r.reason = "refuted", "minicheck_no_support"
                else:
                    r.reason = "minicheck_uncertain"
    else:
        probs = model.probabilities([pairs[i] for i in todo])
        if probs:
            for i, (ent, neu, con) in zip(todo, probs):
                r = results[i]
                r.method = "nli"
                r.score = ent
                if ent >= 0.5 and ent >= con:
                    r.label, r.reason = "supported", "nli_entailment"
                elif con >= 0.7:
                    r.label, r.reason = "refuted", "nli_contradiction"
                else:
                    r.reason = "nli_neutral"

    for r in results:
        r.sent_to_llm = r.label == "uncertain"
    return results


def stats(results: Sequence[ScreenResult]) -> dict:
    out = {"total": len(results), "supported": 0, "refuted": 0, "uncertain": 0,
           "sent_to_llm": 0, "minicheck": 0, "nli": 0, "lexical": 0}
    for r in results:
        out[r.label] = out.get(r.label, 0) + 1
        out[r.method] = out.get(r.method, 0) + 1
        if r.sent_to_llm:
            out["sent_to_llm"] += 1
    out["llm_review_reduction"] = round(1 - out["sent_to_llm"] / max(1, len(results)), 3)
    return out