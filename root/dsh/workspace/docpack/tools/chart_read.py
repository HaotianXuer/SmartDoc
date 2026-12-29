#!/usr/bin/env python3
"""Read numbers off every chart crop once, and cache them as `chart_text.jsonl`.

Why this exists
---------------
`docpack pack` already names the crop (`[image: assets/figures/...]`) so a
multimodal caller *can* attach it, but nothing in the default path reads the
axes. `tools/chart_bench.py` proved the two arms differ by a wide margin:

    text only (caption + [visual])  0/4 cases, 0/8 values
    the same crop, 7B VLM           3/4 cases, 7/8 values, 13/13 points

Asking the caller to attach an image on every chart is a per-request cost and a
behavioural gamble. Reading each chart *once* and writing the points back into
the block text makes those numbers retrievable by BM25/dense like any other
number - no image in the prompt, no VLM latency at query time.

This is deliberately a *text* representation: the reading can be wrong (a 7B
reads gridlines, it is not a plotting library), so every line carries
`[chart]` and the block keeps its `[image: ...]` pointer. A caller who needs to
verify can still attach the crop. It is an index enrichment, not an authority.

Only charts with a plotted point/bar label worth reading are sent. A pipeline
diagram or a qualitative figure gets no numbers; sending it would burn a VLM
call and add a paragraph of prose that could pollute the index.

Usage
-----
  python tools/chart_read.py --corpus ../corpus-wide --port 8011
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import docpack  # noqa: E402

DEFAULT_CORPUS = Path("/home/user/agent/DSH/workspace/corpus-wide")
VL_URL = "http://127.0.0.1:8011/v1/chat/completions"
VL_MODEL = "qwen-vl-local"
KEY = "REPLACE_MODEL_KEY"

PROMPT = """List each labeled data point in this plot (scatter, bar, or line
with printed markers). The label is the text printed beside the mark.
Format: `label: (x_value, y_value)`, reading x from the horizontal axis and y
from the vertical axis, using the tick labels printed in the figure.

If a dot's label is visible but its position cannot be placed on the grid,
write `label: 无法读取`. Output only the lines - no placeholders, no
explanation, no caption restatement."""

# A line chart with no per-point labels cannot be read dot by dot without
# guessing the sampling; asking for the series shape instead of numbers keeps
# the model from inventing a ramp. These are cached as a description only.
PROMPT_LINE = """这张图是折线图，请只描述：横轴是什么、纵轴是什么、单位、图例里有哪几条线，
每条线的大致走势（升/降/峰值出现在横轴哪个位置）。不要逐点编造数值。
输出 3-6 行。"""

# Only reached when the first pass returned zero points: either the figure truly
# has no axes, or it is a multi-panel figure the model would not read at once.
PROMPT_AXES = """这张图里有坐标轴吗？只回答 YES 或 NO。"""

# Observed: the model answers one axis per row (`ByteTrack: 30.0` = FPS,
# `Chained-Tracker: 65.0` = MOTA). Those are real readings that cannot be
# paired, and escalating them to the multi-panel prompt produced placeholders.
# Ask for both axes explicitly instead.
PROMPT_TWOAXIS = """你上一轮每个标签只给了一个数。请对每个标签同时给出横轴和纵轴的值：
标签: (横轴值, 纵轴值)
两个数都必须来自坐标轴刻度。看不清的标签直接跳过，不要写占位词。只输出这些行。"""


def single_value_rows(answer: str) -> bool:
    """True when the reply is `name: number` rows without a coordinate pair."""
    rows = re.findall(r"^[\s`\-*]*(?P<n>[^:：`]{1,40})\s*[:：]\s*"
                      r"(?P<v>[-+]?\d+(?:\.\d+)?)[\s`*]*$", answer, re.M)
    return len(rows) >= 3

PROMPT_PANEL = """这张图有多个子图/多个面板。请对每个有坐标轴的子图分别读数，
每行写 `子图名 标签: (横轴值, 纵轴值)`；标签用图上真实印着的文字，不要用占位词。
只输出这些行，不要解释。"""

PROMPT_LABELS = """List each labeled point in this plot. The label must be the
actual text printed in the figure (a tracker name, a series name) - never a
placeholder like "label" or "名字". One line per point: `真实标签: (x, y)`.
Output only the lines."""

def ask(image: Path, prompt: str = PROMPT, max_tokens: int = 700) -> tuple[str, dict]:
    data = base64.b64encode(image.read_bytes()).decode()
    suffix = (image.suffix.lower().lstrip(".") or "png")
    body = {
        "model": VL_MODEL,
        "temperature": 0.0,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:image/{suffix};base64,{data}"}},
            {"type": "text", "text": prompt},
        ]}],
    }
    request = urllib.request.Request(
        VL_URL, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {KEY}"})
    with urllib.request.urlopen(request, timeout=600) as response:
        payload = json.load(response)
    message = payload["choices"][0]["message"]
    return ((message.get("content") or "").strip(), payload.get("usage") or {})


# `label: (x, y)` is the requested shape, but a 7B also emits
# `label: x=15, y=78.4` or `label: 78.4 @ 15`. Only a line carrying two
# numbers in a recognisable order is kept.
# A number the model may print many ways. Two failure modes were observed and
# both parsed as "no reading", which is how they got misfiled as *model* failures:
#
#   1. a doubled prefix: `label: TransCenter: (58, 50)` - the model echoed the
#      word "label" from the prompt and then appended the real row. The name
#      group must tolerate an inner `label:` rather than swallowing it.
#   2. scientific / power notation: `BB+PL: (10^2, 10^-5)` on a log-log axis.
#      `int`-style parsing missed every point on every spectrum figure.
# Order matters: `10\^2` must be tried before the plain-decimal branch, or
# `10` matches first and the exponent is silently dropped (observed: `10^-5`
# became 10, turning a 1e-5 reading into 10).
_NUM = r"[-+]?(?:10\^[-+]?\d+|\d+(?:\.\d+)?[eE][-+]?\d+|\d+(?:\.\d+)?)"
# Two accepted name shapes: `Name: (x, y)` and `label: Name: (x, y)` - the
# second is a doubled prefix where the model echoed the prompt's placeholder and
# then appended the real row. A name group that forbids ':' cannot match the
# second form at all, which is why 13 correctly-read points scored as zero.
#
# The name must allow parentheses inside it: a spectrum's legend entries are
# `Leptonic,kT(1+z)=100 keV` and `NaI (n0)`. Forbidding brackets there dropped
# every line of every SED figure - 12 rows on one chart alone - and the empty
# result was then reported as "the model could not read", which was false.
_NAME = r"[^:：|]{1,60}?"
LINE_PAREN = re.compile(
    r"^[\s\-*`|]*(?:(?:label|名称|标签)\s*[:：]\s*)?"
    rf"(?P<name>{_NAME})\s*[:：]\s*[（(]?\s*"
    rf"(?P<x>{_NUM})\s*[,，]\s*(?P<y>{_NUM})\s*[)）]?", re.M)
LINE_XY = re.compile(
    r"^[\s\-*`|]*(?P<name>[^:：()（）|]{1,48}?)\s*[:：].*?"
    rf"x\s*[=＝]\s*(?P<x>{_NUM}).*?"
    rf"y\s*[=＝]\s*(?P<y>{_NUM})", re.M | re.I)


def _to_float(text: str) -> float | None:
    """Parse `12.5`, `1e-5`, and `10^-5` (the log-axis form a VLM prints)."""
    text = text.strip()
    power = re.fullmatch(r"10\^([-+]?\d+)", text)
    if power:
        return 10.0 ** int(power.group(1))
    try:
        return float(text)
    except ValueError:
        return None


def parse(answer: str) -> list[dict]:
    """Pull `label -> (x, y)` rows out of free-form VLM output.

    `无法读取` rows are dropped: the label exists but the dot does not resolve.
    They are not counted as a successful read of nothing.
    """
    if "NO_NUMBERS" in answer.upper():
        return []
    points, seen = [], set()
    for regex in (LINE_PAREN, LINE_XY):
        for m in regex.finditer(answer):
            name = m.group("name").strip("`* ")
            if PLACEHOLDER.match(name.strip()):
                continue
            x, y = _to_float(m.group("x")), _to_float(m.group("y"))
            if x is None or y is None:
                continue
            key = (name, x, y)
            if key in seen:
                continue
            seen.add(key)
            points.append({"name": name, "x": x, "y": y})
    return points


PLOT_WORDS = re.compile(
    r"axis|axes|x-axis|y-axis|plot|scatter|line graph|bar chart|histogram|"
    r"curve|gridline|横轴|纵轴|坐标轴|散点|折线|柱状|曲线", re.I)
PANEL_WORDS = re.compile(
    r"multi-?panel|subplot|\(a\)|\(b\)|left panel|right panel|top panel|"
    r"bottom panel|two panels|three panels|子图|左图|右图|上图|下图", re.I)
# Figures that draw shapes rather than plot measurements. Their "coordinates"
# are picture positions: a smoke run read GT/Tracked/LI as (0,1),(0,0),(0,-1) -
# evenly spaced rows, i.e. the legend order, not data.
SCHEMA_WORDS = re.compile(
    r"illustration|illustrates|schematic|diagram|difference between|example of|"
    r"visualization of|t-?SNE|feature embedding|montage|"
    r"示意|流程|结构图|示例|可视化", re.I)
FRAME_WORDS = re.compile(
    r"frames? from|each frame|sample frames|tracking results visualization|"
    r"visual(ization)? results|qualitative|检测框|跟踪结果示意|示例帧", re.I)


def looks_like_plot(description: str, caption: str) -> bool:
    """Decide from the vision description whether reading axes is meaningful.

    The 7B will happily invent coordinates for a photo of six tracked frames -
    a smoke run produced 59 "points" from a qualitative figure, all on a
    42-pixel lattice. Deciding *before* reading, from text we already have,
    is both cheaper and more reliable than asking the same model to classify
    its own reading.
    """
    text = f"{caption}\n{description}"
    if FRAME_WORDS.search(text) or SCHEMA_WORDS.search(text):
        return False
    if not PLOT_WORDS.search(text):
        return False
    # A crop that spans two panels and the page margin cannot be read as one
    # plot: the axis labels belong to different panels and the values interleave
    # (observed: one crop returned the left panel's and the right panel's points
    # in a single list, with the abstract text underneath).
    if PANEL_WORDS.search(text) and not re.search(r"legend includes", text, re.I):
        return False
    return True


# `子图1 标签` slipped through the first version and became one "label" with 7
# different coordinates - i.e. a placeholder masquerading as a series.
PLACEHOLDER = re.compile(
    r"^(名字|名称|标签|数据点?|点|name|label|point|series|value|数值)$"
    r"|^(子图|panel|subplot)\s*\d*\s*(标签|label)?$", re.I)


def _progression(values: list[float], step: float = 0.0) -> bool:
    if len(values) < 8:
        return False
    gaps = [round(b - a, 6) for a, b in zip(values, values[1:])]
    if len(set(gaps)) != 1 or not gaps[0]:
        return False
    # A *suspiciously round* step is the tell. Frame ID really is sampled every
    # 5; normalised velocity is not exactly +0.01 per sample. So the x axis is
    # allowed to advance in round steps and the y axis only when the step is
    # itself the prompt's default increment.
    return abs(gaps[0]) > 0 and (step == 0.0 or abs(abs(gaps[0]) - step) < 1e-9)


def _duplicate_series(by_name: dict[str, list[dict]]) -> str | None:
    """Two series with identical y sequences were not read - they were copied.

    The real figure has U and GSI wobbling differently. A model that cannot
    resolve the dashes often emits the same clean ramp for both, which passes
    the per-series ramp test because each series *is* uniform.
    """
    shapes = {}
    for name, series in by_name.items():
        shapes.setdefault(tuple(round(q["y"], 4) for q in series), []).append(name)
    for shape, names in shapes.items():
        if len(names) > 1 and len(shape) >= 5:
            return "identical y for " + "/".join(names)
    return None


def suspicious(points: list[dict]) -> str | None:
    """Reasons a reading should be thrown away, or None when it looks real.

    Three failure modes showed up in smoke runs, all cheap to detect:

    lattice   a frame montage read as a plot: x/y take 2-3 values on a pixel
              step (0, 168, 336), which no measurement does.
    ramp      the model "reads" an ordinary curve as a perfect linear series
              (0.01, 0.02, ... 0.11) - it guessed the shape instead of the dots.
    template  the model echoes the prompt's placeholder ("名字: (x, y)") and
              invented coordinates to fill it, i.e. it read nothing.
    """
    if len(points) >= 6:
        for axis in ("x", "y"):
            values = sorted({round(p[axis], 3) for p in points})
            if 2 <= len(values) <= 3:
                gaps = [round(b - a, 3) for a, b in zip(values, values[1:])]
                if gaps and max(gaps) - min(gaps) <= 1e-6 and gaps[0] > 10:
                    return f"lattice on {axis}: {values}"
    # A multi-series figure concatenates series, so a global ramp test is
    # defeated by the jump between the last point of one series and the first
    # of the next. Test each series on its own: a real curve sampled every
    # 5 frames is not an exact arithmetic sequence, an invented one always is.
    by_name: dict[str, list[dict]] = {}
    for point in points:
        by_name.setdefault(point["name"], []).append(point)
    shallow = {name: [round(q["y"], 4) for q in series]
               for name, series in by_name.items()}
    # Two series sharing >=5 identical y values in the same order were copied,
    # not read. (A scatter has one point per name, so it cannot trip this.)
    for name, ys in shallow.items():
        for other, oys in shallow.items():
            if other <= name or len(ys) < 5:
                continue
            shared = sum(1 for a, b in zip(ys, oys) if a == b)
            if shared >= max(5, min(len(ys), len(oys)) // 2):
                return f"series {name} and {other} share {shared} identical y (copied)"
    # A single series whose y advances in an exact uniform step for every sample
    # is a guessed ramp, not a read curve.
    for name, ys in shallow.items():
        if len(ys) >= 8 and len(set(ys)) == len(ys):
            gaps = {round(b - a, 6) for a, b in zip(ys, ys[1:])}
            if len(gaps) == 1 and abs(next(iter(gaps))) < 0.05:
                return f"uniform ramp on series {name} (guessed, not read)"
    names = [p["name"] for p in points]
    if names and sum(1 for n in names if PLACEHOLDER.match(n)) >= max(1, len(names) // 2):
        return "placeholder labels"
    return None


# Captions keep the LaTeX the PDF used: `ranging from \(10^4\) to \(10^7\)`.
# A decimal-only pattern sees no range at all on every spectrum figure, so the
# axis check silently did nothing there - and the figures that did fail were
# reported with the axis message whether or not a range was ever found.
_LATEX = r"(?:\\\()?(?:\\\[)?\s*"   # escaped \( or \[ before a number
RANGE = re.compile(r"(?:from|between|range[sd]?\s*(?:from)?)\s*"
                   + _LATEX + r"(?P<a>" + _NUM + r")"
                   r"(?:\\\)|\\\])?\s*(?:to|and|-|–|~)\s*"
                   + _LATEX + r"(?P<b>" + _NUM + r")", re.I)


def axis_ranges(description: str) -> tuple[tuple[float, float] | None,
                                           tuple[float, float] | None]:
    """Recover the axis limits the captioner already read off the figure.

    The description routinely says "x-axis ... ranging from 0 to 35, y-axis ...
    from 62.5 to 80.0" - both in one sentence, so a "split into clauses then
    look for one range" scan drops the second axis. Here each range is
    attributed to the *nearest axis word before it*, which handles both
    one-sentence and one-clause-per-axis phrasing.
    """
    xr = yr = None
    for found in RANGE.finditer(description):
        before = description[max(0, found.start() - 60): found.start()].lower()
        a, b = _to_float(found.group("a")), _to_float(found.group("b"))
        if a is None or b is None:
            continue
        pair = (a, b)
        last_x = max(before.rfind(k) for k in ("x-axis", "x axis", "horizontal", "横轴"))
        last_y = max(before.rfind(k) for k in ("y-axis", "y axis", "vertical", "纵轴"))
        if last_y > last_x:
            yr = yr or pair
        elif last_x > last_y:
            xr = xr or pair
    return xr, yr


def index_like(points: list[dict]) -> bool:
    """True when the "coordinates" are really item indices: 0,1,2,3 / 0,0,0,0."""
    if len(points) < 3:
        return False
    for axis in ("x", "y"):
        values = [p[axis] for p in points]
        if values == list(range(len(values))):
            return True
    # A real plot never puts every label on the same x or the same y unless it
    # is a 1-D bar chart; a table-like reading ("GT=(0,1), Tracked=(0,0)") does.
    ys = {p["y"] for p in points}
    xs = {p["x"] for p in points}
    return len(ys) == 1 or len(xs) == 1 or all(
        abs(p["x"]) <= 4 and abs(p["y"]) <= 4 for p in points)


DATASET = re.compile(r"\b(MOT17|MOT20|DanceTrack|KITTI|CUHK|Cityscapes|"
                      r"VisDrone|BDD100K|Waymo|nuScenes)\b", re.I)


def panel_ambiguous(points: list[dict], crop: dict) -> str | None:
    """A reading that mixes panels without saying which is which.

    Case: a crop actually held the MOT17 panel (x 81-486 of a 900-wide page) but
    also the margin of the MOT20 panel and the caption. The model read six valid
    dots, so `suspicious` passed; the pack then answered "BoT-SORT-ReID IDF1=80.2"
    for a *MOT20* question, because nothing in the reading said which panel the
    80.2 belonged to. Labels that carry the panel name (`MOT20 ByteTrack`) are
    unambiguous; labels that do not, on a figure whose description names two
    datasets, are not usable as index facts.
    """
    text = f"{crop.get('caption', '')}\n{crop.get('description', '')}"
    sets = {m.group(1).upper() for m in DATASET.finditer(text)}
    if len(sets) < 2:
        return None
    for point in points:
        label = point["name"].upper()
        if any(name in label for name in sets):
            return None
    return f"labels do not say which of {sorted(sets)} they belong to"


def assess(points: list[dict], crop: dict) -> dict:
    """Turn a raw reading into what the index is allowed to keep.

    Pure: no model calls, so a rule change can be re-applied to an existing run
    (`tools/rescore_chart.py`) instead of paying for the VLM twice.

    `points` keep everything that parsed, so the report shows what was lost.
    `indexed` is the high-confidence subset that goes into the block text.
    """
    out = {"points": points, "indexed": [], "confidence": "high"}
    why = suspicious(points)
    if why:
        out["rejected"] = f"{len(points)} points: {why}"
        out["points"] = []
        out["confidence"] = "low: " + why
        return out

    # Record duplicates *before* the axis filter: a two-panel crop often has
    # one panel outside the range printed in the description, and dropping that
    # panel would otherwise erase the evidence that the crop holds two panels.
    dup_before = len(points) - len({p["name"] for p in points})

    xr, yr = axis_ranges(crop["description"])
    outside = [(p["name"], p["x"], p["y"]) for p in points
               if (xr and not min(xr) - 1 <= p["x"] <= max(xr) + 1)
               or (yr and not min(yr) - 1 <= p["y"] <= max(yr) + 1)]
    if outside:
        out["outside_axis"] = outside[:6]
        points = [p for p in points
                  if (not xr or min(xr) - 1 <= p["x"] <= max(xr) + 1)
                  and (not yr or min(yr) - 1 <= p["y"] <= max(yr) + 1)]
        out["points"] = points

    if not points:
        # Two different failures were collapsed into one message here. With no
        # axis range in the caption the filter never ran, so "nothing inside the
        # stated ranges" was simply false - it made 7 parser failures look like
        # a judgement call.
        out["confidence"] = ("low: nothing inside the stated axis ranges" if outside
                             else "low: no parseable rows in the reply")
        return out
    if index_like(points):
        out["confidence"] = "low: coordinates are item indices"
        return out
    repeated = max(dup_before, len(points) - len({p["name"] for p in points}))
    distinct = len({p["name"] for p in points})
    if distinct < 3:
        out["confidence"] = "low: fewer than 3 distinct labels"
    elif repeated:
        out["confidence"] = f"low: {repeated} duplicate labels (multi-panel?)"
    elif PANEL_WORDS.search(f"{crop['caption']}\n{crop['description']}"):
        out["confidence"] = "low: description says multi-panel"
    if out["confidence"] == "high":
        ambiguous = panel_ambiguous(points, crop)
        if ambiguous:
            out["confidence"] = "low: " + ambiguous
    if out["confidence"] == "high":
        out["indexed"] = points
    return out


def read_one(corpus: Path, crop: dict) -> dict:
    """Read one figure, trying prompts in order of increasing cost.

    Order matters and was set by observation, not design:
      1. the scatter/bar reading prompt  - cheap, right for most figures
      2. if it yields nothing, ask "are there axes?" (~10 tokens) - a figure
         with axes that produced no points is multi-panel, not empty
      3. multi-panel prompt, then a label-repair pass if the model echoed
         its own template instead of the legend
    Every failure mode below was seen in smoke runs; none is hypothetical.
    """
    image = corpus / "papers" / crop["document_id"] / crop["asset"]
    record = {**crop, "points": [], "indexed": [], "_calls": 0}
    if not image.exists():
        record["error"] = "missing crop"
        return record
    if not looks_like_plot(crop["description"], crop["caption"]):
        record["skipped"] = "description says this is a montage/diagram, not a plot"
        return record

    started = time.time()
    tokens, attempts = 0, 0
    answer, points = "", []

    def call(prompt: str, max_tokens: int) -> list[dict]:
        nonlocal answer, tokens, attempts, points
        text, usage = ask(image, prompt, max_tokens=max_tokens)
        tokens += usage.get("prompt_tokens", 0)
        attempts += 1
        record["_calls"] = attempts
        got = parse(text)
        # Keep the raw reply even when parsing fails. The first version only
        # stored it on success, which made 47 failures impossible to attribute
        # afterwards: "model could not read" and "our regex dropped it" look
        # identical in the JSON. `trail` holds every attempt.
        record.setdefault("trail", []).append({"prompt": prompt[:60], "reply": text[:800]})
        if got:
            answer, points = text, got
        return got

    try:
        call(PROMPT, 900)
        if not points and single_value_rows(
                (record.get("trail") or [{}])[-1].get("reply", "")):
            call(PROMPT_TWOAXIS, 900)
        if not points:
            probe, extra = ask(image, PROMPT_AXES, max_tokens=8)
            tokens += extra.get("prompt_tokens", 0)
            attempts += 1
            if "YES" in probe.upper():
                call(PROMPT_PANEL, 1200)
        if points and PLACEHOLDER.match(points[0]["name"]):
            call(PROMPT_LABELS, 900)
    except Exception as exc:  # a dead server must not lose earlier work
        record["error"] = f"{type(exc).__name__}: {exc}"[:200]
        return record

    record.update(assess(points, crop))
    record.update({"answer": answer[:1600],
                   "seconds": round(time.time() - started, 1),
                   "prompt_tokens": tokens, "attempts": attempts})
    return record


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ap.add_argument("--port", type=int, default=8011)
    ap.add_argument("--out", type=Path, default=None,
                    help="default: <corpus>/chart_text.jsonl")
    ap.add_argument("--report", type=Path, default=Path("out/chart_read.json"))
    ap.add_argument("--limit", type=int, default=0, help="stop after N charts (smoke test)")
    ap.add_argument("--resume", action="store_true", help="skip blocks already in the cache")
    args = ap.parse_args(argv)

    corpus = args.corpus
    out = args.out or (corpus / "chart_text.jsonl")
    done: dict[str, dict] = {}
    if args.resume and out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                done[row["block_id"]] = row

    # The crop path lives in figure_text.jsonl; blocks.jsonl only has an empty
    # text and no asset, because figures were split out of the text layer.
    crops: dict[str, dict] = {}
    for path in sorted((corpus / "papers").glob("*/figure_text.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            asset = (row.get("asset") or "").strip()
            if asset:
                crops[row["block_id"]] = {
                    "block_id": row["block_id"],
                    "document_id": row["document_id"],
                    "asset": asset,
                    "caption": (row.get("caption") or "").strip(),
                    "description": (row.get("description") or "").strip(),
                }

    todo = [c for bid, c in sorted(crops.items()) if bid not in done]
    if args.limit:
        todo = todo[: args.limit]

    rows: list[dict] = list(done.values())
    stats = {"charts": 0, "readable": 0, "no_numbers": 0, "skipped": 0,
             "failed": 0, "points": 0}
    for i, crop in enumerate(todo, 1):
        record = read_one(corpus, crop)
        stats["charts"] += record.get("_calls", 0) > 0
        if record.get("skipped"):
            stats["skipped"] += 1
        elif record.get("error"):
            stats["failed"] += 1
        elif record["indexed"]:
            stats["readable"] += 1
            stats["points"] += len(record["indexed"])
        else:
            stats["no_numbers"] += 1
        record.pop("_calls", None)
        rows.append(record)
        print(f"[{i}/{len(todo)}] {crop['block_id']} -> "
              f"{len(record['indexed'])} indexed / {len(record['points'])} read"
              + (f" (rejected: {record['rejected']})" if record.get("rejected") else ""),
              flush=True)

    rows.sort(key=lambda r: r["block_id"])
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                   encoding="utf-8")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps({"summary": stats, "rows": rows},
                                      ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
