# document_agent 接口手册

本文档描述 DSH 文档智能体服务（`document_agent`）的全部对外接口：HTTP 端点、Flow 声明格式、
溯源清单格式、Python 模块 API 与部署环境变量。所有接口都建立在已有能力之上——
原文档读取链（`agent.py` / `evidence.py`）不变，新增接口是**附加式**扩展。

服务默认监听 `127.0.0.1:8791`，按工作空间（workspace）隔离数据，每个工作空间一个 Bearer token。

---

## 1. 总览

```
上传 PDF ──► Ingestion(PaperWeave/Paddle) ──► 不可变版本(blocks/sections/assets)
                                                    │
                 ┌──────────────────────────────────┼──────────────────────────────┐
                 │                                  │                              │
        Flow: qa（全量阅读）              Flow: report（证据接地报告）      Flow: graph（知识图谱）
        POST /tasks                       POST /flows/{id}/run               POST /flows/{id}/run
        /flows/{id}/tasks                 → /reports/{id}                     → /versions/{id}/graph
                 │                                  │                              │
         证据 evidence + 语料覆盖           claims + 逐句原文引文              nodes + edges
                 │                                  │                              │
         溯源 manifest(/tasks/{id}/provenance)  manifest(/reports/{id}/provenance)
                 └──────────────► 指标 metrics ◄───────────────────────────────┘
                                          │
                                  RSI 回归门 /flows/{id}/gate
```

三类功能（`function`）：

| function | 做什么 | 入口 |
|---|---|---|
| `qa` | 全量原文阅读 + 逐条证据校验的文档问答 | `POST /tasks`（带 `flow`）或 `POST /flows/{flow_id}/tasks` |
| `report` | 按章节抽取带精确引文的结论，生成可溯源 Markdown 报告 | `POST /flows/{flow_id}/run` → `GET /reports/{id}` |
| `graph` | 构建轻量知识图谱（章节树/定义/条款/表格事实/交叉引用，可选小模型增强） | `POST /flows/{flow_id}/run` 或 `POST /versions/{id}/graph/build` |

领域 × 功能共 12 个内置 Flow：`paper` / `textbook` / `finance` / `legal` × `qa` / `report` / `graph`
（见 §7）。

---

## 2. 认证与安全

### 2.1 工作空间 Bearer token

所有 `/workspaces/{workspace}/...` 端点要求请求头：

```
Authorization: Bearer <workspace-token>
```

- token 表来自环境变量 `DOCUMENT_AGENT_WORKSPACE_KEYS`（JSON map：`{"web": "…", "alice": "…"}`，
  各工作空间 token 必须互不相同）。
- 校验用常量时间比较（`hmac.compare_digest`）。
- 未通过：`401 {"detail": "invalid workspace credentials"}`。
- workspace 之间数据完全隔离（SQLite 行级 `workspace` 字段 + 独立 FTS 索引按 `version_id` 过滤）。

### 2.2 传输层加固（`security.py`）

- **上传嗅探**：读取前 64 字节，扩展名与 magic bytes 不符即 `415`：
  - `.pdf` 必须以 `%PDF-` 开头；
  - `.docx/.pptx/.xlsx` 必须以 `PK` 开头（zip 容器）；
  - `.html/.htm` 必须以 `<!doctype html|<html|<!--` 开头；
  - 其他扩展名放行，由解析器裁决。
- **响应头**：`X-Content-Type-Options: nosniff`、`Referrer-Policy: no-referrer`；
  `/workspaces/` 路径额外 `Cache-Control: no-store`（防中间缓存留存敏感产物）。

### 2.3 审计

每个写操作落一行 `audit_log`（见 §12），actor 取客户端 IP。审计是 append-only，
不含请求体原文，只含摘要字段（文件名、标题、flow_id、节点/边数量等）。

---

## 3. 通用约定

- Base path：`/workspaces/{workspace}`，下称 `prefix`。
- 请求/响应均为 JSON（上传为流式二进制 body；报告 Markdown 为 `text/markdown`）。
- 状态码：
  - `200` 正常；`201` 上传成功；`202` 异步任务/报告已受理；
  - `400` 参数/业务校验失败（`ValueError`）；`401` 认证失败；
  - `404` 资源不存在（`Missing`/`KeyError`）；`413` 超过上传字节上限；
  - `415` 文件类型不匹配；`503` 推理服务错误（`ModelError`）。
- 错误体统一 `{"detail": "<message>"}`。
- 时间戳为 UTC ISO-8601。

---

## 4. 文档摄入与读取

### 4.1 上传文档 `POST {prefix}/documents?filename=<name>[&doc_id=<id>]`

- Body：原始文件字节流（`application/octet-stream`）。
- `filename` 必填（1–255 字符）；`doc_id` 可选（同 doc_id 再上传即新版本）。
- 上限 `settings.max_upload_bytes`（默认 256 MiB），超限 `413`。
- 解析串行（`parser_slot` 信号量 1），PaperWeave 适配 PaddleOCR-VL / MinerU。
- 201 响应即版本对象（节选）：

```json
{
  "version_id": "v_…", "doc_id": "d_…", "title": "…", "status": "ready",
  "page_count": 12, "block_count": 210, "total_text_tokens": 18432,
  "content_hash": "…", "parser_version": "3.4.5",
  "quality": {"block_count": 210, "empty_block_fraction": 0.0, "ocr_used": true, "…": "…"}
}
```

- `status`：`ready`（无阻断问题）、`ready_partial`（有 `severity != "note"` 的
  问题，如缺页/空块）、`failed`。`issues[]` 每项含 `type/severity/note/block_ids`；
  **`severity: "note"` 只是提示，不再把版本降为 `ready_partial`**（例：
  `table_merge_repair_skipped`——PaddleOCR-VL 已输出完整 `<table>` HTML，
  MinerU 合并单元格的几何重排不适用，表格原样保留可读）。
  版本对象还带 `metadata.table_repair = {attempted, repaired, skipped}`。

### 4.2 其它读取接口（既有能力，未改动）

| 方法/路径 | 说明 |
|---|---|
| `GET {prefix}/documents` | 当前工作空间所有版本列表 |
| `GET {prefix}/documents/{doc_id}/versions` | 某文档的全部版本（含历史） |
| `POST {prefix}/documents/{doc_id}/archive` | 归档文档 |
| `GET {prefix}/versions/{version_id}/outline` | 章节大纲 |
| `GET {prefix}/versions/{version_id}/sections/{section_id}?offset=&limit=` | 分节读取块 |
| `GET {prefix}/versions/{version_id}/blocks/{block_id}` | 单块原文 |
| `GET {prefix}/versions/{version_id}/pages/{page}?dpi=200` | PDF 原版面 PNG（`page` 1 起，`dpi` 72–300，默认 200）；坐标与块 `bbox` 同一像素空间（200dpi），结果缓存在 `data/pages/<version>/<page>@<dpi>.png`；非 PDF 源或页越界 → 404 |
| `GET {prefix}/versions/{version_id}/search?term=` | 字面检索（最多 30 块） |
| `GET/PUT {prefix}/sessions/{session_id}/selection` | 会话选中版本（问答范围） |

---

## 5. 文档问答（qa）

### 5.1 提交任务 `POST {prefix}/tasks`（202）

请求体 `Question`：

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `question` | str | — | 必填，1–32000 字符 |
| `session_id` | str | `default` | 会话，用于继承选中版本与追问 |
| `mode` | enum | `auto` | `auto/selected/all/active/previous/current/current_and_history` |
| `doc_ids` / `version_ids` | list[str] | `[]` | 显式选择 |
| `uploaded` | list[str] | `[]` | 本轮新上传版本 id |
| `dimensions` | list[str] | `[]` | 指定关注维度 |
| `constraints` | dict | `null` | 约束（并入读取上下文） |
| `follow_up` | bool | `false` | 追问上一任务 |
| `review_all` | bool | `false` | 全量复核 |
| `flow` | str | `""` | Flow id（如 `paper-qa`）；仅 `function=qa` 的 Flow 可用 |

Flow 选项合并规则：只有当请求字段为空值（`None/""/[]/{}/False`）时才用 Flow 的 `options` 补位，
显式传值优先。

响应：

```json
{"task_id": "…", "flow_id": "paper-qa", "status_url": "/workspaces/web/tasks/<task_id>"}
```

### 5.2 专用端点 `POST {prefix}/flows/{flow_id}/tasks`（202）

与 5.1 相同 body，`flow` 取自路径，且 Flow 必须 `function=qa`，否则 `400`。

### 5.3 查询/控制

| 方法/路径 | 说明 |
|---|---|
| `GET {prefix}/tasks/{task_id}?detail=true` | 任务详情 + `coverage` + `jobs`；终态且带 flow_id 时自动记指标 |
| `GET {prefix}/tasks/{task_id}?detail=false` | 仅 `task_id`/`status`（轮询用） |
| `POST {prefix}/tasks/{task_id}/cancel` | 取消 |
| `GET {prefix}/tasks/{task_id}/coverage` | 语料覆盖明细 |
| `GET {prefix}/tasks/{task_id}/evidence` | 全部证据（`source_spans` 含 block_id/page/start/end/quote） |
| `GET {prefix}/tasks/{task_id}/evidence/{evidence_id}` | 单条证据 |
| `GET {prefix}/tasks/{task_id}/evidence/{evidence_id}/assets/{asset_id}` | 下载表格/图片资产 |
| `GET {prefix}/tasks/{task_id}/provenance?verify=true` | 由任务结果构造溯源清单并当场重验（§10） |
| `GET {prefix}/tasks/{task_id}/metrics?flow_id=paper-qa` | 由任务结果推导 QA 指标并记入该 flow（§11） |

任务终态：`succeeded / partial / failed / cancelled / interrupted`。

---

## 6. Flow 注册表

### 6.1 查询

| 方法/路径 | 说明 |
|---|---|
| `GET {prefix}/flows?domain=&function=` | 列出 Flow（可按 `domain` = `paper/textbook/finance/legal`，`function` = `qa/report/graph` 过滤） |
| `GET {prefix}/flows/{flow_id}` | 单个 Flow 完整描述 |

响应为 `describe()`：

```json
{
  "flow_id": "finance-report", "domain": "finance", "function": "report",
  "description": "财报报告：…",
  "options": {"skip_sections": ["^目录$"], "max_sections": 14, "section_tokens": 7000,
              "min_section_tokens": 25, "verify": true},
  "nodes": [{"id": "generate", "op": "report.generate", "needs": [], "config": {}},
            {"id": "verify", "op": "provenance.verify", "needs": ["generate"], "config": {}}],
  "metrics": ["citation_coverage", "quote_integrity", "sections_with_claims", "claims_dropped", "seconds"]
}
```

### 6.2 Flow YAML 声明格式

文件位置（按优先级，后者覆盖前者、按 `flow_id` 整条替换）：

1. 包内：`document_agent/flows/*.yaml`
2. 工作空间覆盖：`<settings.data_dir>/flows/*.yaml`

```yaml
flow_id: finance-report          # 必填，字符串
domain: finance                  # 必填，如 paper/textbook/finance/legal
function: report                 # 必填，qa | report | graph
description: 财报报告：…          # 可选
nodes:                           # 可选，流水线声明（描述性，节点按 needs 排序执行）
  - {id: generate, op: report.generate}
  - {id: verify, op: provenance.verify, needs: [generate]}
options:                         # 可选，运行参数，进入对应服务
  skip_sections: ["^目录$"]
  max_sections: 14
  section_tokens: 7000
  min_section_tokens: 25
  verify: true
metrics: [citation_coverage, quote_integrity, seconds]   # 可选，RSI 关注指标
```

允许的 `op`：`qa.task`、`report.generate`、`graph.build`、`graph.query`、`retrieve`、
`provenance.verify`。校验失败的 YAML 被跳过（不会阻塞服务启动）；未知 `flow_id` → `404`。

### 6.3 统一运行入口 `POST {prefix}/flows/{flow_id}/run`（202）

请求体 `FlowRun`：

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `version_ids` | list[str] | — | 必填，1–50 个版本；graph 必须恰好 1 个 |
| `question` | str | `""` | 报告标题 / 生成主题（report 必填更佳） |
| `options` | dict | `{}` | 覆盖 Flow 默认 options（浅合并） |

按 `function` 分派：

- `report` → 异步报告：`{"report_id": "r_…", "flow_id": …, "status": "pending", "status_url": …}`；
- `graph` → 同步构建：直接返回图谱统计（§8.1 响应结构）；
- `qa` → `400`（qa 走 §5 端点）。

---

## 7. 内置 Flow 一览

| flow_id | function | 关键 options |
|---|---|---|
| `paper-qa` | qa | `review_all=false`, `dimensions=[]` |
| `paper-report` | report | `max_sections=12`, `section_tokens=6000`, `min_section_tokens=30`, `verify=true`；跳过 references/bibliography/acknowledg/appendix/参考文献 |
| `paper-graph` | graph | `llm_sections=6`, `profile=small` |
| `textbook-qa` | qa | `review_all=false` |
| `textbook-report` | report | `max_sections=14`, `section_tokens=6000`, `min_section_tokens=30`；跳过 index/索引/习题答案/appendix/附录 |
| `textbook-graph` | graph | `llm_sections=8`, `profile=small` |
| `finance-qa` | qa | `review_all=false` |
| `finance-report` | report | `max_sections=14`, `section_tokens=7000`, `min_section_tokens=25`；跳过 目录/disclaimer/法律声明/审计报告 |
| `finance-graph` | graph | `llm_sections=6`, `profile=small` |
| `legal-qa` | qa | `review_all=true`（条款类逐条复核） |
| `legal-report` | report | `max_sections=16`, `section_tokens=7000`, `min_section_tokens=20`；跳过 目录/table of contents |
| `legal-graph` | graph | `llm_sections=8`, `profile=small` |

---

## 8. 知识图谱（graph）

### 8.1 构建 `POST {prefix}/versions/{version_id}/graph/build`

请求体 `GraphBuild`：

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `llm_sections` | int | `0` | 0 = 仅确定性层；1–32 = 用小模型抽取实体/关系的最多章节数 |
| `profile` | str | `small` | 模型路由 profile（见 §13.2） |
| `flow_id` | str | `""` | 指标归账用 flow id（默认 `graph`） |

响应（统计）：

```json
{
  "version_id": "v_…",
  "nodes": [{"kind": "document", "count": 1}, {"kind": "section", "count": 12},
            {"kind": "fact", "count": 140}, {"kind": "entity", "count": 18}],
  "edges": [{"type": "contains", "count": 160}, {"type": "states", "count": 140},
            {"type": "owns", "count": 7}],
  "node_total": 191, "edge_total": 310,
  "llm_sections": 6, "rejected": 2, "entities": 18, "relations": 7,
  "skipped": {"no_blocks": 0, "no_fit": 0, "no_result": 0, "error": 0, "retried": 0}
}
```

`skipped` 说明 LLM 层为何没发出请求：`no_blocks` = 章节块范围为空；
`no_fit` = 请求超出上下文预算（`effective_context - output_tokens - safety_tokens`）；
`no_result` = 模型返回不是 JSON 对象；`error` = 两次调用都失败；`retried` = 一次失败后用小号提示词重试成功。

构建是幂等的：重建同一版本会先清空该版本的图再写入（其它版本不受影响）。

### 8.2 确定性层（`kg.deterministic`）

| 节点 kind | 来源 | 说明 |
|---|---|---|
| `document` | 版本 | 根节点 |
| `section` | 章节 | 顶层 `part_of` → document；子节 `contains` 边 |
| `definition` | 正则 `定义为/是指/称为/is defined as/refers to` | 术语定义，带原文块与页码 |
| `clause` | 正则 `第X条/Article N/Section N` | 条款节点 |
| `table` | 表格块 | 每表一个节点 |
| `fact` | 表格单元格 | 行标签 · 列名 → 值，`states` 边；每表 ≤400、全文档 ≤3000 |
| `block` | table/figure/caption/footnote/equation | 结构块节点 |
| `entity` | 仅 LLM 层 | 带精确引文的实体 |

边类型：`part_of`、`contains`、`defines`、`states`、`references`（来自 `related_block_ids`），
LLM 层另加小写动词短语（`owns/reports/applies_to/…`）。

ID 规则（稳定、可重复）：

- 节点 `n_<fingerprint(version_id, kind, key)[:32]>`
- 边 `x_<fingerprint(version_id, src, type, dst, evidence_block_id)[:32]>`

### 8.3 LLM 增强层（`kg.llm_enrich`）

- 仅取有块范围的章节，按 token 数降序取前 `llm_sections` 个，每章一次请求。
  请求体随上下文自适应：每块字符上限 4000 → 2500 → 1500 → 1000 → 700，最后才减块数（20 → 10 → 5），
  直到通过 `context.fit()`（数据库里的块文本不变，截断只作用于送入模型的副本）。
- 强制 JSON `{entities:[{name,type,block_id,quote}], relations:[{source,type,target,block_id,quote}]}`。
- 逐条验证：`block_id` 必须在供给集合内且 `quote` 是块文本的**精确连续子串**（`find_quote`），否则丢弃并计入 `rejected`。
- 关系两端的 name 若未出现在实体列表，按需补 `entity` 节点。
- 首次请求若因输出截断/校验失败，自动用“至多 8 实体 + 8 关系”的提示词重试一次；`entities`/`relations` 统计的是去重后的节点/边数。
- 模型不可用时跳过增强层，确定性层照常产出（不阻塞）；跳过原因计入 `skipped`。
- 构建前若 `context.effective` 仍为 0（服务刚启动、还没跑过问答），先 `context.initialize()`；
  否则 `fit()` 会因预算未就绪而跳过全部章节。

### 8.4 查询

| 方法/路径 | 说明 |
|---|---|
| `GET {prefix}/versions/{version_id}/graph?term=&kind=&kinds=&node_id=&limit=` | 子图查询。`term` 模糊匹配 label/key；`kind` 过滤单一节点类型；`kinds`（逗号分隔）过滤多种类型，优先于 `kind`；`node_id` 返回该节点 + 关联边 + 边另一侧节点。节点默认按 `document → section → table → block → definition → clause → entity → 其它` 排序再按 label，`limit` 默认 200（≤1000） |
| `GET {prefix}/versions/{version_id}/graph/stats` | 仅统计（§8.1 去掉 LLM 计数字段） |

节点对象：

```json
{"node_id": "n_…", "version_id": "v_…", "kind": "fact", "key": "b12:3:2",
 "label": "营业收入 · 2024 年", "value": "1,234,567", 
 "metadata": {"block_id": "…", "page": 7, "row": 3, "column": "2024 年"}}
```

边对象：`{"edge_id": "x_…", "src": "n_…", "dst": "n_…", "type": "states", "evidence_block_id": "…", "metadata": {…}}`。

---

## 9. 检索（retrieve）

`GET {prefix}/versions/{version_id}/retrieve?q=<query>&k=12&dense=true`

三层混合排名，按 RRF 融合，`layers` 标明命中层：

1. **bm25**：SQLite FTS5 trigram 索引（CJK 自动 3-gram 切分），`bm25()` 排序；
2. **literal**：既有字面子串检索；
3. **dense**（可选）：`DOCUMENT_EMBED_ENDPOINT` 指向 OpenAI 兼容 `/v1/embeddings` 时生效，
   对词法候选重排（0.55·cos + 0.45·lexical）；未配置则静默跳过。

响应：

```json
{"query": "tracking detection", "dense_used": false, "dense_available": false,
 "blocks": [{"version_id": "v_…", "block_id": "…-b2", "score": 0.016667, "page": 1,
             "type": "text", "section_path": ["…"], "layers": ["bm25"], "text": "…"}]}
```

FTS 索引惰性回填（`storage.fts_refresh`），首次检索会自动建好，无额外运维步骤。

---

## 10. 报告（report）

### 10.1 生成

`POST {prefix}/flows/{flow_id}/run`（202）→ `{"report_id": "r_…", "status": "pending", "status_url": …}`

执行链（`report.py`）：每份报告开始时重新初始化模型上下文（`context.initialize`），
模型不可用则直接进入 `failed` 并给出 `result.error/reason`，不会静默产出空节。

1. **大纲**：确定性选节——按 `skip_sections` 正则跳过、`min_section_tokens` 过滤、`max_sections` 截断；
2. **逐节抽取**：每节一次请求，块预算 `section_tokens`（表格优先并允许 2× 预算），
   模型返回 `{claims:[{text, quotes:[{block_id,quote}]}], gaps:[]}`；
3. **校验**：引文必须精确匹配原文（`find_quote`）；数字型 claim 中的每个数字必须出现在其引文里
   （`number_keys`），否则整条丢弃计入 `claims_dropped`；
4. **可选独立复核**（`verify=true`）：`VERIFY_REPORT` 按 8 条一批送大模型逐条判定 `supported`，
   未通过者从章节中剔除；
5. **合成**：Markdown = 标题 + 章节 claims（每条附 `〔block_id · 第 N 页〕`）+ 原始表格整块保留 +
   引用块索引；同时写 `provenance.json`；
6. **落盘**：`<data_dir>/reports/<report_id>/report.md` 与 `provenance.json`。

### 10.2 报告 options

| 字段 | 默认 | 说明 |
|---|---|---|
| `skip_sections` | `[]` | 正则列表（不区分大小写），匹配章节标题即跳过 |
| `max_sections` | `12` | 最多处理章节数 |
| `section_tokens` | `6000` | 每节送模型的块 token 预算 |
| `min_section_tokens` | `30` | 过短章节跳过 |
| `verify` | `true` | 是否做独立复核 |

### 10.3 查询/控制

| 方法/路径 | 说明 |
|---|---|
| `GET {prefix}/reports?limit=50` | 报告列表（按时间倒序） |
| `GET {prefix}/reports/{report_id}` | 报告行：`status` + `request` + `result` |
| `POST {prefix}/reports/{report_id}/cancel` | 取消进行中的报告 |
| `GET {prefix}/reports/{report_id}/markdown` | 下载 `report.md`（`text/markdown`，`404` 表示未生成） |
| `GET {prefix}/reports/{report_id}/provenance?verify=true` | 返回清单 + 实时重验结果（§11） |

报告状态：`pending → running → succeeded | failed | cancelled`；服务重启时未完成的报告标为 `interrupted`。

`result.metrics` 字段：

| 指标 | 含义 |
|---|---|
| `sections` / `sections_with_claims` | 选节数 / 有结论的节数 |
| `claims` / `claims_dropped` | 保留结论数 / 被校验丢弃的候选数 |
| `tables` | 原始表格数 |
| `model_requests` / `seconds` | 请求次数 / 墙钟耗时 |
| `citation_coverage` | 带引文结论占比 |
| `verified_ratio` | 全部引文均验证通过（digest 一致）的结论占比 |
| `quote_integrity` | 所有引文逐字命中原文 |

---

## 11. 溯源清单（provenance manifest）

清单是自描述 JSON，可随原始文件交给第三方独立重验；`provenance.verify()` 只信不可变存储，不信清单本身。

### 11.1 格式（manifest v1）

```json
{
  "manifest_version": 1,
  "object_type": "report",            // "report" | "task"
  "object_id": "r_…",
  "workspace": "web",
  "documents": [{"doc_id": "d_…", "version_id": "v_…", "title": "…",
                 "content_hash": "…", "parser_version": "3.4.5", "page_count": 12}],
  "generator": {"model_id": "qwen3.5-35b-a3b", "model_revision": null,
                "flow_id": "finance-report", "parser": "paperweave"},
  "claims": [
    {"claim_id": "c1", "text": "2024 年营业收入为 1,234,567 元。",
     "citations": [{"version_id": "v_…", "block_id": "…-b12", "page": 7,
                    "start": 120, "end": 148, "quote": "2024 年营业收入 1,234,567 元",
                    "quote_verified": true}]}
  ],
  "checks": {"claims": 8, "claims_with_citations": 8, "quote_integrity": true,
             "verified": 8, "unsupported": []},
  "checks_digest": "sha256:…"
}
```

- `checks_digest` = `sha256(canonical_json(manifest 去掉 checks 与 checks_digest))`。
- `task` 清单由 `provenance.from_task` 从任务的 statements + evidence `source_spans` 生成。

### 11.2 重验

`GET …/provenance?verify=true` 返回：

```json
{"manifest": {…},
 "verification": {"valid_digest": true, "citations_checked": 8, "failures": [],
                  "passed": true}}
```

重验在深拷贝上进行：逐条 citation 用 `block["text"][start:end] == quote` 核对，
不一致时尝试在原文中重新定位该引文；最后重算 digest 与清单声明比对。
`passed = valid_digest && failures 为空`。

---

## 12. 指标与 RSI 回归门

### 12.1 记录时机

- QA 任务进入终态且带 `flow_id`：`GET /tasks/{id}` 首次读时记录（`rsi.task_metrics`）。
- 报告完成：记录 `metrics`（object_type=`report`）。
- 图谱构建：记录构建统计（object_type=`graph`）。
- 指标存储是 upsert（同 object_type+object_id 覆盖），窗口默认按时间倒序取近 N 条。

### 12.2 查询与门禁

| 方法/路径 | 说明 |
|---|---|
| `GET {prefix}/flows/{flow_id}/metrics?limit=50` | `{"flow_id", "summary", "rows"}`；summary 按 object_type 聚合均值（跳过 `seconds`/`model_requests`） |
| `POST {prefix}/flows/{flow_id}/gate` | 用最近 `window` 条指标对照阈值 |

Gate 请求体：

```json
{"thresholds": {"report": {"citation_coverage": 0.9, "quote_integrity": 1.0},
                "task": {"text_coverage": 0.98}},
 "window": 20}
```

响应：

```json
{"flow_id": "paper-report", "window": 20, "runs": 20,
 "summary": {"report": {"citation_coverage": 0.94, "quote_integrity": 1.0, "runs": 20}},
 "checks": [{"object_type": "report", "metric": "citation_coverage", "threshold": 0.9,
             "actual": 0.94, "passed": true}],
 "passed": true, "failures": []}
```

`passed=false` 时 `failures` 逐条给出 `kind.metric: actual < threshold`，可直接接 CI。
这是 RSI 的分流点：不同 Flow 声明不同 `metrics` 重点，优化器按 Flow 分别收敛。

### 12.3 QA 任务指标字段

`status / text_coverage / complete_input / statements / verification_rejections / issues`。

---

## 13. 运行时与模型槽位

### 13.1 `GET {prefix}/runtime`

```json
{"model_id": "qwen3.5-35b-a3b", "effective_context": 8192,
 "vision": false, "embed_endpoint": false}
```

当前设计不再使用 `DOCUMENT_MODEL_ROUTES`（单槽分时），因此通常没有 `routes` 字段；
`model_id` 是统一端点名，真实权重看 `/models/status` 的 `weights`。首次调用 `/runtime`
时若模型上下文尚未初始化会惰性初始化（`effective_context` 由主模型服务上限与配置取最小值）。

### 13.2 模型槽位（单卡分时，`docmodel.sh`）

单卡 RTX 6000D 上**同一时刻只驻留一个 Qwen 模型**（35B / 27B / 4B 三选一），
由 `/root/dsh/docmodel.sh use <name>` 负责停旧起新；PaddleOCR-VL（`:8017`，
util 0.20）常驻。默认 35B。切换约 40–90 秒，期间 `:8010` 不可用。

- 三个权重都挂在 `:8010`、统一 served name `qwen3.5-35b-a3b`（= `settings.model_id`），
  因此换权重不需要重建 document_agent / DSH provider。
- 槽位显存 `util=0.70`（35B/27B/4B 同值）。实测 35B@0.70 + OCR@0.20 后余 ~10GiB，
  Paddle 版面模型可在 GPU 上初始化；24 页解析 57s，无 OOM。
- `DOCUMENT_MODEL_ROUTES` **已移除**：`profile`（`small`/`medium`）仅为兼容字段，
  实际全部走当前槽位模型（`runtime.py` 在无 `complete_as` 时忽略 profile）。
- 切换状态写在 `/root/dsh/active-model.json`（`active/target/status/updated/util/log`）。

### 13.3 模型槽位接口

`GET {prefix}/models/status`

```json
{"active": "35b", "target": "35b", "status": "ready",
 "updated": "2026-12-08T14:10:58+0800",
 "models": [
  {"name": "35b", "label": "35B FP8 主力", "weights": "Qwen3.5-35B-A3B-FP8",
   "model_id": "qwen3.5-35b-a3b", "active": true, "up": true,
   "status": "ready", "max_model_len": 65536},
  {"name": "27b", "label": "27B AWQ INT4", "weights": "Qwen3.8-27B-AWQ-INT4",
   "model_id": "qwen3.5-35b-a3b", "active": false, "up": false, "status": "idle"},
  {"name": "4b", "label": "4B INT4", "weights": "Qwen3.5-4B-AWQ-4bit",
   "model_id": "qwen3.5-35b-a3b", "active": false, "up": false, "status": "idle"}]}
```

`status` 取值：`ready | switching | failed | down`（当前行）/ `idle`（非当前行）。
`up` 由不读缓存的 `VLLMBackend.probe()` 决定，只对当前槽位有意义。
`weights` 才代表真实权重；`model_id` 三行相同是有意为之（统一端点）。

`POST {prefix}/models/select` `{"name": "35b|27b|4b"}` → `202 {"status":"switching","target":"27b"}`

- 已有任务/报告在跑（`pending|running|verifying|synthesizing`）→ `409`；
- 已在切换 → `409`；
- 目标即当前 → `200 {"status":"ready"}`；
- 切换脚本以 `setsid` 后台启动，接口立即返回；前端轮询 `/models/status`。
- 审计 action：`models.select`。

### 13.4 向量层

`DOCUMENT_EMBED_ENDPOINT`（如 `http://127.0.0.1:8020`）、`DOCUMENT_EMBED_MODEL`（默认 `bge-m3`）、
`DOCUMENT_EMBED_API_KEY`（可选）。未配置时检索只走词法层，`dense_available=false`。

---

## 14. 审计

`GET {prefix}/audit?action=&limit=200` → 最近审计行（倒序）：

```json
[{"id": 1, "workspace": "web", "at": "2026-12-08T02:38:02.667417+00:00",
  "actor": "127.0.0.1", "action": "graph.build", "object_type": "version",
  "object_id": "v_…", "detail": {"llm_sections": 0, "node_total": 4, "edge_total": 3}}]
```

已记录的 action：`document.ingest`、`task.submit`、`flow.task`、`flow.run`、
`graph.build`、`report.cancel`。`action` 参数可精确过滤。

---

## 15. Python 模块接口

包内新增模块都是纯函数/服务类，可脱离 HTTP 直接调用（测试、离线批处理、CI 复用）。

### 15.1 `storage.Store` 追加方法

| 方法 | 说明 |
|---|---|
| `audit(workspace, action, *, actor="workspace", object_type=None, object_id=None, detail=None)` | 追加审计行 |
| `audit_log(workspace, *, action=None, limit=200)` | 读审计 |
| `kg_clear(workspace, version_id)` / `kg_add(workspace, version_id, nodes, edges)` | 图写入（幂等 upsert） |
| `kg_nodes(workspace, version_id, *, term=None, kind=None, limit=200)` | 节点查询（label/key 模糊） |
| `kg_edges(workspace, version_id, *, node_id=None, types=None, limit=1000)` | 边查询 |
| `kg_stats(workspace, version_id)` | 节点/边计数 |
| `report_create(report_id, workspace, flow_id, request)` / `report_update(report_id, status, result=None)` / `report(workspace, report_id)` / `reports(workspace, limit=50)` | 报告行 |
| `metric_add(workspace, flow_id, object_type, object_id, metrics)` / `metrics(workspace, flow_id=None, limit=200)` | 指标 upsert/查询 |
| `fts_refresh(version_id)` | 惰性回填 `blocks_fts`（FTS5 trigram） |

### 15.2 新增模块

| 模块 | 公共 API |
|---|---|
| `kg` | `deterministic(store, ws, vid) -> (nodes, edges)`；`await build(store, ws, vid, *, context=None, pool=None, profile="small", llm_sections=8) -> stats`；`query(store, ws, vid, term=None, *, kind=None, node_id=None, limit=200)`；`llm_enrich(...)`；`table_rows(text)` |
| `report` | `ReportService(store, context, pool, settings)`：`submit(ws, flow_id, options, version_ids, question) -> report_id`；`await cancel(ws, rid)`；`await close()`；`outline` / `validate_section` / `verify_claims` / `compose` 供测试直调 |
| `provenance` | `build_manifest(*, object_type, object_id, workspace, documents, generator, claims)`；`from_task(store, ws, task)`；`verify(store, ws, manifest)`；`check_citation(store, ws, citation)`；`document_refs(store, ws, version_ids)` |
| `retrieval` | `search(store, ws, version_ids, query, k=12, *, dense=True) -> {query, dense_used, dense_available, blocks}` |
| `rsi` | `summarize(rows)`；`gate(store, ws, flow_id, thresholds, *, window=20)`；`task_metrics(store, ws, task_id)` |
| `routing` | `RoutingBackend(primary, routes)`：`complete_as(profile, messages, max_tokens)`、`describe()` |
| `flows` | `Flow.load(path)`、`FlowRegistry(settings)`：`list(domain, function)`、`get(flow_id)`、`describe()` |
| `security` | `identify(head, filename)`；`install_headers(app)`；`Headers` 中间件 |

### 15.3 对既有模块的最小改动

| 文件 | 改动 |
|---|---|
| `runtime.py` | `WorkerPool.call(..., profile=None)`；仅在传 `profile` 且后端有 `complete_as` 时走路由，否则原有路径 |
| `planning.py` | `make_plan(..., review_all=False, flow_id="", **selection)`；plan 增加 `flow_id` 字段 |
| `api.py` | 上述新端点；上传嗅探 + 审计；`Question.flow`；错误映射加 `KeyError: 404` |
| `schema.sql` | 追加 `audit_log/kg_nodes/kg_edges/reports/metrics` 表与 `blocks_fts` 虚表（不改旧表） |

---

## 16. 部署

### 16.1 环境变量（`/root/dsh/docagent.env`）

| 变量 | 必需 | 说明 |
|---|---|---|
| `DOCUMENT_MODEL_ENDPOINT` | 是 | 主模型 OpenAI 兼容端点（如 `http://127.0.0.1:8010/v1`） |
| `DOCUMENT_MODEL_ID` | 是 | 主模型 id |
| `DOCUMENT_MODEL_API_KEY` | 是 | 主模型 key |
| `DOCUMENT_TOKENIZER_PATH` | 是 | 本地 tokenizer 目录 |
| `DOCUMENT_AGENT_WORKSPACE_KEYS` | 是 | JSON map：workspace → bearer token |
| `DOCUMENT_PAPERWEAVE` | 是 | PaperWeave 可执行路径 |
| `DOCUMENT_MINERU` / `PADDLE_MINERU_*` | 解析器相关 | Paddle/MinerU 后端 |
| `DOCUMENT_MODEL_ROUTES` | 否 | profile 路由 JSON（§13.2） |
| `DOCUMENT_EMBED_ENDPOINT` / `_MODEL` / `_API_KEY` | 否 | 向量重排（§13.3） |

配置主体在 `/root/dsh/document-agent/config.toml`。

### 16.2 启停

```bash
# 启动（loopback 127.0.0.1:8791）
setsid nohup bash /root/dsh/run_document_agent.sh > /root/logs/docagent.log 2>&1 < /dev/null &
# 停止（只 SIGTERM）
pgrep -f "[d]ocument_agent --config" | xargs -r kill -TERM
# 健康：404 = 服务在线（无根路由）
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8791/
```

### 16.3 DSH 聊天桥接命令（`/root/dsh/dsh-document-bridge.mjs`）

| 命令 | 行为 |
|---|---|
| `/chat 问题` | 回到普通对话（不进文档链路） |
| `/doc 问题`（或直接附文档提问） | 上传附件入库 → 以选中/本聊天版本提交 QA 任务，答案附证据与页码 |
| `/compare 问题` | 把新附件与此前选中文档对比 |
| `/report [flow_id] 主题` | 上传（可选）→ `POST /flows/{flow_id}/run` → 轮询 `/reports/{id}` → 输出报告摘要（章节 claims + 块/页码 + 指标 + 溯源摘要 + Markdown 路径）；默认 `paper-report` |

桥接始终以 loopback `http://127.0.0.1:8791` + workspace `web` token 访问；
报告 Markdown 落在文档服务数据目录 `<data_dir>/reports/<report_id>/report.md`，
聊天里给出的是可复取路径而非附件。

### 16.4 快速验证

```bash
T=<workspace token>; B=http://127.0.0.1:8791/workspaces/web; H="Authorization: Bearer $T"
curl -s -H "$H" "$B/flows" | head -c 300
curl -s -H "$H" "$B/runtime"
curl -s -H "$H" "$B/versions/<vid>/retrieve?q=tracking&k=3"
curl -s -X POST -H "$H" -H "Content-Type: application/json" -d '{"llm_sections":0}' "$B/versions/<vid>/graph/build"
curl -s -X POST -H "$H" -H "Content-Type: application/json" -d '{"version_ids":["<vid>"],"question":"摘要"}' "$B/flows/paper-report/run"
curl -s -H "$H" "$B/audit?limit=5"
```

---

## 17. 限制与已知残留

- 报告流程当前统一走主模型（`_profile` 恒为 `large`）；小模型路由只接在图谱增强上。
- 图谱 LLM 层依赖可用的小模型 profile；不可用时不阻塞，确定性层照常。4B 已实测可用，
  但逐字引文合规率低于 35B（`rejected` 偏高），需要更强抽取时把 Flow 的 `profile` 改回大模型。
- 向量层未部署（bge-m3 未下载），`dense_available=false` 属预期状态。
- 表格事实上限 400/表、3000/文档，超出截断（统计中不含截断计数）。
- `checks_digest` 基于 canonical JSON；修改清单任何字段都会导致重验 `valid_digest=false`，这是设计口径。
- 单卡共享：35B FP8 `0.65` + PaddleOCR `0.20` + 4B `0.09`；4B 需 `--enforce-eager`
  且 `MAX_MODEL_LEN=8192`，否则 cudagraph/长上下文预分配会 OOM。
- 冒烟产生的历史报告（含一份空节报告）留在 metrics 窗口里，会短暂拉低 gate 均值；
  正式运行前可按 `window` 选择近期样本，或换用干净工作空间。