---
name: document-flows
description: Use the Document Agent's flow layer (paper/textbook/finance/legal × qa/report/graph) to run grounded QA, cite-backed reports, knowledge graph builds, retrieval, provenance checks, and RSI metric gates.
---

文档服务 `http://127.0.0.1:8791`，每个 workspace 一个 Bearer token（`/root/dsh/docagent.env`，
0600）。工作空间 `web` 的 token 即桥接使用的那一份。以下 `$T`/`$B` 指 token 与
`http://127.0.0.1:8791/workspaces/web`。**不要绕过服务另写解析/生成脚本。**

## Flow 选择

- `GET $B/flows` 列出全部；`GET $B/flows/{flow_id}` 看 options 与节点。
- 领域 × 功能共 12 条：`paper|textbook|finance|legal` × `qa|report|graph`。
- 工作空间自定义：把 YAML 放进 `document_agent` 数据目录的 `flows/`（按 flow_id 覆盖内置）。

## 三种功能

### qa（文档问答）

```bash
curl -s -H "Authorization: Bearer $T" -H 'Content-Type: application/json' \
  -d '{"session_id":"default","question":"…","mode":"selected","version_ids":["v_…"],"flow":"paper-qa"}' \
  $B/tasks
# 轮询
curl -s -H "Authorization: Bearer $T" "$B/tasks/<id>?detail=false"   # status
curl -s -H "Authorization: Bearer $T" "$B/tasks/<id>"                # 结论+证据+覆盖
```

也可 `POST $B/flows/{flow_id}/tasks`（body 同上，flow 取自路径）。终态
`succeeded/partial/failed/cancelled/interrupted`。追问问沿用 `session_id`。
溯源：`GET $B/tasks/<id>/provenance`；指标：`GET $B/tasks/<id>/metrics?flow_id=paper-qa`。

### report（证据接地报告）

```bash
curl -s -X POST -H "Authorization: Bearer $T" -H 'Content-Type: application/json' \
  -d '{"version_ids":["v_…"],"question":"经营摘要","options":{}}' \
  $B/flows/finance-report/run          # 202 → {"report_id":"r_…","status":"pending"}
```

- 轮询 `GET $B/reports/<id>`（`pending/running/succeeded/failed/cancelled`）。
- Markdown：`GET $B/reports/<id>/markdown`；溯源+实时重验：`GET $B/reports/<id>/provenance`。
- 每条 claim 必须带精确引文；数字 claim 的数字必须出现在引文中，否则被丢弃
  （`metrics.claims_dropped` 可查）。
- 常用 options：`skip_sections`（正则数组）、`max_sections`、`section_tokens`、
  `min_section_tokens`、`verify`（默认 true，独立复核）。
- 聊天快捷方式：`/report [flow_id] <主题>`，默认 `paper-report`。

### graph（轻量知识图谱）

```bash
curl -s -X POST -H "Authorization: Bearer $T" -H 'Content-Type: application/json' \
  -d '{"llm_sections":0}' $B/versions/<vid>/graph/build
curl -s -H "Authorization: Bearer $T" "$B/versions/<vid>/graph?term=营业收入&limit=50"
curl -s -H "Authorization: Bearer $T" "$B/versions/<vid>/graph/stats"
```

- `llm_sections=0`：仅确定性层（章节树、定义、条款、表格事实、交叉引用），不碰模型。
- `llm_sections=6..8`：小模型按章节抽实体/关系，逐条要求精确引文，失败丢弃计 `rejected`。
- 节点 kind：`document/section/definition/clause/table/fact/block/entity`；
  边 type：`part_of/contains/defines/states/references` + 小写动词短语。
- 构建幂等：重建同版本只替换该版本。

## 检索

`GET $B/versions/<vid>/retrieve?q=<query>&k=12` — FTS5 trigram BM25 + 字面检索 RRF 融合；
配置 `DOCUMENT_EMBED_ENDPOINT` 时叠向量重排（`layers` 标明 `bm25/literal/dense`）。

## 指标与 RSI 门

```bash
curl -s -H "Authorization: Bearer $T" "$B/flows/paper-report/metrics?limit=20"
curl -s -X POST -H "Authorization: Bearer $T" -H 'Content-Type: application/json' \
  -d '{"thresholds":{"report":{"citation_coverage":0.9,"quote_integrity":1.0}},"window":20}' \
  $B/flows/paper-report/gate
```

`passed=false` 时 `failures` 逐条给 `kind.metric: actual < threshold`。

## 审计与运行时

- `GET $B/audit?limit=20[&action=flow.run]`
- `GET $B/runtime` — 主模型、有效上下文、已启用的 profile 路由与向量端点。

## 失败口径

- `401` token 错；`404` flow/报告/版本不存在；`400` 业务校验（如 qa flow 走 /run）；
  `415` 上传文件类型与扩展名不符；`503` 模型不可用。
- 模型不可用时：图谱确定性层与检索仍可用；报告会进入 `failed`，`result.error/reason` 说明原因。
- 报告/问答的答案只认原文证据；证据不足时明确说“未找到可验证原文依据”，不要补外部知识。
- 完整接口契约：`document_agent/INTERFACES.md`。