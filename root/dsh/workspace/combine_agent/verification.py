"""验证：预过滤决定“哪些句子需要复核”，这里只对剩下的句子做精确检查。

确定性算术语义（difference/sum/ratio/product）不与原文逐字比对，而是先确认
操作数出现在原文里，再用 Decimal 校验结果；这与 document_agent 的
`verify_calculation` 同一口径。
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from .prefilter import ScreenResult

ARITH_RE = re.compile(r"\b(difference|sum|total|ratio|product|average)\b|"
                      r"相差|之差|总和|合计|比例|平均", re.I)
NUM_RE = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?![\w.])")


def _nums(text: str) -> list[Decimal]:
    out = []
    for m in NUM_RE.findall(text):
        try:
            out.append(Decimal(m))
        except InvalidOperation:
            pass
    return out


def arithmetic_check(claim: str, quotes: list[str]) -> tuple[bool | None, str]:
    if not ARITH_RE.search(claim):
        return None, "not_arithmetic"
    nums = _nums(claim)
    if len(nums) < 3:
        return None, "insufficient_numbers"
    src = _nums(" ".join(quotes))
    if not src:
        return None, "no_source_numbers"
    op = ARITH_RE.search(claim).group(1).lower() if ARITH_RE.search(claim).group(1) else "difference"
    # 操作数必须在原文出现
    operands = [n for n in nums if any(abs(n - s) < Decimal("1e-6") for s in src)]
    if len(operands) < 2:
        return None, "operands_not_in_source"
    candidates = set()
    for i, a in enumerate(operands):
        for b in operands[i + 1:]:
            if op in ("sum", "total", "average"):
                candidates.add(a + b)
                if op == "average":
                    candidates.add((a + b) / 2)
            elif op == "ratio":
                if b != 0:
                    candidates.add(a / b)
                    candidates.add(b / a)
            elif op == "product":
                candidates.add(a * b)
            else:
                candidates.add(abs(a - b))
                candidates.add(abs(b - a))
    for n in nums:
        if any(abs(n - c) <= max(Decimal("0.01"), abs(c) * Decimal("0.001"))
               for c in candidates):
            return True, f"{op} verified"
    return False, f"{op} mismatch"


def verify(claim: str, quotes: list[str], screen_result: ScreenResult) -> dict:
    if screen_result.label == "refuted":
        return {"status": "rejected", "method": screen_result.method,
                "reason": screen_result.reason}
    ok, why = arithmetic_check(claim, quotes)
    if ok is True:
        return {"status": "verified", "method": "arithmetic", "reason": why}
    if ok is False:
        return {"status": "rejected", "method": "arithmetic", "reason": why}
    if screen_result.label == "supported":
        return {"status": "verified", "method": screen_result.method,
                "reason": screen_result.reason}
    return {"status": "uncertain", "method": screen_result.method,
            "reason": screen_result.reason}