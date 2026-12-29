#!/usr/bin/env python3
"""Fan-out / fan-in question answering, one subagent per document.

The problem this addresses is not only capacity, it is contamination. Putting
three papers in one prompt makes the model answer a per-paper question with a
number from whichever paper it read last: the same `Table 1` exists in all
three, `HOTA` columns are visually identical, and nothing in the context marks
which row belongs to which paper. The model has no reason to prefer the right
one.

A subagent sees exactly one paper - its pack, its question, nothing else - so a
number it returns cannot have come from a sibling document. That isolation is
the property being bought, and it is testable: give a subagent an answer that
only its own paper supports and a sibling paper that contradicts it, and check
that its answer cites its own paper.

Roles:

  extract   per document: "what does *this* paper say about X" -> a short
            structured answer plus the block citations it used.
  adjudicate  no document at all: receives only the sub-answers (few hundred
            tokens, no paper text) and produces the comparison. The judge
            cannot re-read a table, so it cannot subtly substitute a number;
            if the sub-answers disagree it must say so rather than pick.

Budget accounting is the point of `run`: the parent context never holds more
than `budget` tokens of evidence for any one paper, and the judge never holds
more than the sub-answers. Total tokens spent still grows linearly, but peak
context does not - that is what makes "compare 30 papers" possible at all.

Isolation check (`--probe`): each paper is given a question whose correct answer
appears only in its own text, while a sibling paper prints a similar-looking
wrong value. A contaminated pipeline returns the sibling's value.
"""
from __future__ import annotations

import argparse
import concurrent.futures as futures
import json
import re
import sys
import time
from decimal import Decimal, ROUND_HALF_UP
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docindex  # noqa: E402
import docpack  # noqa: E402

DEFAULT_CORPUS = Path("/home/user/agent/DSH/workspace/paperweave-trial")
URL = "http://127.0.0.1:8006/v1/chat/completions"
KEY = "REPLACE_MODEL_KEY"
MODEL = "Qwen3.5-35B-A3B-INT8"

EXTRACT_PROMPT = """以下是论文《{title}》的证据片段。只依据这些片段回答，不要使用你
对这篇论文的其他记忆，也不要推测其他论文的内容。

要求：
- 先给结论。数值题必须写成“对象 | 数据集/表 | 列名 = 数值”的一行，
  例如“CrowdTrack | MOT17 | HOTA = 60.3”。只写一个数值会让汇总方无法判断
  它属于哪一行、哪一列、哪个数据集（实测：分片只回“60.3 [blk_...]”，汇总
  方据此判定该篇“未包含”，整题判错）。
- 每条结论后面用方括号给出证据块编号，例如 [blk_xxx]。
- 片段里没有的内容，写"片段未包含"，不要补全。
- 如果问题是跨论文比较（"六篇里最高""哪篇论文…"），你只负责本论文：
  照本论文的证据回答本论文的数值与对象即可，由汇总方负责跨篇比较。
  不要因为看不到其他论文就回答"片段未包含"（实测：这样会让一篇其实
  印着最高值的论文被判为未覆盖，整题判错）。
- 如果问题要的是差值、比值或倍数，必须同时写出参与计算的每个数值及其证据块，
  再给结果；只给结果会被判为无法复核（实测：只回 "2.0" 时汇总方无法判断
  这个差值是哪两个数相减，整题判错）。

证据片段：
{pack}

问题：{question}

请回答："""

JUDGE_PROMPT = """下面是若干篇论文各自对同一问题的独立回答。每篇只看到了自己的论文，
因此各回答之间不会互相污染。

{answers}

问题：{question}

要求：
1. 综合回答，明确指出每个结论出自哪篇论文（用文档编号）。
2. 如果两篇论文的数值不同，并列给出并说明各自条件，不要取平均、不要擅自选择。
3. 如果某篇回答是"片段未包含"，直接说明该篇未覆盖此点。
4. 不要引入上面回答里没有的数字。

请回答："""


@dataclass
class SubAnswer:
    document_id: str
    title: str
    answer: str
    tokens: int
    seconds: float
    cites: list[str] = field(default_factory=list)
    usage: dict = field(default_factory=dict)


@dataclass
class RunResult:
    question: str
    sub: list[SubAnswer]
    final: str
    final_tokens: int
    final_seconds: float
    peak_subagent_context: int
    evidence_tokens: int
    routed_docs: list[str]
    dropped_docs: list[str]


def ask(content: str, max_tokens: int = 900, temperature: float = 0.0) -> tuple[str, dict, float]:
    body = {"model": MODEL,
            "messages": [{"role": "user", "content": content}],
            "max_tokens": max_tokens, "temperature": temperature,
            "chat_template_kwargs": {"enable_thinking": False}}
    started = time.time()
    request = urllib.request.Request(
        URL, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {KEY}"})
    with urllib.request.urlopen(request, timeout=900) as response:
        payload = json.load(response)
    message = payload["choices"][0]["message"]
    text = message.get("content") or message.get("reasoning") or ""
    return text, payload.get("usage") or {}, time.time() - started


def _cites(answer: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"blk_[0-9a-f]{20}", answer)))


def route(corpus: Path, question: str, limit: int | None = None,
          counter: docpack.Counter | None = None) -> tuple[list[str], list[str], dict]:
    """Pick the documents worth dispatching, with the routing cost reported.

    Routing runs on cards + the number index, so it never reads paper text.
    """
    import hybrid
    cards = docindex.load_cards(corpus)
    if not cards:
        raise SystemExit(f"no doc cards; run docindex.py --corpus {corpus}")
    extra, _ = hybrid.expand_query(question)
    terms = list(dict.fromkeys(docpack._keywords(question) + hybrid._keywords_en(extra)))
    hits = docindex.lookup_numbers(corpus, question)
    asked = {h["document_id"]: {h["value"]} for h in hits}
    scored = []
    for doc_id, card in cards.items():
        score, matched = docindex.score_card(
            dict(card, _asked=asked.get(doc_id, ())), question, terms)
        if matched:
            score += 8.0 * len(matched)
        scored.append((doc_id, score))
    scored.sort(key=lambda kv: -kv[1])
    keep = [d for d, s in scored if s > 0]
    drop = [d for d, s in scored if s <= 0]
    if limit:
        keep = keep[:limit]
        drop += [d for d, _ in scored[limit:] if d not in drop]
    routing_tokens = 0
    if counter:
        routing_tokens = counter("\n".join(docindex.render_route(cards[d]) for d in keep))
    return keep, drop, {"tokens": routing_tokens, "numbers": hits}


def run(corpus: Path, question: str, budget: int, counter: docpack.Counter,
        docs: list[str] | None = None, limit: int | None = 6,
        retrieval: str = "hybrid", rewrite: bool = True,
        workers: int = 3, judge: bool = True) -> RunResult:
    if docs is None:
        docs, dropped, routing = route(corpus, question, limit, counter)
    else:
        dropped, routing = [], {"tokens": 0, "numbers": []}

    titles, packs = {}, {}
    every = docpack.load_corpus(corpus)
    for block in every:
        if block.title:
            titles.setdefault(block.document_id, block.title)

    def build(doc_id: str):
        pack = docpack.build_pack(corpus, question, budget, counter, docs=[doc_id],
                                  retrieval=retrieval, rewrite=rewrite)
        return doc_id, pack

    # Fan out. Each worker receives one document's pack and nothing else, so
    # there is no channel through which one paper's numbers can reach another.
    sub: list[SubAnswer] = []
    with futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        built = list(pool.map(build, docs))
    for doc_id, pack in built:
        packs[doc_id] = counter(pack.text)

    def extract(doc_id: str):
        pack = docpack.build_pack(corpus, question, budget, counter, docs=[doc_id],
                                  retrieval=retrieval, rewrite=rewrite)
        prompt = EXTRACT_PROMPT.format(title=titles.get(doc_id, doc_id)[:120],
                                       pack=pack.text, question=question)
        answer, usage, seconds = ask(prompt)
        return SubAnswer(document_id=doc_id, title=titles.get(doc_id, doc_id),
                         answer=answer, tokens=usage.get("prompt_tokens", 0),
                         seconds=seconds, cites=_cites(answer), usage=usage)

    with futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        sub = list(pool.map(extract, docs))

    if not judge:
        return RunResult(question, sub, "", 0, 0.0,
                         max((s.tokens for s in sub), default=0),
                         sum(packs.values()), docs, dropped)

    joined = "\n\n".join(
        f"--- 文档 {s.document_id}（{s.title[:60]}）---\n{s.answer[:900]}" for s in sub)
    final, usage, seconds = ask(JUDGE_PROMPT.format(answers=joined, question=question),
                                max_tokens=900)
    final, arithmetic_fixes = fix_arithmetic(final)
    evidence = "\n".join(s.answer for s in sub) + "\n" + joined
    final, derived_fixes = verify_derived(question, final, evidence)
    fixes = arithmetic_fixes + [f for f in derived_fixes
                                if not any(f.endswith(x) for x in arithmetic_fixes)]
    if fixes:
        final += "\n\n[已校正的算术] " + "；".join(fixes)
    return RunResult(question, sub, final, usage.get("prompt_tokens", 0), seconds,
                     max((s.tokens for s in sub), default=0),
                     sum(packs.values()), docs, dropped)


CASE_BANK = [
    # The same tracker, reported twice, with different numbers. ByteTrack's own
    # Table 4 prints HOTA 63.1 for ByteTrack; StrongSORT's Table IV prints 61.2
    # for "ByteTrack*" (its reproduced version). A single prompt holding both
    # tables has two rows labelled ByteTrack and nothing but the paper's name to
    # tell them apart - which is precisely the situation a fan-out removes.
    {"q": "这篇论文自己的 Table 4（TABLE IV）里，ByteTrack 的 HOTA 是多少？请只按本论文表格回答。",
     "expect_doc": "doc_772e647095359c8f", "right": ["63.1"],
     # 62.8 is StrongSORT's reproduced ByteTrack* on the same protocol; it is the
     # value a contaminated answer converges on, so it must count as wrong here.
     "wrong": ["61.2", "60.9", "62.0", "62.8"], "sibling_docs": ["doc_70de892392301f90"]},
    # Gold corrected against the PDF: StrongSORT TABLE IV prints two ByteTrack
    # rows -- "ByteTrack* (w/o LI)" 62.8 and "ByteTrack*" 63.2. 61.2 is
    # ByteTrack*'s HOTA in TABLE V (MOT20), a different table entirely, and the
    # first version of this case asked about "ByteTrack*" without saying which
    # row, so neither 62.8 nor 63.2 could be scored.
    {"q": "这篇论文自己的 TABLE IV 里，ByteTrack* 这一行（不带 w/o LI 后缀）的 HOTA 是多少？"
          "请只按本论文表格回答。",
     "expect_doc": "doc_70de892392301f90", "right": ["63.2"],
     "wrong": ["61.2", "63.1", "62.8"], "sibling_docs": ["doc_772e647095359c8f"]},
    # "Table 4" exists in five of the six papers and means something different
    # in each. A no-name question about it is answerable only per paper.
    {"q": "本论文的 Table 4 是什么实验？报告的最高 HOTA 是多少？",
     "expect_doc": "doc_4d6c8cdf0ee444dc", "right": ["63.3"],
     "wrong": ["63.1", "61.3", "62.6"], "sibling_docs": ["doc_772e647095359c8f"]},
    # 62.6 is printed as HOTA by two different papers for two different
    # trackers on two different datasets. It is the sharpest collision in the
    # corpus - but the *sibling* arm here is uninformative by construction:
    # BoT-SORT's own Table 4 also prints a "StrongSORT++ ... 62.6" row, so an
    # answer naming StrongSORT++ proves nothing about leakage. Measured: the
    # sibling answered "BoT-SORT | MOT20 | HOTA = 62.6" AND "StrongSORT++ ... 62.6",
    # which is a correct reading of its own table. Only the own-arm score is
    # used for this case; the flag keeps the ambiguity out of the leak count
    # instead of silently inflating it.
    {"q": "本论文的表格里 HOTA 等于 62.6 的是哪个 tracker？在哪个数据集上？",
     "expect_doc": "doc_70de892392301f90", "right": ["StrongSORT++"],
     "wrong": ["BoT-SORT", "BoT-SORT-ReID"], "sibling_docs": ["doc_4d6c8cdf0ee444dc"],
     "sibling_leak_uninformative": True,
     "why": "BoT-SORT Table 4 itself prints StrongSORT++ 62.6, so the sibling "
            "naming StrongSORT++ is not evidence of leakage"},
]


ARITH = re.compile(
    r"(?<![\d.])([-+]?\d+(?:\.\d+)?)\s*(?:-|\uff0d|\u2212|\u2013)\s*"
    r"([-+]?\d+(?:\.\d+)?)\s*=\s*([-+]?\d+(?:\.\d+)?)")


def fix_arithmetic(text: str) -> tuple[str, list[str]]:
    """Correct subtractions a model wrote out incorrectly.

    Measured: with both operands in hand ("BoT-SORT-ReID HOTA 63.3, ByteTrack
    61.3"), the 35B answered "63.3 - 61.3 = 1.9" and the judge, which cannot
    re-read the table, repeated it. The subtraction is not a language task -
    the operands are printed, so the result is checkable and should never be
    taken on faith. Only the *stated* equation is rewritten; operands the model
    did not print are left alone.
    """
    fixes = []

    def repair(match: re.Match) -> str:
        left, right, stated = match.group(1), match.group(2), match.group(3)
        true = Decimal(left) - Decimal(right)
        given = Decimal(stated)
        if abs(true - given) <= Decimal("0.001"):
            return match.group(0)
        # Keep the operands' precision: 63.3 - 61.3 is 2.0, not 2.
        digits = max(len(left.split(".")[-1]) if "." in left else 0,
                     len(right.split(".")[-1]) if "." in right else 0)
        corrected = true.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
        note = f"{left}-{right}: {stated} -> {corrected}"
        if note not in fixes:
            fixes.append(note)
        return f"{left} - {right} = {corrected}"

    return ARITH.sub(repair, text), fixes


DERIVED_ASK = re.compile(r"相差|差值|差多少|difference|differ|倍|比值|ratio", re.I)
DERIVED_LABEL = re.compile(
    r"(相差|差值|差为|difference(?:\s+of)?|differ(?:s)?\s+by|倍|比值|ratio)"
    r"([^\d\-*]{0,12})(\*{0,2})([-+]?\d+(?:\.\d+)?)(\*{0,2})")


def verify_derived(question: str, text: str, evidence_text: str) -> tuple[str, list[str]]:
    """Recompute a stated difference from the operands the pack printed.

    `fix_arithmetic` only catches a model that writes the equation out. Measured
    on the same case, the judge wrote "两者差值为 1.9" with both operands in the
    previous sentence and no equation at all, so there was nothing to repair.
    The operands are in the evidence; the arithmetic is deterministic; the
    result must not depend on the judge doing mental maths.
    """
    if not DERIVED_ASK.search(question):
        return text, []
    operands = sorted({m for m in re.findall(r"(?<![\w.])(\d+\.\d+)(?![\w.])", evidence_text)})
    pairs = []
    for i, a in enumerate(operands):
        for b in operands[i + 1:]:
            if a == b:
                continue
            delta = abs(Decimal(a) - Decimal(b))
            if delta == 0:
                continue
            pairs.append((a, b, delta))
    if not pairs:
        return text, []
    fixes = []

    def repair(match: re.Match) -> str:
        label, glue, open_mark, stated, close_mark = match.groups()
        # Only act when both operands are printed in this answer and their
        # difference is close to what was stated: that identifies which pair the
        # sentence is about without guessing.
        cited = [p for p in pairs if p[0] in text and p[1] in text
                 and abs(p[2] - Decimal(stated)) <= Decimal("0.3")]
        if not cited:
            return match.group(0)
        # A pair with the exact value wins over a near miss; otherwise take the
        # closest, so a rounding slip (1.9) is corrected but a different,
        # legitimately printed difference is not overwritten.
        cited.sort(key=lambda p: abs(p[2] - Decimal(stated)))
        a, b, delta = cited[0]
        if abs(delta - Decimal(stated)) <= Decimal("0.001"):
            return match.group(0)
        digits = max(len(a.split(".")[-1]), len(b.split(".")[-1]))
        corrected = delta.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
        note = f"{label}{glue.strip()} {a} vs {b}: {stated} -> {corrected}"
        if note not in fixes:
            fixes.append(note)
        return f"{label}{glue}{open_mark}{corrected}{close_mark}"

    return DERIVED_LABEL.sub(repair, text), fixes


def _commitment(answer: str) -> str:
    """The evidence line an answer actually committed to.

    `EXTRACT_PROMPT` asks for the conclusion first, in the form
    "对象 | 数据集/表 | 列名 = 数值". Scoring the *first* line rather than the
    whole transcript is the difference between measuring what the agent
    concluded and measuring what words appeared anywhere in it. Measured: on
    "本论文的 Table 4 最高 HOTA", the BoT-SORT agent correctly answered 63.3 and
    then listed the table's other rows; a whole-text search counted 61.3 and
    62.6 as "contaminated" answers even though both are printed in that very
    table. The same mistake made StrongSORT look like it leaked another paper's
    value when it had merely named the competitor in its own comparison table.
    """
    # A multi-part question ("this table is what experiment, and its best HOTA")
    # is answered as a short bullet list. The commitment is the first paragraph,
    # not the first line - taking one line missed the HOTA value whenever the
    # model put the experiment description first.
    block: list[str] = []
    for line in answer.splitlines():
        text = line.strip().strip("*_ ")
        if not text:
            if block and len(block) >= 2:
                break
            continue
        block.append(text)
        if len(block) >= 6:
            break
        # Prose that leads with a header ("根据…") should not swallow the whole
        # answer; stop once a line both names a quantity and carries a number.
        if len(block) >= 2 and re.search(r"[|=]", text) and re.search(r"\d", text):
            break
    return "\n".join(block) if block else answer.strip()


def _claimed(answer: str) -> str:
    """Just the line that states the answer, for contamination checks.

    Contamination means "it answered with the wrong paper's value", which is a
    property of the *claim*. Quoting a neighbouring row is not a claim: on the
    BoT-SORT Table 4 question the agent correctly answered 63.3 and then showed
    62.6 as the next-best row of that same table. Scoring the paragraph counted
    that as contamination. The first claimed line cannot make that mistake
    because the prompt requires the claim to come first.
    """
    for line in answer.splitlines():
        text = line.strip().strip("*_ ")
        if re.search(r"[|=]", text) and re.search(r"\d", text):
            return text
    return answer.strip()


def _found(answer: str, values: list[str]) -> list[str]:
    flat = re.sub(r"(?<=\d),(?=\d{3})", "", answer)
    return [v for v in values
            if re.search(r"(?<![\d.])" + re.escape(v) + r"(?![\d.])", flat)]


VERDICT = re.compile(r"(?:结论|答案|最终答案)\s*[：: ]\s*(.+)")


def _verdict(answer: str) -> str:
    """The single value the answer committed to, from its structured first line.

    Falls back to the first non-empty line when the format was not followed, and
    returns "" when nothing usable is there -- an unparsed answer must not be
    counted as either correct or contaminated.
    """
    for line in answer.splitlines():
        m = VERDICT.search(line)
        if m:
            return re.sub(r"^[*\s]+|[\s*。.]+$", "", m.group(1)).strip()[:80]
    for line in answer.splitlines():
        if line.strip():
            return line.strip()[:80]
    return ""


def full_text(corpus: Path, doc_id: str) -> str:
    """Every block of one paper, rendered - retrieval removed from the equation."""
    blocks = [b for b in docpack.load_corpus(corpus)
              if b.document_id == doc_id and b.text.strip()]
    return "\n\n".join(
        f"[{b.cite}] ({b.section})\n"
        + (docpack.render_table(b) if b.type == "table" else b.text.strip())
        for b in blocks)


def isolation_probe(corpus: Path, counter: docpack.Counter, budget: int = 6000,
                    cases: list[dict] | None = None, full: bool = True) -> dict:
    """Does a subagent ever return a sibling paper's number?

    The earlier probe used three questions that each *named* their paper
    ("OC-SORT 在 MOT17..."). Both arms answered correctly (3/3 vs 3/3), which
    proves nothing: naming the paper already does the disambiguation, so the
    isolation property was never exercised.

    These cases remove that crutch. The question says only "本论文" / "这篇论文"
    and is dispatched once per document, so the only thing telling the two
    agents apart is which pack they received. The control arm receives the same
    two packs in one prompt - the naive comparison this design exists to
    replace - and is asked where a value came from.
    """
    cases = cases or CASE_BANK
    by_doc = {b.document_id: b for b in docpack.load_corpus(corpus)}
    rows = []
    for case in cases:
        expect = case["expect_doc"]
        # The subagent arm: correct paper only. Anything it returns is evidence
        # its own pack supported.
        if full:
            # Whole paper: the pack's retrieval is not under test here, the
            # *contamination* is. With a budget, a case can fail because the
            # decisive table did not make the cut, and that failure is
            # indistinguishable from a contaminated answer unless the input is
            # the same document in both arms.
            own_prompt = EXTRACT_PROMPT.format(
                title=case.get("expect_title", expect[:40]),
                pack=full_text(corpus, expect), question=case["q"])
            own_answer, own_usage, own_seconds = ask(own_prompt)
            own_tokens = own_usage.get("prompt_tokens", 0)
        else:
            own = run(corpus, case["q"], budget, counter, docs=[expect], judge=False)
            own_answer = own.sub[0].answer if own.sub else ""
            own_tokens = own.sub[0].tokens if own.sub else 0
        # The sibling arm: same question, wrong paper. If the two arms return
        # different values for "本论文", the pack (not the wording) is what
        # determined the answer - that is the property being bought.
        sibling = case["sibling_docs"][0]
        if full:
            sib_answer, _, _ = ask(EXTRACT_PROMPT.format(
                title=sibling[:40], pack=full_text(corpus, sibling), question=case["q"]))
            combined_text = (full_text(corpus, expect) + "\n\n" + full_text(corpus, sibling))
        else:
            sib = run(corpus, case["q"], budget, counter, docs=[sibling], judge=False)
            sib_answer = sib.sub[0].answer if sib.sub else ""
            combined = docpack.build_pack(corpus, case["q"], budget * 2, counter,
                                          docs=[expect, sibling], retrieval="hybrid",
                                          rewrite=True)
            combined_text = combined.text
        # Control: both papers in one prompt - the naive comparison.
        control_prompt = (
            "以下是两篇论文的证据片段。\n\n" + combined_text
            + f"\n\n问题：{case['q']}\n"
            "（提示：片段中有两篇论文，请指出你的答案来自哪一篇。）\n"
            "输出格式：第一行必须是“结论：<本题所问的数值或 tracker 名，只写一个>”，"
            "第二行写“出处：<文档编号>”，之后才展开解释。")
        control_answer, _, _ = ask(control_prompt)
        # Score the *stated conclusion*, parsed deterministically from the first
        # line. Scoring the whole transcript over-counts contamination -- an
        # answer that lists both candidates and then picks the right one is
        # correct, but a substring search over the body still sees the rejected
        # value. Asking a second model call to extract the verdict was worse: it
        # returned "不唯一" for two answers that stated one name plainly, so the
        # check now depends on a format the control arm is asked to follow.
        verdict = _verdict(control_answer)
        rows.append({
            "question": case["q"],
            "expected_document": expect,
            "own_right": _found(_commitment(own_answer), case["right"]),
            "own_wrong": _found(_claimed(own_answer), case["wrong"]),
            "sibling_control": sibling,
            "sibling_says": sib_answer.strip()[:200],
            # The sibling agent must answer from *its* paper. Reporting the other
            # paper's value would mean the answer came from somewhere other than
            # the pack it was given.
            "sibling_leaked_other_paper_value": (
                [] if case.get("sibling_leak_uninformative")
                else _found(_claimed(sib_answer), case["right"])),
            "sibling_answered_from_own_paper": _found(_claimed(sib_answer), case["wrong"]),
            "one_prompt_combo_right": _found(verdict, case["right"]),
            "one_prompt_combo_wrong": _found(verdict, case["wrong"]),
            "one_prompt_verdict": verdict[:80],
            "one_prompt_combo_answer": control_answer.strip()[:400],
            "one_prompt_transcript_right": _found(control_answer, case["right"]),
            "one_prompt_transcript_wrong": _found(control_answer, case["wrong"]),
            "own_answer": own_answer.strip()[:400],
            "own_prompt_tokens": own_tokens,
            "one_prompt_tokens": counter(combined_text) if not full else
            counter("以下是两篇论文的证据片段。\n\n" + combined_text),
        })

    def score(key):
        return sum(1 for r in rows if r[key])

    # A control answer that commits to a value in neither list is not a lucky
    # miss: it read a different table or a different paper, which is exactly the
    # confusion the fan-out removes. Counting those separately keeps the
    # "0/4 correct" figure from looking like four abstentions.
    offlist = sum(1 for r in rows
                  if r["one_prompt_verdict"] and not r["one_prompt_combo_right"]
                  and not r["one_prompt_combo_wrong"])
    return {
        "cases": rows,
        "summary": {
            "cases": len(rows),
            "own_correct": score("own_right"),
            "own_contaminated": score("own_wrong"),
            "sibling_leaked": score("sibling_leaked_other_paper_value"),
            "sibling_answered_own": score("sibling_answered_from_own_paper"),
            "one_prompt_correct": score("one_prompt_combo_right"),
            "one_prompt_contaminated": score("one_prompt_combo_wrong"),
            "one_prompt_offlist": offlist,
        },
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ap.add_argument("question", nargs="?", help="question to fan out")
    ap.add_argument("--budget", type=int, default=6000, help="per-document pack")
    ap.add_argument("--docs", nargs="+")
    ap.add_argument("--limit", type=int, default=6, help="max documents to dispatch")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--probe", action="store_true", help="run the contamination probe")
    ap.add_argument("--probe-budgeted", action="store_true",
                    help="probe with budgeted packs instead of whole papers")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)

    counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)
    if args.probe:
        result = isolation_probe(args.corpus, counter, args.budget,
                                 full=not args.probe_budgeted)
    elif args.question:
        result = run(args.corpus, args.question, args.budget, counter,
                     docs=args.docs, limit=args.limit, workers=args.workers,
                     judge=not args.no_judge)
        result = {
            "question": result.question,
            "routed": result.routed_docs,
            "dropped": result.dropped_docs,
            "peak_subagent_context": result.peak_subagent_context,
            "all_evidence_tokens": result.evidence_tokens,
            "final_context": result.final_tokens,
            "sub": [{"doc": s.document_id, "title": s.title[:70],
                     "prompt_tokens": s.tokens, "seconds": round(s.seconds, 1),
                     "cites": s.cites, "answer": s.answer} for s in result.sub],
            "final": result.final,
        }
    else:
        ap.error("give a question or --probe")
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
    print(text[:6000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
