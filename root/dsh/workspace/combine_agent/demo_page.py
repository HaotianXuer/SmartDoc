"""把 llm-demo 的逐步 JSON 报告渲染成一个可交互的静态 HTML。

页面不读取后端：所有 step detail、prompt、原始响应和计算结果都嵌入页面，
方便直接发给别人回放。用法：
    python -m combine_agent.demo_page --reports reports \
        --out reports/COMBINE-AGENT-LLM.html
"""
from __future__ import annotations

import argparse
import html
import json
import re
from pathlib import Path

CASES = [
    ("numeric", "单点数值", "demo-llm-numeric.json",
     "LLM 判断需要查表，DuckDB 返回 54.6，最终答案引用 [C1]。"),
    ("difference", "同文档差值", "demo-llm-difference.json",
     "LLM 自己拆成两次查表 + 一次差值计算，算式与操作数全部落到 trace。"),
    ("narrative", "方法解释", "demo-llm-narrative.json",
     "没有数值计算时，LLM 直接基于证据句子作答并标注 [E#]。"),
    ("multi", "多文档对比", "demo-llm-multi.json",
     "路由到两篇文档，逐篇取证后由同一个主模型汇总对比。"),
    ("crossdoc", "跨文档缺口", "demo-llm-crossdoc.json",
     "一篇有单元格、一篇没有：计算失败被保留，LLM 如实说明无法直接比较。"),
]


def build(reports: Path, out: Path) -> dict:
    cases = []
    missing = []
    for key, label, filename, note in CASES:
        path = reports / filename
        if not path.is_file():
            missing.append(filename)
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        cases.append({
            "key": key, "label": label, "note": note,
            "file": filename, "data": slim(data, key),
        })
    if not cases:
        raise SystemExit(f"no demo reports found in {reports}")
    payload = {"generated": _stamp(reports), "cases": cases,
               "missing": missing}
    out.parent.mkdir(parents=True, exist_ok=True)
    text = (_TEMPLATE
            .replace("__DATA__", _json_for_script(payload))
            .replace("__STAMP__", payload["generated"])
            .replace("__TITLE__", "combine_agent · LLM 主答流水线"))
    out.write_text(text, encoding="utf-8")
    return {"ok": True, "out": str(out), "cases": [c["key"] for c in cases],
            "missing": missing, "bytes": out.stat().st_size,
            "html_bytes": len(text.encode("utf-8")),
            "summary": [{"key": c["key"], "status": c["data"]["status"],
                         "answer_source": c["data"]["answer_source"],
                         "elapsed_ms": c["data"]["elapsed_ms"],
                         "calculations": len(c["data"]["calculations"]),
                         "answer": (c["data"]["answer"] or "")[:180]}
                        for c in cases]}


def slim(data: dict, key: str) -> dict:
    """只保留页面需要的字段，避免把整份 statements 原样塞进页面。"""
    llm = data.get("llm") or {}
    keep = {
        "question": data.get("question"), "status": data.get("status"),
        "answer": data.get("answer"), "answer_source": data.get("answer_source"),
        "degraded_reason": data.get("degraded_reason"),
        "elapsed_ms": data.get("elapsed_ms"), "mode": data.get("mode"),
        "doc_id": data.get("doc_id"), "doc_ids": data.get("doc_ids"),
        "doc_title": data.get("doc_title"), "multi_doc": data.get("multi_doc"),
        "documents": [{"doc_id": d.get("doc_id"), "title": d.get("title"),
                       "blocks": d.get("blocks"), "tokens": d.get("tokens")}
                      for d in (data.get("documents") or [])],
        "coverage": data.get("coverage"),
        "per_document": [{"doc_id": d.get("doc_id"), "title": d.get("title"),
                          "evidence_count": d.get("evidence_count"),
                          "coverage": d.get("coverage")}
                         for d in (data.get("per_document") or [])],
        "calculations": data.get("calculations") or [],
        "trace": data.get("trace") or [],
        "numeric": data.get("numeric"),
        "llm": {
            "model": llm.get("model"), "available": llm.get("available"),
            "plan": _slim_llm(llm.get("plan")),
            "answer": _slim_llm(llm.get("answer")),
            "citation_check": llm.get("citation_check"),
            "evidence_tag_meta": llm.get("evidence_tag_meta") or {},
            "evidence_tag_map": llm.get("evidence_tag_map") or {},
        },
        "prefilter": data.get("prefilter"),
    }
    return keep


def _slim_llm(node) -> dict:
    if not isinstance(node, dict):
        return {}
    return {k: node.get(k) for k in
            ("ok", "prompt", "raw", "parsed", "usage", "model", "ms", "error")}


def _stamp(reports: Path) -> str:
    names = sorted(p.name for p in reports.glob("demo-llm-*.json"))
    times = [reports / n for n in names]
    newest = max((p.stat().st_mtime for p in times), default=0)
    if not newest:
        return "—"
    import datetime
    return datetime.datetime.fromtimestamp(newest).strftime("%Y-%m-%d %H:%M:%S")


def _json_for_script(obj) -> str:
    text = json.dumps(obj, ensure_ascii=False, default=str)
    return (text.replace("</", "<\\/")
                .replace(" ", "\\u2028")
                .replace(" ", "\\u2029"))


_TEMPLATE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root{
  --bg:#f4f5f8; --paper:#ffffff; --ink:#171b26; --muted:#687083;
  --line:#dfe3ec; --soft:#eef1f7; --accent:#3d5afe; --accent2:#7c4dff;
  --llm:#7c3aed; --llm-bg:#f3e8ff; --tool:#c2410c; --tool-bg:#ffedd5;
  --rule:#0f766e; --rule-bg:#ccfbf1; --check:#166534; --check-bg:#dcfce7;
  --warn:#b45309; --warn-bg:#fef3c7; --bad:#b91c1c; --bad-bg:#fee2e2;
  --code:#0f172a; --code-ink:#dbeafe; --radius:14px;
  --sans:"PingFang SC","Hiragino Sans GB","Noto Sans CJK SC","Microsoft YaHei",system-ui,sans-serif;
  --mono:"SFMono-Regular",Consolas,"Liberation Mono",Menlo,monospace;
}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font-family:var(--sans);
     font-size:15px;line-height:1.65;-webkit-font-smoothing:antialiased}
.wrap{max-width:1360px;margin:0 auto;padding:0 28px}
.hero{background:
  radial-gradient(900px 360px at 88% -10%,rgba(124,58,237,.55),transparent 65%),
  radial-gradient(700px 320px at 8% 110%,rgba(61,90,254,.35),transparent 60%),
  #111529;color:#f8fafc;padding:44px 0 30px;border-bottom:1px solid #232a42}
.eyebrow{font-family:var(--mono);font-size:12px;letter-spacing:.18em;
         color:#a5b4fc;text-transform:uppercase;margin-bottom:10px}
.hero h1{font-size:clamp(28px,4.2vw,52px);line-height:1.14;margin:0 0 12px;
         letter-spacing:-.02em;font-weight:750}
.hero h1 em{font-style:normal;color:#c4b5fd}
.hero .lede{max-width:900px;color:#cbd5e1;font-size:16px;margin:0 0 24px}
.flow{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:6px 0 22px}
.flow .box{border:1px solid rgba(196,181,253,.35);background:rgba(255,255,255,.06);
           border-radius:10px;padding:7px 11px;font-size:13px;color:#e2e8f0;
           white-space:nowrap}
.flow .box.llm{border-color:#a78bfa;background:rgba(124,58,237,.35);color:#fff;
               font-weight:600}
.flow .box.tool{border-color:#fdba74;background:rgba(194,65,12,.30);color:#ffedd5}
.flow .arw{color:#64748b;font-family:var(--mono)}
.stats{display:flex;flex-wrap:wrap;gap:22px 42px}
.stat .n{font-family:var(--mono);font-size:26px;font-weight:700;color:#fff;
         line-height:1.1}
.stat .l{font-size:12px;color:#94a3b8;margin-top:3px}
.casebar{background:var(--paper);border-bottom:1px solid var(--line);
         position:sticky;top:0;z-index:20;box-shadow:0 4px 18px rgba(15,23,42,.04)}
.casebar .wrap{display:flex;gap:8px;overflow-x:auto;padding-top:12px;padding-bottom:12px}
.case-tab{border:1px solid var(--line);background:var(--soft);color:var(--ink);
          border-radius:999px;padding:8px 15px;font-family:var(--sans);font-size:13.5px;
          cursor:pointer;display:flex;align-items:center;gap:8px;white-space:nowrap}
.case-tab:hover{border-color:#b9c2d8}
.case-tab.on{background:#111529;color:#fff;border-color:#111529}
.dot{width:8px;height:8px;border-radius:50%;background:#16a34a;flex:none}
.dot.partial{background:#d97706}.dot.failed{background:#dc2626}
main{padding:28px 0 60px}
.panel{background:var(--paper);border:1px solid var(--line);border-radius:var(--radius);
       box-shadow:0 8px 30px rgba(15,23,42,.045);margin-bottom:18px;overflow:hidden}
.panel-head{padding:16px 20px;border-bottom:1px solid var(--line);
            display:flex;justify-content:space-between;align-items:center;gap:14px;
            flex-wrap:wrap}
.panel-head h2{font-size:17px;margin:0;letter-spacing:-.01em}
.panel-head .sub{color:var(--muted);font-size:12.5px}
.panel-body{padding:20px}
.question{font-size:clamp(19px,2.2vw,27px);line-height:1.35;margin:0 0 14px;
          font-weight:700;letter-spacing:-.015em}
.meta{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.pill{display:inline-flex;align-items:center;gap:6px;border-radius:999px;
      padding:4px 10px;font-size:12px;font-family:var(--mono);background:var(--soft);
      color:#334155;border:1px solid var(--line)}
.pill.ok{background:var(--check-bg);color:var(--check);border-color:#bbf7d0}
.pill.warn{background:var(--warn-bg);color:var(--warn);border-color:#fde68a}
.pill.llm{background:var(--llm-bg);color:var(--llm);border-color:#ddd6fe}
.pill.tool{background:var(--tool-bg);color:var(--tool);border-color:#fed7aa}
.pill.rule{background:var(--rule-bg);color:var(--rule);border-color:#99f6e4}
.answer-box{background:linear-gradient(180deg,#faf9ff,#fff);border:1px solid #e9e5ff;
            border-radius:12px;padding:18px 20px;font-size:17px;line-height:1.8;
            white-space:pre-wrap}
.answer-box .ref{font-family:var(--mono);font-size:12px;background:#ede9fe;
                 color:#5b21b6;border-radius:5px;padding:1px 5px;white-space:nowrap}
.answer-note{margin-top:12px;font-size:12.5px;color:var(--muted)}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));
         gap:10px;margin-top:16px}
.metric{background:var(--soft);border-radius:10px;padding:10px 12px}
.metric .v{font-family:var(--mono);font-size:19px;font-weight:700}
.metric .k{font-size:11px;color:var(--muted);letter-spacing:.05em;text-transform:uppercase}
.calc-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(330px,1fr));gap:12px}
.calc{background:#fffaf5;border:1px solid #fed7aa;border-radius:12px;padding:14px}
.calc.fail{background:#fff5f5;border-color:#fecaca}
.calc .top{display:flex;justify-content:space-between;gap:10px;align-items:center;
           margin-bottom:8px}
.calc .cid{font-family:var(--mono);font-weight:700;color:#9a3412}
.calc .tool{font-family:var(--mono);font-size:11px;padding:2px 7px;border-radius:6px;
            background:#ffedd5;color:#9a3412}
.calc .expr{font-family:var(--mono);font-size:13.5px;background:#fff;border:1px solid #fed7aa;
            border-radius:8px;padding:8px 10px;word-break:break-word;margin:8px 0}
.calc .op{font-family:var(--mono);font-size:12.5px;color:#7c2d12}
.calc .err{color:var(--bad);font-size:13px}
.calc pre{background:#431407;color:#ffedd5;border-radius:8px;padding:9px;
          overflow:auto;font-size:11.5px;margin:8px 0 0;max-height:220px}
.ev-head{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;
         align-items:center;margin-bottom:12px}
.ev-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:10px;
         max-height:640px;overflow:auto;padding-right:4px}
.ev{border:1px solid var(--line);border-radius:11px;padding:11px 12px;background:#fff}
.ev.used{border-color:#a78bfa;box-shadow:inset 3px 0 0 var(--llm);background:#fdfcff}
.ev .tag{font-family:var(--mono);font-size:12px;font-weight:700;color:#5b21b6}
.ev .where{font-size:11.5px;color:var(--muted);margin:2px 0 6px}
.ev .quote{font-size:13px;line-height:1.58}
.ev details{margin-top:6px;font-size:12px;color:var(--muted)}
.ev summary{cursor:pointer;color:#475569}
.ev .ctx{background:var(--soft);border-radius:7px;padding:7px 9px;margin-top:5px;
         font-size:12px;line-height:1.55}
.replay{display:grid;grid-template-columns:310px minmax(0,1fr);gap:0;min-height:640px}
.timeline{border-right:1px solid var(--line);padding:12px;background:#fafbfe;
          max-height:820px;overflow:auto}
.tstep{display:grid;grid-template-columns:24px 1fr auto;gap:8px;align-items:start;
       width:100%;text-align:left;border:1px solid transparent;background:transparent;
       border-radius:9px;padding:8px 8px;margin:2px 0;cursor:pointer;
       font-family:var(--sans);color:var(--ink)}
.tstep:hover{background:#fff;border-color:var(--line)}
.tstep.on{background:#fff;border-color:#c7d2fe;box-shadow:0 3px 12px rgba(61,90,254,.10)}
.tstep .idx{font-family:var(--mono);font-size:10px;color:#94a3b8;padding-top:4px}
.tstep .nm{font-size:13px;font-weight:600;line-height:1.35}
.tstep .tl{font-size:11px;color:var(--muted);font-family:var(--mono);margin-top:2px}
.tstep .ms{font-family:var(--mono);font-size:10.5px;color:#64748b;white-space:nowrap}
.tstep .kind{display:inline-block;width:7px;height:7px;border-radius:2px;margin-right:5px}
.kind.llm{background:var(--llm)}.kind.tool{background:#f97316}
.kind.rule{background:#14b8a6}.kind.check{background:#22c55e}
.inspector{padding:20px;min-width:0}
.insp-title{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:0 0 6px}
.insp-title h3{margin:0;font-size:20px;letter-spacing:-.01em}
.insp-desc{color:var(--muted);font-size:13.5px;margin:0 0 14px}
.io{display:grid;grid-template-columns:74px minmax(0,1fr);gap:0;border:1px solid var(--line);
    border-radius:10px;overflow:hidden;margin-bottom:14px}
.io .h{background:var(--soft);padding:9px 12px;font-size:12px;color:#475569;
       font-weight:700;letter-spacing:.06em;text-transform:uppercase;
       border-bottom:1px solid var(--line)}
.io .k{background:#fafbfe;padding:8px 12px;font-family:var(--mono);font-size:11.5px;
       color:#64748b;border-bottom:1px solid #edf0f6;word-break:break-word}
.io .v{padding:8px 12px;border-bottom:1px solid #edf0f6;min-width:0;font-size:13px;
       overflow-wrap:anywhere}
.io .v pre{max-height:260px}
.two-h{display:grid;grid-template-columns:1fr 1fr;gap:0;border:1px solid var(--line);
        border-radius:10px;overflow:hidden;margin-bottom:14px}
.two-h>div{min-width:0}
.two-h>div+div{border-left:1px solid var(--line)}
.chips{display:flex;flex-wrap:wrap;gap:5px}
.chip{display:inline-block;background:var(--soft);border:1px solid var(--line);
      border-radius:5px;padding:1px 6px;font-family:var(--mono);font-size:11.5px}
pre{font-family:var(--mono);font-size:12px;line-height:1.55;background:var(--code);
   color:var(--code-ink);border-radius:9px;padding:12px 13px;overflow:auto;
   margin:8px 0;white-space:pre-wrap;word-break:break-word;max-height:520px}
pre.mini{max-height:220px;font-size:11.5px;background:#f8fafc;color:#0f172a;
         border:1px solid var(--line)}
details.box{border:1px solid var(--line);border-radius:10px;margin:10px 0;background:#fff}
details.box>summary{cursor:pointer;padding:9px 12px;font-weight:650;font-size:13px;
                    color:#334155;list-style:none}
details.box>summary::before{content:"▸";display:inline-block;margin-right:7px;
                            color:#94a3b8;transition:.15s}
details.box[open]>summary::before{transform:rotate(90deg)}
details.box .inside{padding:0 12px 12px}
.src{font-size:11.5px;color:var(--muted);margin-top:6px}
.empty{color:var(--muted);font-size:14px;padding:6px 0}
.banner{border-radius:10px;padding:11px 14px;font-size:13px;margin-bottom:14px}
.banner.warn{background:var(--warn-bg);border:1px solid #fde68a;color:#92400e}
.shot{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
.shot a{font-size:12px;color:#4338ca;text-decoration:none;border-bottom:1px dashed #c7d2fe}
.foot{color:#94a3b8;font-size:12px;padding:22px 0 0;border-top:1px solid var(--line);
      margin-top:26px}
@media(max-width:900px){
  .wrap{padding:0 16px}.replay{grid-template-columns:1fr}
  .timeline{max-height:320px;border-right:0;border-bottom:1px solid var(--line)}
  .two-h{grid-template-columns:1fr}.two-h>div+div{border-left:0;border-top:1px solid var(--line)}
  .io{grid-template-columns:64px minmax(0,1fr)}
  .hero{padding:34px 0 24px}.stats{gap:14px 26px}
}
</style>
</head>
<body>
<header class="hero">
  <div class="wrap">
    <div class="eyebrow">combine_agent / step-by-step trace</div>
    <h1>大模型主答，<em>规则打下手</em></h1>
    <p class="lede">检索、分片、读材料、查表、校验都只负责把材料准备好。是否计算由主模型规划，
      DuckDB 只读执行；最终答案由主模型依据证据和计算结果写出，并逐句标注引用。</p>
    <div class="flow">
      <span class="box">问题</span><span class="arw">→</span>
      <span class="box">路由 / 导航</span><span class="arw">→</span>
      <span class="box">分片 + 覆盖</span><span class="arw">→</span>
      <span class="box">证据包 + 表格目录</span><span class="arw">→</span>
      <span class="box llm">LLM plan</span><span class="arw">→</span>
      <span class="box tool">DuckDB calc</span><span class="arw">→</span>
      <span class="box llm">LLM answer</span><span class="arw">→</span>
      <span class="box">引用校验</span>
    </div>
    <div class="stats" id="heroStats"></div>
  </div>
</header>
<div class="casebar"><div class="wrap" id="caseTabs"></div></div>
<main class="wrap">
  <section class="panel">
    <div class="panel-body">
      <div class="question" id="caseQuestion"></div>
      <div class="meta" id="caseMeta"></div>
      <div id="caseBanner"></div>
      <div class="answer-box" id="caseAnswer"></div>
      <div class="answer-note" id="answerNote"></div>
      <div class="metrics" id="caseMetrics"></div>
    </div>
  </section>

  <section class="panel" id="calcPanel">
    <div class="panel-head">
      <h2>计算过程</h2>
      <span class="sub">LLM 提出查询 → DuckDB 只读、参数化执行 → 算式与来源写回材料</span>
    </div>
    <div class="panel-body" id="calcBody"></div>
  </section>

  <section class="panel" id="evPanel">
    <div class="panel-head">
      <h2>证据包 · 喂给 LLM 的事实材料</h2>
      <span class="sub">E 编号只在这份材料内有效；答案里的 [E#] 会被机械回查</span>
    </div>
    <div class="panel-body" id="evBody"></div>
  </section>

  <section class="panel">
    <div class="panel-head">
      <h2>逐步流程 · 每一步的输入与产出</h2>
      <span class="sub">点击左侧节点；紫色=主模型，橙色=DuckDB，青色=规则/检索，绿色=校验</span>
    </div>
    <div class="replay">
      <div class="timeline" id="timeline"></div>
      <div class="inspector" id="inspector"></div>
    </div>
  </section>

  <footer class="foot">
    静态回放页：数据来自 <code>reports/demo-llm-*.json</code>，不依赖后端服务。
    数据时间 __STAMP__。
  </footer>
</main>
<script>
const DEMO = __DATA__;
const CASES = DEMO.cases;
const META = {
  scope:   ["确定范围", "rule",  "确定回答哪一篇（或哪几篇）：显式 doc_id 优先，否则走多文档路由。"],
  ingest:  ["载入语料", "rule",  "读取 blocks.jsonl / document.json / 资产，统计块、章节与 token。"],
  toc:     ["章节树",   "rule",  "还原标题栈，给检索、分片和覆盖断言提供坐标。"],
  navigate:["候选导航", "rule",  "FTS5 BM25 + 术语/改写 + RRF 找候选章节；汇总题强制升级全读。"],
  shard:   ["分片与覆盖", "rule","按章节切片并断言覆盖：无空洞、无重叠、无漏块。"],
  table:   ["表格目录", "rule",  "把 MinerU 表格展开成 DuckDB 目录；LLM 只看到目录，不直接碰 SQL。"],
  read:    ["材料读取", "rule",  "在 token 预算内读取正文，抽取可引用的证据句。"],
  prefilter:["词法预筛","check", "零成本先筛：逐字引用/数字冲突能直接判定，减少模型复核。"],
  verify:  ["证据核验", "check", "逐字 / 数字核验证据，记录 verified / rejected / uncertain。"],
  llm_plan:["LLM 规划计算","llm", "主模型阅读证据包和表格目录，决定是否需要精确计算，提出只读查询。它不写最终答案。"],
  calc:    ["DuckDB 计算","tool", "只读、参数化执行 LLM 请求；返回操作数、算式、表格与页码。"],
  llm_answer:["LLM 作答","llm", "主模型只依据 EVIDENCE 与 CALCULATIONS 回答，逐句标注 [E#] / [C#]。"],
  synthesize:["合成与来源","check","记录 answer_source；只有 LLM 不可用或输出不可解析时才退回抽取式兜底。"],
  coverage:["覆盖断言", "check", "机械校验读过的块与分片是否覆盖全部计划范围。"],
  compact: ["上下文压缩", "check", "对话历史超过阈值时压缩成四段检查点；未触发时保持原样。"]
};
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g,
  c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmtMs = n => n == null ? "—" : (n >= 1000 ? (n/1000).toFixed(2)+" s" : n.toFixed(1)+" ms");
const short = (s,n=84) => { s=String(s||""); return s.length>n ? s.slice(0,n-1)+"…" : s; };
const pct = v => v == null ? "—" : (v*100).toFixed(1)+"%";
let current = 0, currentStep = null;

function tagText(text){
  return esc(text || "").replace(/\[([EC]\d+)(?:\s*[,，]\s*[EC]\d+)*\]/g,
    m => m.replace(/\b([EC]\d+)\b/g, '<span class="ref">[$1]</span>'));
}
function statusDot(s){ return s === "succeeded" ? "" : (s === "partial" ? " partial" : " failed"); }
function statusPill(s){
  const cls = s === "succeeded" ? "ok" : (s === "partial" ? "warn" : "");
  return `<span class="pill ${cls}">status · ${esc(s||"—")}</span>`;
}
function renderHero(){
  const total = CASES.length;
  const partial = CASES.filter(c => c.data.status !== "succeeded").length;
  const llmCase = CASES.filter(c => c.data.answer_source === "llm").length;
  const totalMs = CASES.reduce((a,c) => a + (c.data.elapsed_ms||0), 0);
  const planMs = CASES.reduce((a,c) => a + ((c.data.llm?.plan?.ms)||0), 0);
  document.getElementById("heroStats").innerHTML = [
    [total, "个真实问题"],
    [llmCase + "/" + total, "由 LLM 作答"],
    [partial, "partial / 缺口"],
    [(totalMs/1000).toFixed(1)+"s", "总耗时"],
    [(planMs/1000).toFixed(1)+"s", "LLM plan 耗时"]
  ].map(([n,l]) => `<div class="stat"><div class="n">${n}</div><div class="l">${l}</div></div>`).join("");
}
function renderTabs(){
  document.getElementById("caseTabs").innerHTML = CASES.map((c,i) =>
    `<button class="case-tab ${i===current?'on':''}" data-i="${i}">
      <span class="dot${statusDot(c.data.status)}"></span>${esc(c.label)}
      <span style="font-family:var(--mono);font-size:11px;opacity:.65">${(c.data.elapsed_ms/1000).toFixed(1)}s</span>
    </button>`).join("");
  document.querySelectorAll(".case-tab").forEach(b => b.onclick = () => {
    current = +b.dataset.i; currentStep = null; renderCase();
  });
}
function renderCase(){
  const c = CASES[current], d = c.data;
  document.querySelectorAll(".case-tab").forEach((b,i)=>b.classList.toggle("on",i===current));
  document.getElementById("caseQuestion").textContent = d.question;
  const docs = d.documents || [];
  document.getElementById("caseMeta").innerHTML = [
    statusPill(d.status),
    `<span class="pill llm">answer_source · ${esc(d.answer_source||"—")}</span>`,
    `<span class="pill">mode · ${esc(d.mode||"—")}</span>`,
    `<span class="pill">${d.multi_doc ? "multi-doc" : "single-doc"}</span>`,
    `<span class="pill">${(d.doc_ids||[]).length} 篇文档</span>`,
    `<span class="pill">${d.calculations?.length||0} 次计算</span>`,
    `<span class="pill">${Object.keys(d.llm?.evidence_tag_meta||{}).length} 条证据</span>`
  ].join("");
  document.getElementById("caseBanner").innerHTML = d.degraded_reason ?
    `<div class="banner warn"><b>降级原因：</b>${esc(d.degraded_reason)}</div>` : "";
  document.getElementById("caseAnswer").innerHTML = tagText(d.answer || "（无答案）");
  const plan = d.llm?.plan||{}, ans = d.llm?.answer||{};
  document.getElementById("answerNote").innerHTML =
    `模型 <b>${esc(d.llm?.model||"—")}</b> · plan ${fmtMs(plan.ms)} · answer ${fmtMs(ans.ms)} · ` +
    `两段调用共 ${((plan.usage?.total_tokens||0)+(ans.usage?.total_tokens||0)).toLocaleString()} tokens。` +
    `答案里的 <span class="ref">[E#]</span> 是证据句，<span class="ref">[C#]</span> 是 DuckDB 计算结果。`;
  const cov = d.coverage || {};
  document.getElementById("caseMetrics").innerHTML = [
    [fmtMs(d.elapsed_ms), "端到端耗时"],
    [(plan.usage?.prompt_tokens||0).toLocaleString(), "plan prompt tokens"],
    [(ans.usage?.prompt_tokens||0).toLocaleString(), "answer prompt tokens"],
    [cov.read_share == null ? "—" : pct(cov.read_share), "读取占比"],
    [(cov.planned_tokens||0).toLocaleString(), "计划 token"],
    [docs.map(x=>x.blocks).filter(x=>x!=null).reduce((a,b)=>a+b,0) || "—", "总块数"]
  ].map(([v,k]) => `<div class="metric"><div class="v">${v}</div><div class="k">${k}</div></div>`).join("");
  renderCalcs(d);
  renderEvidence(d);
  renderTimeline(d);
}
function renderCalcs(d){
  const calcs = d.calculations || [];
  const body = document.getElementById("calcBody");
  if (!calcs.length){
    body.innerHTML = `<div class="empty">本轮 LLM 判断<b>不需要数值计算</b>，因此没有 DuckDB 调用。最终答案直接引用证据句。</div>`;
    return;
  }
  body.innerHTML = `<div class="calc-grid">` + calcs.map(c => {
    const ok = !!c.ok, req = c.request || {};
    let operands = "";
    if (c.operands && c.operands.length){
      operands = c.operands.map(o => {
        const name = o.dataset || o.doc_id || "?";
        const val = o.ok ? esc(o.value) : "<span class='err'>缺失</span>";
        return `<div class="op">${esc(name)} → <b>${val}</b>${o.source?` <span class="src">source: ${esc(o.source)}</span>`:""}</div>`;
      }).join("");
    }
    if (c.partial) operands += `<div class="op">仅一篇有值：${esc(c.partial.doc_id)} → <b>${esc(c.partial.value)}</b></div>`;
    return `<div class="calc ${ok?"":"fail"}">
      <div class="top"><span class="cid">${esc(c.id)}</span>
        <span class="tool">${esc(c.tool)}</span>
        <span class="pill ${ok?"ok":"warn"}">${ok?"ok":"failed"}</span></div>
      ${c.expression?`<div class="expr">${esc(c.expression)}</div>`:""}
      ${operands}
      ${c.error?`<div class="err">error: ${esc(c.error)}</div>`:""}
      ${c.source?`<div class="src">来源：${esc(c.source.table_id)} · p${esc(c.source.page)} · ${esc(c.source.caption||"")}</div>`:""}
      <details class="box"><summary>LLM 原始请求 / 执行返回</summary><div class="inside">
        <pre class="mini">${esc(JSON.stringify(req,null,2))}</pre>
        <pre class="mini">${esc(JSON.stringify(c.result || c,null,2))}</pre>
      </div></details>
    </div>`;
  }).join("") + `</div>`;
}
function renderEvidence(d){
  const meta = d.llm?.evidence_tag_meta || {};
  const used = new Set((d.llm?.citation_check?.used_in_text)||[]);
  const tags = Object.keys(meta).sort((a,b)=>+a.slice(1)-+b.slice(1));
  const body = document.getElementById("evBody");
  if (!tags.length){ body.innerHTML = `<div class="empty">没有证据标签。</div>`; return; }
  body.innerHTML = `<div class="ev-head">
    <span class="sub">共 <b>${tags.length}</b> 条，其中 <b>${used.size}</b> 条在答案中被引用。点击上下文展开原文。</span>
    <span class="pill llm">E1 … E${tags.length}</span></div>
    <div class="ev-grid">` + tags.map(t => {
      const m = meta[t] || {};
      return `<div class="ev ${used.has(t)?"used":""}">
        <div class="tag">[${esc(t)}] ${used.has(t)?`<span class="pill ok" style="font-size:10px;padding:1px 6px">已引用</span>`:""}</div>
        <div class="where">${esc(m.doc_title||m.doc_id||"")} · p${esc(m.page)} · ${esc(m.section_id||"")}</div>
        <div class="quote">“${esc(m.quote||"")}”</div>
        <details><summary>上下文 / 核验</summary>
          <div class="ctx">${esc(m.context||"（无）")}</div>
          <div class="src">${esc(m.evidence_id||"")} · ${esc(m.verification||"unverified")}</div>
        </details>
      </div>`;
    }).join("") + `</div>`;
}
function renderTimeline(d){
  const steps = d.trace || [];
  document.getElementById("timeline").innerHTML = steps.map((s,i) => {
    const [label,kind] = META[s.node] || [s.node,"rule"];
    return `<button class="tstep ${currentStep===i?'on':''}" data-i="${i}">
      <span class="idx">${String(i+1).padStart(2,"0")}</span>
      <span><span class="nm"><span class="kind ${kind}"></span>${esc(label)}</span>
      <span class="tl">${esc(s.node)} · ${esc(short(s.tool,30))}</span></span>
      <span class="ms">${fmtMs(s.ms)}</span></button>`;
  }).join("");
  document.querySelectorAll(".tstep").forEach(b => b.onclick = () => {
    currentStep = +b.dataset.i; renderTimeline(d); renderInspector(d);
  });
  if (currentStep == null || !steps[currentStep]){
    const i = steps.findIndex(s => s.node === "llm_plan");
    currentStep = i >= 0 ? i : 0;
    renderTimeline(d);
  }
  renderInspector(d);
}
function row(k,v){ return `<div class="k">${esc(k)}</div><div class="v">${v}</div>`; }
function val(v){
  if (v == null || v === "") return `<span style="color:#94a3b8">—</span>`;
  if (v && typeof v === "object" && !Array.isArray(v) && typeof v.html === "string") return v.html;
  if (Array.isArray(v) && v.every(x => typeof x !== "object"))
    return `<div class="chips">${v.map(x=>`<span class="chip">${esc(x)}</span>`).join("")}</div>`;
  if (typeof v === "object") return `<pre class="mini">${esc(JSON.stringify(v,null,2))}</pre>`;
  return esc(v);
}
function ioTable(title, pairs){
  pairs = pairs.filter(([k,v]) => v !== undefined);
  if (!pairs.length) return "";
  return `<div class="io"><div class="h">${title}</div><div class="h"></div>` +
    pairs.map(([k,v])=>row(k,val(v))).join("") + `</div>`;
}
function promptBox(label, text){
  if (!text) return "";
  return `<details class="box"><summary>${esc(label)} · 完整原文 (${text.length.toLocaleString()} 字符)</summary>
    <div class="inside"><pre>${esc(text)}</pre></div></details>`;
}
function rawBox(label, text, parsed){
  if (!text && !parsed) return "";
  return `<details class="box" open><summary>${esc(label)} · 模型原始输出</summary><div class="inside">
    ${text?`<pre>${esc(text)}</pre>`:""}
    ${parsed&&Object.keys(parsed).length?`<div class="src">解析后的 JSON</div><pre class="mini">${esc(JSON.stringify(parsed,null,2))}</pre>`:""}
  </div></details>`;
}
function candidateList(cands){
  if (!Array.isArray(cands) || !cands.length) return "—";
  return `<div class="chips" style="flex-direction:column;align-items:flex-start;gap:4px">` +
    cands.slice(0,8).map(c => `<span class="chip" style="white-space:normal">${esc(c.title||c.section_id)} · hits ${esc(c.hits)} · ${esc(c.tokens)} tok</span>`).join("") +
    `</div>`;
}
function renderInspector(d){
  const s = (d.trace||[])[currentStep];
  const box = document.getElementById("inspector");
  if (!s){ box.innerHTML = `<div class="empty">没有 trace。</div>`; return; }
  const [label,kind,desc] = META[s.node] || [s.node,"rule",""];
  const det = s.detail || {};
  const plan = d.llm?.plan||{}, ans = d.llm?.answer||{};
  let input = [], output = [], extra = "";
  if (s.node === "scope"){ input=[["问题",d.question]]; output=[["scope",det.doc_ids],["文档",det.doc]]; }
  else if (s.node === "ingest"){ input=[["语料",d.documents?.map(x=>x.doc_id)]]; output=[["documents",det.documents],["blocks",det.blocks],["tokens",det.tokens],["tokenizer",det.tokenizer]]; }
  else if (s.node === "toc"){ input=[["文档",d.doc_ids]]; output=[["章节数",(det.toc||[]).length],["目录",det.toc]]; }
  else if (s.node === "navigate"){
    input=[["问题",det.question],["检索词",det.terms],["问题类型",det.qtype]];
    output=[["backend",det.backend],["dense",det.dense_status],["arms",det.arms],
            ["候选章节",{html:candidateList(det.candidates)}]];
  }
  else if (s.node === "shard"){
    input=[["文档",det.doc_id],["策略",det.policy]];
    output=[["fallback",det.fallback],["shards",det.shards],["blocks",det.blocks],["core_tokens",det.core_tokens],["coverage",det.coverage]];
  }
  else if (s.node === "table"){
    input=[["文档",det.doc_ids],["模式",det.mode]];
    output=[["表格数",det.catalog],["目录字符数",det.catalog_chars]];
    extra = promptBox("表格目录（LLM 看到的全部表格信息）", det.catalog_text);
  }
  else if (s.node === "read"){
    input=[["文档",det.doc_id],["说明",det.mode_note]];
    output=[["证据数",det.evidence],["抽取的陈述",det.claims]];
  }
  else if (s.node === "prefilter"){
    input=[["候选陈述",det.total]]; output=[["lexical",det.lexical],["minicheck",det.minicheck],["nli",det.nli],["送 LLM",det.sent_to_llm],["复核减少",det.llm_review_reduction],["模型状态",det.model_status]];
  }
  else if (s.node === "verify"){
    input=[["文档",det.documents]]; output=[["verified",det.verified],["rejected",det.rejected],["uncertain",det.uncertain],["LLM 复核",det.llm_reviewed],["verdicts",(det.verdicts||[]).slice(0,6)]];
  }
  else if (s.node === "llm_plan"){
    input=[["问题",det.question],["证据包字符",det.evidence_chars],["证据标签",det.evidence_tags],["表格目录字符",det.catalog_chars]];
    output=[["reason",det.reason],["requested",det.requested],["usage",det.usage],["error",det.error]];
    extra = promptBox("发送给主模型的 plan prompt", det.prompt) + rawBox("plan", det.raw, det.parsed);
  }
  else if (s.node === "calc"){
    input=[["LLM 请求",det.requests]];
    output=[["ok",det.ok],["failed",det.failed],["执行结果",det.results]];
    extra = `<details class="box" open><summary>算式（写回给 LLM 的计算材料）</summary><div class="inside"><pre>${esc((det.expression_lines||[]).join("\n")||"（无）")}</pre></div></details>`;
  }
  else if (s.node === "llm_answer"){
    input=[["问题",det.question],["计算标签",det.calculation_tags]];
    output=[["answer",det.parsed?.answer],["citations",det.parsed?.citations],["calculations_used",det.parsed?.calculations_used],["confidence",det.parsed?.confidence],["caveats",det.parsed?.caveats],["usage",det.usage],["引用校验",det.citation_check],["error",det.error]];
    extra = promptBox("发送给主模型的 answer prompt", det.prompt) + rawBox("answer", det.raw, det.parsed);
  }
  else if (s.node === "synthesize"){
    input=[["文档",det.documents]]; output=[["answer_source",det.answer_source],["degraded_reason",det.degraded_reason],["statements",det.statements],["per_doc",det.per_doc],["answer",det.answer]];
  }
  else if (s.node === "coverage"){
    input=[["文档",det.doc_id],["策略",det.policy]]; output=[["ok",det.ok],["planned_tokens",det.planned_tokens],["read_tokens",det.read_tokens],["read_share",det.read_share],["saved",det.saved],["blocks",det.blocks],["shards",det.shards],["fallback",det.fallback]];
  }
  else if (s.node === "compact"){
    input=[["触发原因",det.reason]]; output=[["triggered",det.triggered],["tokens_before",det.tokens_before],["tokens_after",det.tokens_after],["retained_messages",det.retained_messages],["mode",det.mode]];
  }
  const clean = {...det}; delete clean.prompt; delete clean.raw; delete clean.parsed;
  box.innerHTML = `
    <div class="insp-title"><span class="pill ${kind==='llm'?'llm':kind==='tool'?'tool':kind==='check'?'ok':'rule'}">${kind}</span>
      <h3>${esc(label)}</h3><span class="pill">${esc(s.node)}</span>
      <span class="pill">${fmtMs(s.ms)}</span>
      <span class="pill ${s.status==='ok'?'ok':'warn'}">${esc(s.status||'ok')}</span></div>
    <p class="insp-desc">${esc(desc)}</p>
    <div class="src" style="margin-bottom:10px">实现 / 工具：<b>${esc(s.tool||"—")}</b>${s.competitors?` · 竞品：${esc(s.competitors.join(" / "))}`:""}</div>
    ${ioTable("输入", input)}
    ${ioTable("输出", output)}
    ${extra}
    <details class="box"><summary>完整节点明细 JSON（去掉超长 prompt/raw）</summary>
      <div class="inside"><pre>${esc(JSON.stringify(clean,null,2))}</pre></div></details>`;
}
renderHero(); renderTabs(); renderCase();
</script>
</body>
</html>
"""


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="combine_agent.demo_page")
    p.add_argument("--reports", default="reports")
    p.add_argument("--out", default=None)
    args = p.parse_args(argv)
    reports = Path(args.reports).resolve()
    out = Path(args.out).resolve() if args.out else reports / "COMBINE-AGENT-LLM.html"
    print(json.dumps(build(reports, out), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())