# docui-v2 · Demo V2 前端 + combine 问答后端（document_agent 回退）

把 `autodl-tmp/doc-agent-demo-v2`（纯静态 Demo，无构建）原样作为前端，
新增一个薄适配服务：**问答走 DSH 的 `combine_agent`**（语料就是
PaperWeave + PaddleOCR-VL 解析出的 `blocks.jsonl`），报告/上传/页面资产仍走
`document_agent`（`127.0.0.1:8791`，workspace `web`）。对外经 AutoDL 端口 **6008**：

    https://uu114338-gkrn4vuitiri70jvziuwgvdysldwpje3-85uh-429f3057.weste.seetacloud.com:8443/

本机（容器内）`http://127.0.0.1:6008/`。

## 文件

| 本地（`~/agent/cc/dsh-remote/docui-v2/`） | 远端（`/root/dsh/docui-v2/`） | 说明 |
| --- | --- | --- |
| `index.html` `styles.css` `v2.css` `i18n.js` | 同名 | Demo 静态资源（未改样式） |
| `app.js` | `app.js` | 已适配：任务列表来自 `TASKS`，问答/报告/上传走 `/api/*` |
| `server.py` | `server.py` | 适配服务：静态 + `/data.js` + `/api/*` |
| `qa/*.png` | — | 无头 Chrome 验收截图 |
| — | `cache/` | 每文档 DOC 缓存（块数/图节点数作 stamp）+ blocks bbox 索引 |
| — | `/root/dsh/run_docui_v2.sh` | 起服务包装（source `docagent.env` 后 exec） |

本地不再有可用的 `data.js`；远端 `data.js` 由服务动态生成（gzip，约 700KB vs 2.8MB 明文）。

## 服务端接口

- `GET /data.js` → `window.DOCS / DOCS_EN / TASKS`。每个 doc 字段与 Demo 契约一致：
  `docKey, key(domain), domain, name, pages, size, parse{...}, toc[[name,page]],
  html(空), sheets[{p,html}], struct, graph, qa[], report{}`。
  `sheets` 是逐页解析文本（块 `<p class="blk" id="<block_id>">`），供 PDF 栅格失败时回退。
  数据全部来自 `Store(Path("/root/dsh/document-agent-data"))`。
- `GET /api/page?v=&p=&dpi=` → 透传 `GET /versions/{id}/pages/{page}?dpi=`（PyMuPDF
  栅格化，`data/pages/` 缓存）。**bbox 与 200dpi 像素空间一致**，前端按
  `naturalWidth*200/dpi` 归一化后画证据框。
- `POST /api/ask {"docs":[...],"question"}`（也兼容旧的 `doc`）→ 多文档问答。
  默认后端 **combine_agent**：`docs` 里的 version id 经
  `/root/dsh/combine-corpus/doc_map.json` 映射成 combine 的 `doc_id`，在服务进程内
  调 `combine_agent.pipeline.Pipeline.ask`（后台线程 + 全局锁），`/api/ask/status`
  轮询到 `succeeded/partial` 后返回 `spec`：
  - `text`：combine 的 LLM 答案；`[E5]`/`[C1]` 标记转成前端可点的 `[[k]]`/`[[c1]]`
    （计算结果 `[[c1]]` 显示为“计算”徽标，点开同样跳到表格所在页）。
  - `cites`：combine 证据 `blk_*` 经各版本 `indexed_blocks.jsonl`
    回填成前端块 id（`v_…-bN`）、页码（1 基）、bbox（200dpi）和引文；
    `[E]` 证据按答案里出现顺序编号。
  - `trace`：combine 的 4 段真实节点（LLM 路由 / 分片阅读 / 定向复核 / 作答），
    耗时为实测毫秒；`secs` 用整条 ask 的 `elapsed_ms`。
  - 文档名标签：答案里的 `doc_<id>` 压成 `〔文档名…〕`（>24 字按标点截断）。
  - 回退：`DOCUI_QA_BACKEND=paper` 或某个 version 未进 doc_map 时，自动走原来的
    `document_agent` QA flow（`paper|textbook|finance|legal-qa`）。
- `POST /api/report/write {"docs":[...],"question"}` → 多文档报告；
  citations 的 bbox 由各文档 `blocks-*.json` 合并解析。
- `GET /api/asset?v=&a=` → 透传 `GET /versions/{v}/assets/{a}`（PDF 图表/表格截图）。
- 回退路径：`POST /api/ask {"doc","question"}`（combine 不可用时）→ 提交
  `{paper|textbook|finance|legal}-qa` 的 `POST /flows/{flow}/tasks`，返回
  `{task_id, trace[4]}`（provisional）。
- `GET /api/ask/status?id=` → `{status, stage 0..4, spec?, error?, detail?}`。
  `spec = {text, cites{1:{page,t,loc,quote,bbox,score}}, trace[[tool,lib,detail,ms,external]],
  secs, notFound, askNet:false, audit:null}`；`cites[k].t` 就是 `block_id`，
  页面 HTML 每块 `<p class="blk" id="<block_id>">`，点引文即高亮原文。
  阶段耗时按轮询间隔实测累积（`stage_ms`），不是假动画。
- `GET /api/report/outline?doc=` → `{outline}`（章节标题，已去重、去 Front matter/References）。
- `POST /api/report/write {"doc","question"}` → 提交 report flow，
  轮询 `GET /reports/{id}` 到终态；把 `sections[].claims[].citations` 转成
  `{title, body, cites, cov(ok|part|miss), note}`；返回 `metrics`（后端真实指标）。
  实测 8 节 ~49s（模型 48.75s，citation_coverage 1.0，quote_integrity true）。
- `POST /api/upload?filename=` → 原始字节透传 `POST /documents`，随后建确定性图谱、
  立即生成 DOC 返回 `{key, doc}`；前端把 doc 注入 DOCS 并切到该任务。
- `GET /api/models` → 透传 `/models/status`；前端模型 pill 显示当前槽位权重，
  例如 `Qwen3.5-35B-A3B-FP8 · 本地`。

## 前端适配要点（`app.js`）

- `state.tasks` 由 `window.TASKS` 生成；**TASKS 是启动时的示例对话快照**
  （`cache/seeds.json`），之后上传的文档只进 `DOCS`/文档库，不再生成新任务。
  每个任务可挂**多份文档**（`tt.docs[]` + `tt.docSel`），右栏「原文」顶部有文档切换 chip。
- **文档库**（左栏「文档库」）：列出 `DOCS` 全部文档，可搜索，点「加入对话」把文档
  追加到当前任务；上传的新文档也会进入库。任务与文档库解耦，刷新页面任务数不增长。
- **问答/报告全局串行队列**（`Q` + `runBusy`）：生成期间不再锁 UI，可以继续提问
  （占位气泡显示「排队中 · 第 N 位」并自动重编号）、切换模式/任务、继续上传；
  前一条完成（含打字机输出）后自动出队执行下一条。
- 原文视图默认**逐页 PDF 原图**（`/api/page`，150dpi 懒加载）；点引文在页图上按
  bbox 画高亮框（自动换算 200dpi 坐标），图片失败或手动切换时回退解析文本。
  右栏 TOC 限高滚动，避免遮住正文。
- **公式渲染**：内嵌 KaTeX 0.16.11（`vendor/katex/`，离线，无 CDN 依赖）；
  方程组（`$$…$$`）与答案中的 LaTeX 自动渲染，失败保持原文。
- 作答长度**按问题自适应**：普通问题 4 条 × ~150 字；「分别/哪些/列出/公式」等
  枚举问题放宽到每文档最多 4 条、总数最多 12 条（每条约 320 字内），并跨文档
  **轮转选取**，保证每篇文档都有陈述。文档 id 前缀（中英文）压缩成〔v_xxx〕。
- 问答一律优先用中文作答（提交时对中文问题附带语言指令）。
- `specOf(m)` 优先返回 `m.spec`（API 结果）；报告仍走 `d.report.sections`。
- `ask/runAnswer`：先 POST 提交，再轮询 `/api/ask/status`，按真实 stage 推进
  trace，最后打字机输出 `spec.text`；`m.qtext` 供“重新生成”。
- `reportOutline/reportWrite`：真实调用两个 API，报告正文同样打字机流式呈现；
  `rp-copy/rp-export` 复用 markdown 转换（`[[n]]` → `[pN]`）。
- `parseInto(tt,label,docKey,file)`：示例点击只看解析步骤；
  真实上传把 `File` 体 POST 到 `/api/upload`，步骤动画并行等待真实完成，
  完成后显示「已完成解析并入库：… N 页 · M 个结构元素 · 可直接提问或生成报告」。
- 图谱：`G.doc` 缓存键改为 `docKey`；实体图按度数取前 46 个节点（Demo 力导向是 O(N²)）；
  无实体图时回退结构层（document/section/table/block/definition/clause）。
- 联网按钮：本部署不接联网搜索，点击只提示「本地检索」；`askNet` 恒 false。

## 运维

```bash
ssh -p 19530 root@connect.weste.seetacloud.com
p=$(pgrep -f '^/root/dsh/venv/bin/python server.py$'); [ -n "$p" ] && kill -TERM $p
setsid nohup /root/dsh/run_docui_v2.sh >>/root/logs/docui-v2.log 2>&1 </dev/null &
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:6008/
```

启动时后台 `warm()`：给无图版本建确定性图；对实体数 <5 的版本做一次
`graph/build {llm_sections:6}` 增强（顺序执行，失败重试留给下次启动）。
缓存 stamp 含图节点数，增强完成后的下一次 `/data.js` 会自动重建。

## 已知边界（如实）

- 无联网检索；问答/报告仅基于库内原文证据。
- 图谱最多 46 节点（可读性上限，非全量图）；图标统计显示的是**展示用子图**规模。
- 页面视图为 PDF 逐页栅格（150dpi 懒加载）+ bbox 证据框；无 PDF 页（如 docx
  上传）或渲染失败时自动回退逐页解析文本。栅格缓存位于后端 `data/pages/`。
- 问答/报告是**全局单队列**：后端模型单槽，同时只跑一个；排队不会丢失，
  但总耗时是各条之和。
- 上传去重按内容哈希：同一文件重复上传复用同一 doc/version。
  **若该 doc 曾被 archive，再传相同字节会被后端 404 `document is unavailable`**
  （上游 dedupe 先命中归档文档）——测试后归档的上传文件同理。
- 仅桌面宽度设计（Demo 原始口径）。

## 验收（2026-12-08，无头 Chrome 1600×1000，公网 6008 URL）

- 首页 7 个任务、22 页正文、TOC 34 条；图谱 46 节点 / 49 边，类型 chips 正常。
- 问答（ChartX）真实作答，56 处引文 span，点引文高亮 `…-b119` 并显示标签；无 pageerror。
- 报告：outline 8 节 → 写入 84.6s（含前端流式），8/8 有原文支撑，58 条引文；
  cov 面板 8/8；截图 `qa/06..08`。
- 上传：临时 PDF → 新任务、1 页、1 结构元素、sys 文案为新版真实提示；
  验收后已 archive 并清缓存，库仍为 7 文档。
- 截图：`qa/01..10`；2026-12-08b 增 `qa/11-formula`（KaTeX 5 个公式）、
  `12-queue`（生成中切图谱，侧栏 2 份文档）、`13-multidoc`、`14-overlay`。

## 验收 2026-12-08b（新交互）

- 多文档：ChartX 会话内上传第二个 PDF → chip 2 个、侧栏「2 份文档」，两次
  `/api/ask` 请求体 `docs` 均含两个 version id；回答引文跨两文档（cites 含
  `v_260ad…` 与 `v_fb208…`）。
- 简要作答：两条答案正文 769 / 660 字（4 条陈述），旧版同题可达数千字。
- 排队：第一条运行时发第二条 → 出现「排队中 · 第 1 位」，随后自动启动；
  生成中切到图谱模式成功（`#gcanvas svg` 存在），未再出现「生成中禁止操作」。
- 公式：ChartX / SORT 文档方程组 5 个 `blk.eq` → 5 个 KaTeX 渲染节点
  （MathML 5），截图 `11-formula.png`。
- PDF 原文：22 页 `<img>` 全部加载（naturalWidth 1275）；引文点击生成
  `.hlbox`，页码与 bbox 对应（probe4: page 10）。
- 引文计数：只给入选的 ≤4 条陈述登记 `cites`（此前会把所有候选陈述的 span
  都算进去，出现「90 条原文引用」虚高）；单文档复测 6 条。
- 无 pageerror。多文档答案后端耗时约 100s（单槽 35B），排队时间另计。

## 验收 2026-12-08c（三文档公式枚举 + 文档名标签）

- 三文档同题「这三篇文档分别用了哪些公式」：后端 `partial`，`secs` 271–362s
  （读取 899 块 / 61 条候选陈述 / 80 条证据，单槽 35B + 其他会话并发）。
- 答案中文且完整：12 条陈述，按文档轮转分布 **4 / 3 / 3**（ChartX、EgoLife、
  Flash-VStream 各有陈述），引用 14 条；无「…」截断。
- 陈述中的文档前缀由原始 `文档 d_xxx (v_xxx)` 压缩为**文档名标签**
  `〔ChartX & ChartVLM…〕`（`short` 名，超过 24 字按冒号/空格截断）；未定项同样处理。
- KaTeX：答案内 `$…$` 公式正常渲染。
- 说明：证据缓存键包含问题文本，**同一文档换问题仍会整篇重读**；当前未启用
  `cache_evidence`，避免严格 revision 校验导致空命中。真正前置检索需要后端
  走 `retrieval.py` 的 BM25 路径（当前 flow 为 `full_coverage`，默认不调用）。

## 2026-12-08d 问答后端切到 combine_agent（DSH 最新链路）

用户定：**前端不动，问答后端换成 combine，解析用 Paddle 替代 MinerU。**
实现（`server.py` 单文件适配，不动 `app.js`）：

- 部署：`/root/dsh/workspace/combine_agent`（v1.0.0，本地
  `~/agent/DSH/workspace/combine_agent` 同源）；语料
  `/root/dsh/combine-corpus/papers/<version_id>` → 各 `document-agent-data/versions/`
  目录 symlink，`doc_map.json` 记录 `version_id → combine doc_id / title / dir`。
  这些目录就是 document_agent 用 **PaperWeave + `bin/paddle-mineru`** 解析出的
  `blocks.jsonl / document.json / original.pdf`，所以“Paddle 替代 MinerU”在解析侧
  本来就已经完成，combine 直接复用同一份语料。
- 启动环境（`/root/dsh/run_docui_v2.sh`，source `docagent.env` 后导出）：
  `COMBINE_LLM_BASE_URL=http://127.0.0.1:8010/v1`、`COMBINE_LLM_MODEL=qwen3.5-35b-a3b`
  （单槽名不变，切 27B/4B 也兼容）、`COMBINE_LLM_API_KEY`（取
  `DOCUMENT_MODEL_API_KEY`，不落盘、不打印）、`COMBINE_CORPUS`、`COMBINE_DENSE=off`、
  `COMBINE_PREFILTER=lexical`、`DOCUI_QA_BACKEND=combine`。
  服务进程内直接 `from combine_agent.pipeline import Pipeline`（语料加载 ~137ms，
  9 篇 / 11260 块），无需每问起子进程；问答用全局锁串行（与前端单队列一致）。
- 引用回填：combine 证据给的是 PaperWeave `blk_*`；`indexed_blocks.jsonl` 里有
  `parser_block_id → block_id(v_…-bN) / page / bbox`，据此回填前端 `cites`。
  实测 cite 1/2/3 分别落在 PDF 第 4/3/6 页的 bbox 上（`.hlbox` 的
  `data-p` 与样式坐标已核对）。
- 新上传：`upload_doc` 成功后 `combine_register()` 自动补 symlink + doc_map，
  并丢弃旧 Pipeline、**清 `combine_agent.corpus.load_corpus` 的 `lru_cache`**，
  下一次提问才看得到新文档（只丢 Pipeline 不清缓存会一直用旧 Corpus，踩过一次）。
  实测：2 页 PDF（Widget Yield）上传 → doc_map 10 条 → 首问 `KeyError doc_…`
  （缓存未清）→ 修后 answered（“93.7 percent”，cite 落第 1 页 bbox）。验收后已
  archive 并删 symlink/doc_map，库回到 9。上传仍走 document_agent →
  PaperWeave + Paddle，不另起解析通道。
- **上游小修**：`combine_agent/llm.py` 的 `_json()` 增加宽松兜底——模型常在 JSON
  字符串里输出未转义的 LaTeX 反斜杠（`\leq`、`\mathrm`），严格解析会整条失败并
  退化成抽取式答案。正则只转义非法转义序列（`\uXXXX` 仍按合法处理）。
  本机 `~/agent/DSH/workspace/combine_agent/llm.py` 与远端同一处已改。

实测（AutoDL 单槽 35B，无头 Chrome + 公网 6008 URL）：

- Flash-VStream「这篇文档用了哪些公式？」：`succeeded`，**2.8s**，3 条引用；
  答案含 AM-RoPE / $N_{Vtokens}\leq12000$，KaTeX 渲染 2 个公式；
  点第 1 条引用 → PDF 第 4 页右下角 bbox 高亮（截图 `qa/17`,`qa/18`）。
- 三文档同题（ChartX / EgoLife / Flash-VStream）：`succeeded`，**5.2s**，
  10 条引用（5/3/2），三篇文档名标签正确，中文、分文档小节。
- 表格计算：OC-SORT「MOT17 HOTA？」：**2.3s**，DuckDB 查表得 63.2，
  答案里 `[C1]` → `[[c1]]`（“计算”徽标），点开跳到表格页。
- 对比旧后端同题 84–362s（paper-qa 全文分片 + 多轮 LLM），延迟降一个量级。

已知边界（如实）：

- 远端的 MiniCheck / NLI / bge-m3 / tokenizer.json 都缺（doctor 显示 false），
  当前强制 `COMBINE_PREFILTER=lexical`、`COMBINE_DENSE=off`、token 计数回退
  `chars/3.6`；语义预过滤和 dense 融合未启用。
- 问答无流式阶段：combine 是同步链路，轮询期间只显示“combine 阅读中 · 已 Ns”，
  结束后一次性给 4 段真实 trace。
- 报告（`/api/report/*`）仍是 document_agent report flow，未切 combine。
- 9 篇语料里 `v_0bcad966…`/`v_d1b6a5d1…` 的标题是 `original`（上传时未命名），
  文档名标签会显示 `〔original〕`；`v_32c86d3d…` 只有 9 个块（原上传件是 md），
  该文档的 combine 答案常退化为抽取式。
## 2026-12-08e agent 循环 + 多轮上下文 + 联网 MVP + 上传提速

用户四点意见：①上传每次卡很久、②结构树只能看一篇、③回答以“片段不够”开场且
回答太快不满足“自己再去找”、④每次对话要把整段对话历史喂进去、超阈值按压缩策略
压缩、答案不能暴露内部材料。逐条实现：

### 上传提速：66.5s → 16.5s

- 根因是 `repair_pdf_tables`（PyMuPDF `page.find_tables()`）在 Paddle 文档上
  **54.6s/篇、3/3 unmatched、零收益**（MinerU 时代的表格几何补丁）。
- `document_agent/ingestion.py` 增加开关 `DOCUMENT_TABLE_REPAIR`；
  `run_document_agent.sh` 默认 `off`。重启后 `/proc/<pid>/environ` 已核实。
- 实测 13 页 2MB PDF：**16.5s**（此前 66.5s）。前端同时把假动画换成 XHR
  `upload.onprogress` 真实字节数 + “服务器解析中 · 已 Ns”。

### 结构树/图谱可选文档

- `app.js` 的 `docPicker` 从“原文栏 + ≥2 篇”扩到结构树与图谱视图；点击切换
  `tt.docSel`，不再强制跳原文栏。
- 前端契约没变（`/data.js`、`/api/*`），后端无改动。

### 多轮上下文与压缩

- 前端 `histFor(tt, upto)`：取当前消息之前的所有轮次；保留最近 **8 轮全文**
  （每轮 ≤1200 字），更早轮次压成“Q/A 各 220 字”摘要，总预算 6000 字；
  发送 `history:[{role,content}]`。`answerRun` 随 `/api/ask` 一起发。
- 后端 `submit_ask*` 收 `history`（≤24 条），转成 `compaction.Message` 传入
  `pipeline.ask(history=…)`；`pipeline.conversation_text()` 先走 combine 自带的
  **SmartDoc compaction**（`compaction.py`：context 32768 / threshold 0.7 /
  retain 2048 / summary 3072，确定性检查点四段），再脱去 `[E#]/[C#]` 编号，
  只作为“理解指代”的上下文（不进证据包）。
- 答案口吻：`ANSWER_PROMPT` 增加“对话历史只用于指代、不得取材”，并禁止出现
  「证据包/提供的片段/EVIDENCE/INVENTORY/检查点」等内部用语。

### agent 循环（`combine_agent/agent_loop.py`，默认 `COMBINE_ASK_MODE=agent`）

- ReAct 式 6 步：模型每步输出
  `{"action":"工具名","args":{…}}` 或 `{"action":"finish","answer":"…"}`；
  后端执行、观察回灌，模型自己决定“再找/换关键词/查表/联网/收束”。
- 工具就是我们的工具：`search_docs`（块级 BM25-lite）、`read_block`、
  `read_section`、`inventory`（公式/表/图计数+清单）、`table_lookup`（DuckDB）、
  `web_search`（Exa，仅联网时可用）。首轮先塞一条“初始检索”观察，重复调用会被
  跳过并提示换参数；步数耗尽会强制收尾一次。
- 结果契约与 pipeline 一致（`llm.evidence_tag_meta/citation_check`），前端
  `build_spec_combine` 直接把每步工具调用渲染成 trace（`步骤 N · 工具`，
  联网步骤带 `external=true`）。`COMBINE_ASK_MODE=pipeline` 可回退旧管道。

### 联网 MVP（Exa 公共 MCP，无 key）

- `combine_agent/websearch.py`：urllib 最小 streamable-HTTP MCP 客户端
  （initialize → notifications/initialized → `tools/call web_search_exa`），
  不依赖 `mcp` 包。只发送问题关键词，不发送文档原文或文件名。
- 两条用法：agent 循环内 `web_search` 工具（模型自取）；非 agent 路径或
  agent 未取到材料时，`server.py` 追加“联网补充（Exa 公开搜索，非文档证据）”。
- 前端 `toggleNet` 变成真开关：顶栏切换任务级联网；答案里的
  `enableNetRetry` 按钮会置 `online=true` 并原地重跑该问题。是否可联网还会
  写进 agent 的首条提示，模型据此决定是否调查文档外事实。

实测（AutoDL 单槽 35B）：

| 场景 | 结果 |
|---|---|
| 13 页 PDF 上传 | 16.5s（原 66.5s） |
| 三篇论文“各几个公式/表格” | succeeded 4.5s；17/20、9/5、3/5；4 步 trace（3×inventory） |
| 多轮“第二篇它和基线比提升多少” | succeeded 1.4s；+7.10%/+3.74%/+7.56%/+9.04%/+11.09%，引用正确 |
| TimeChat 消融关键组件 | succeeded 4.8s；search→read_section→作答，给出 3.0 vs 2.3 |
| 联网问（Qwen3.5 发布时间） | succeeded 7.8–25s；模型首步 `web_search`，答案带出处 URL + Exa 原文附录 |

已知边界：

- `/api/report/*` 未接 agent/联网（仍是 document_agent report flow）。
- 非 agent 回退路径（`DOCUI_QA_BACKEND=paper`）不带 history（该 flow 无会话参数）。
- 联网耗时取决于 Exa（实测 5–25s/次）；MCP 会话有时返回 `Mcp-Session-Id`
  头、有时不带，客户端已兼容。
- agent 循环的检索是本地轻量打分（不是 docpack FTS5），对中文问题依赖 CJK
  bigram；语料是英文论文，实际命中正常。

## 2026-12-08f 问答循环改为 DSH harness + skill + MCP 工具

用户要求：「立马改成 DSH 加 skill 的形式。但我们前端需要的东西都不能少」。
现在的问答不再由 `server.py` 进程内的 ReAct 循环驱动，而是把 AutoDL 上已部署的
DeepSeek harness（`dsh`，本地 vLLM 35B）当 agent 运行时，工具通过 MCP 暴露。

### 链路

```
浏览器 /api/ask
 └ server.py  combine_worker（全局单队列，模型单槽）
    └ dsh_ask()
       1. 写本次 run：/root/dsh/docui-runs/<task_id>/{meta.json,current.json}
       2. /root/dsh/run_dsh_headless.sh "<任务文本>"
            source env.sh → cd /root/dsh/workspace → dsh --profile headless
       3. DSH 里：docui-qa skill 指导流程；工具 = mcp__docui__*
             MCP server = docui_mcp.py（stdio，JSON-RPC 逐行；随 DSH 启停）
       4. 读 final.json / sources.jsonl / steps.jsonl / web.txt
       5. S 编号 → E 编号，转成 build_spec_combine 既有契约
    └ 失败回退：combine_agent.agent_loop（进程内 ReAct）→ pipeline.ask
```

### 文件与配置

| 位置 | 作用 |
|---|---|
| `docui_mcp.py` | MCP server：`list_documents` / `search_docs` / `read_block` / `read_section` / `inventory` / `table_lookup` / `web_search` / `finalize`；每次调用写 `steps.jsonl`，每条来源写 `sources.jsonl`，联网文本写 `web.txt`，`finalize` 写 `final.json` |
| `dsh-headless.patch.yml` → `/root/dsh/home/profiles/headless/cordis.patch.yml` | 用 `insert:` 追加 `@deepseek-ai/dsh-mcp-client`（serverName `docui`，stdio，`command=/root/dsh/venv/bin/python`，`args=[docui_mcp.py]`，`cwd=/root/dsh/workspace`，`toolCallTimeoutMs=180000`）；旧文件备份 `cordis.patch.yml.bak-20261208` |
| `/root/dsh/workspace/.agents/skills/docui-qa/SKILL.md` | skill：工具清单、何时用、必须 `finalize`、`[S#]` 单层引用、禁止用 bash/http 读服务器文件、禁止内部用语 |
| `server.py` `dsh_ask()` | 写 run meta、spawn DSH、收结果转契约；`COMBINE_ASK_MODE` 默认改 `dsh` |

补丁层语法坑：profile 的 `cordis.patch.yml` 不是“按 id 新增”，直接写
`- id: xxx` 会报 `patch: entry "xxx" not found`；新插件必须写成
`- insert: [ {id, name, config} ]`（与 web profile 挂 `dsh-document-bridge.mjs`
同法）。

### 前端契约（保持不变）

- `text / cites(page,t,loc,quote,bbox,score) / trace[kind,label,detail,ms,external]
  / secs / notFound / askNet` 一字未改；`build_spec_combine` 直接消费转换后的
  result。
- 引用回填：`sources.jsonl` 里带 combine 的 `block_id`，`build_spec_combine`
  用 `parser_map(version)` 还原前端 block id、页码、bbox；实测 bbox 非空、点引文
  能跳到原文页并高亮。**同一块被多个 `[S#]` 命中时合并为一个编号**
  （如 S1/S33 都指向论文首页 CVPR 水印行，前端只显示 1 条，不再是重复两条）。
- trace：`plan(DSH harness)` + 每条工具调用 `步骤 N · 工具`（毫秒、外发标记）
  + `note(DSH agent)`；联网步骤 `external=true`，前端“1 次外发”标识照常。
- 联网：任务文本写明“联网已开启”；模型自取 `mcp__docui__web_search`；
  模型没取到而答案又薄时，服务端仍按旧逻辑追加联网补充。
  **补充不再倾倒 Exa 原文**：`parse_web_items()` 把 Exa 结果拆成条目
  （标题 / URL / 日期 / 一句要点），答案里每条一行
  `- 标题 [[w1]]（arXiv:… · 日期）`，同时写入 `cites["w1"] =
  {web:true, title, quote, url, page:0, bbox:[], score:100}`；前端把 `[[wN]]`
  渲染成“网 N”徽标，点开是证据卡（含“打开”按钮，跳原始 URL），
  悬停有摘要预览。原文只留 170 字以内的要点，不再整段 4000 字进答案。
- 多轮：`history` 先过 `conversation_text()`（SmartDoc compaction），再以
  “此前对话（只用于理解指代）”注入任务文本；MCP 工具本身不持有历史。
- `notFound / askNet` 语义不变；作答失败/超时仍回退旧链路，前端无感。

### 稳定性守卫（本次新增）

- **工具调用守卫**：一次 DSH 运行里如果没有任何 `mcp__docui__*` 调用（MCP 未
  注册成功、或模型改走 bash/http 绕路），不采信它的答案，直接回退
  `agent_loop`。实测 MCP 未接通时模型曾去请求 document_agent 的 HTTP API 并
  读取工作区凭据文件，这条守卫就是为此加的；任务文本与 skill 同时明令只许用
  `mcp__docui__*`。
- **finalize 兜底**：模型没调 `finalize` 就取 DSH stdout 的最终回答，trace 与
  工具观察仍在；`finalize` 的 `sources` 只认 `S#`（doc_id 会被丢弃）。
- **引用兜底**：纯文档问题里答案没写 `[S#]` 时，按词面重合（保守阈值
  0.18、且需明显领先第二名）给段落补最匹配的来源；联网答案不补，避免把网页
  事实挂到文档引用上。
- **失败可见**：`st["dsh_error"]` 记录 DSH 退出码/超时/无答案/未调工具，回退后
  仍在 `degraded_reason` 里。

### 实测（AutoDL 单槽 35B；时延含 DSH 冷启动）

| 场景 | 结果 |
|---|---|
| WeaveTime 核心贡献（单篇） | succeeded 14.1s；3×search + finalize；14 条引用全部带 page/bbox |
| 三篇“各几个公式/表格” | succeeded 23.6s；3×inventory + finalize；9/5、3/5、9/6 逐篇列出 |
| 多轮追问“那 GPU 用量是多少” | succeeded 26.2s；12 次工具调用（search/read_section）；8 个 GPU + 表4/表5 依据 |
| 短事实“训练几个 GPU” | succeeded 8.9s；1×search；答案无标签 → auto_cite 补 2 条引用 |
| 联网“arXiv 编号/发布时间”（旧提示） | succeeded 39.7s；18 次工具（文档翻找 14 步 + `web_search` 18.5s + 3 次 finalize）；模型给网页事实错挂的 `[S29]` 被引用校验剔除（0 条文档引用），末尾附 Exa 原文 4000 字 |
| 联网同题（web-first 提示 + 去重后） | succeeded 26.0s / 32.0s（两次）；首步即 `web_search`；arXiv:2602.22142、2026-02-25 均正确；两次分别 2 条 / 0 条文档引用（2 条那次是论文首页 “This CVPR paper is the Open Access version…” 原句，核查为真实支撑，不是错挂） |
| 联网“StructChart 的 arXiv 编号”（精简补充版） | succeeded 19.6s；答案 **255 字**（原版会附 4000 字 Exa 原文）；补充区 1 行：`- StructChart: On the Schema… [[w1]]（arXiv:2309.11268 · 2023-09-20）`；`cites.w1` 带 title/quote/url，点徽标进证据卡、可打开原始 URL |
| 核心贡献同题（去重后复测） | succeeded 11.9–17.7s（多次）；10 次工具；引用 3–9 条、均为不同块（同块多标签已合并），page/bbox 全非空；模型偶有 1–2 个要点漏标引用（见边界） |

已知边界（如实）：

- 每次问答 DSH 冷启动约 3–5s；模型多步思考时总时延 9–30s，与原 agent 循环
  同量级或略慢，但循环、skill、工具都由 harness 统一管理。
- Exa 单次 5–30s；`web_search` 的 180s 工具超时内不会被 DSH 打断。
- 计数类答案模型有时写 `[S1]-[S13]` 区间引用，只会显示区间两端（内容正确，
  引用条数偏少）；未做区间展开。
- 模型偶尔把占位符 `[S#]` 原样写进答案（联网题出现过一次），服务端会先清掉；
  引用校验（词面重合）只剔明显错挂，不保证每条都语义完全匹配。
- 联网补充依赖 Exa 返回 `Title/URL/Published/Highlights` 结构；格式变化时解析
  不出条目，会退化成一行“已取得外部检索结果，但未能解析成条目”，同样不倒原文。
- 中文答案是对英文原文的改写，`auto_cite` 的 CJK bigram 兜底基本匹配不上；
  模型漏标的要点不会自动补引用（曾试英文术语回退，会把“协同设计”挂到
  Roadmap 句上，已回退）。skill 已写入“收尾前逐条自检”，但仍属提示级约束，
  同一题不同轮次引用条数会在 3–9 之间波动。
- 重启服务会清空内存里的 ASK_STATE（运行中的任务轮询到终态前会变 `None`）；
  运维升级时避开在跑任务。
- skill 是提示级约束，不是硬门禁；真正硬门禁是 `finalize` 产出 +
  “至少调用一次 docui 工具”守卫。
- 回退开关：`COMBINE_ASK_MODE=agent` 恢复进程内 ReAct；还原
  `cordis.patch.yml.bak-20261208` 可完全摘掉 MCP 插件。

## 2026-12-09 图问题兜底（“图3 为什么找不到证据”）

用户反馈：“为什么图寻找的问题会找不到证据，添加兜底方案”。根因有三层：

1. **图片块没有文字**：PaperWeave 把图存成 `type=image/chart` 且 `text` 为空，
   图注是**独立的 `text` 块**（`^Figure N.`）。`search()` 跳过 image/chart，
   所以搜“图3/架构图”永远命中不到图本身。
2. **`verify_cites` 跨语言误删**：中文答案引用英文图注时只共享 1–2 个词
   （实测 `cb-308c6198c8fb`：finalize 有 `[S4]`、`S4` 就是 Figure 3 图注，
   “shared” 只有 `['videollm-sope']`，<3 被整条删掉 → 最终 0 引用）。
3. `inventory` 只数图不列图；`read_block` 读图片块返回空。

修复（本地 `docui_mcp.py` / `server.py` / `combine_agent/agent_loop.py` 同源）：

- **图注配对 `figure_records()`**：`text` 块里 `^Figure N` 为正则图注，按
  “同页 + bbox 纵向中心最近”做**全局贪心**配对（先按距离排序再分配，避免
  论文首页的小徽标/logo 抢走真图注）；没配到图块的图注也单独保留。
  实测 WeaveTime 文档 7 图注 / 8 图块：logo 不配对，Figure 1–7 全部落位正确。
- **MCP 工具**：`search_docs` 遇图问题自动补英文同义词（架构→architecture/
  framework/overview，流程→pipeline/workflow，图→figure/diagram/illustration），
  有图号时图注命中排最前；检索不足 3 条时把图注清单作为兜底。
  `inventory` 列前 8 条 `figure N pX: 图注`；`read_block` 读图片块返回它的图注；
  `list_documents` 带 figures 数。skill 与任务文本都加了“问图”指引。
- **`verify_cites` 放宽**（`server.py`）：保留条件从“≥3 共词”扩为
  ≥3 共词 **或** 有一个强 token（len≥10 / 含 `-` 且 len≥6 / 含数字且 len≥6）
  **或** ≥2 个拉丁词且有一个 len≥5 **或** 引用段与来源图号一致。
  网页事实错挂文档引用仍会被剔除（无共同强 token）。
- **末级兜底 `figure_fallback()`**（`server.py`）：纯文档题且问题含图词
  （`图N/figure/fig./架构图/示意图/流程图/diagram/illustration/architecture`）时，
  若 ① 答案没有任何 `[S#]`，或 ② 问的是具体图号而该图注未被任何引用命中，
  就把配对图注追加为来源（`S#` 落 `sources.jsonl` 同结构），答案末尾加
  “**图注依据（补充）**”逐条列出（图号 + 页码 + 图注 + `[S#]`），trace 记一条
  `图注兜底` note。有引用且没点图号的问题不补，避免硬塞。

实测（35B 单槽，公网 6008）：

| 场景 | 结果 |
|---|---|
| “图3 的内容是什么？” | `succeeded` 12.6s，1 cite，p4，quote = Figure 3 图注 |
| “图4 展示了什么？” | `succeeded` 11.5s，1 cite，p6（修改前多次为 0 cite） |
| “这篇论文有哪些图？分别展示了什么？” | `succeeded` 19.2s，**7 cites**，p1/2/4/6/8，对应 Figure 1–7 |
| “图5 展示了什么？” | `succeeded` 11.4s，1 cite，p8 |
| 回归“核心贡献是什么？” | `succeeded` 14.7s，5 cites，page/bbox 正常 |

边界：图注配对依赖 Paddle 把 `Figure N.` 识别成 `text` 块；若图注被并进
其他块或没有 `Figure N` 序号，只能定位到页面（`read_block` 会明确说明）。
`agent_loop` 回退路径已同步同样的图注配对/检索/清单行为，但没有答案末尾兜底段。

### 2026-12-09b 图计数口径与重复标记

用户看到“文档1 19张/文档2 11张，却只列了 11+7，还写总数 28”，并问“有的为什么
跟两个重复的记号”。

- **计数口径统一**：`inventory` 的 `figures=` 原先数的是 `image/chart` 块（ChartX 19、
  StaMina 11），但展开的清单是图注（caption）数，模型把两者混着说。现在
  `figures=<有图注的图数>`，另给 `image_blocks=<图块数>`，并注明“另有 N 个未带
  图注的图块只能定位到页面”。`list_documents` 同样用图注数。
- **附录图号**：`CAP_RE` 修正为支持 `Figure A.1:` / `Fig. A.4:`（旧正则只认纯数字，
  附录 A.x 全漏）。同时要求图号后紧跟 `.:：`，并把“Figure 2 summarizes …”这类
  交叉引用句排除；同号重复只留第一条。实测 ChartX **12** 张（Figure 1/3/4/5/6 +
  A.1–A.7，A.7 在 p22 之前一直没被列出），StaMina **7** 张 → 合计 **19**；
  用户看到的“18”来自上一版漏掉 A.7 的清单，不是真实数目。
- **重复标记**：`build_spec_combine` 在 `[E#]→[[k]]`（同块多编号复用同一个 k）后，
  删掉相邻重复的 `[[k]] [[k]]`（`(\[\[[A-Za-z0-9]+\]\])(?:[ \t]*\1)+ → \1`）。
  此前 S83/S97、S117/S127 等指向同一 block，前端显示成“33/44”这种双徽标。
- **block_id 可见**：`search_docs` / `inventory` 的观察行现在都带 `block_id=…`。
  此前模型把 `[S12]` 当 block_id 传给 `read_block`，只拿到“没有这个 block_id”
  （15 字观察），白跑 7 步；现在可以直接读块。

实测（重启后）：

| 场景 | 结果 |
|---|---|
| 这两个文档有多少张图，分别是哪几张 | succeeded 16.6s；解析出 12 / 7 张，逐一列号，无重复徽标 |
| 这两个文档所有图的图注分别是什么？逐条列出全部 | succeeded 23.2s；**19 cites**，12+7 条齐全，3598 字，0 个相邻重复标记 |
| 图A.1 展示了什么？ | succeeded 8.2s；1 cite，p14，quote 为 Figure A.1 图注 |

**2026-12-09c（附录图号查询补完）**：`_fig_number` / `FIG_Q` 与 `CAP_RE` 同步支持
`[.\-]?`，`图A.1`、`Figure A.4`、`图3` 都能触发图号优先检索，不再只靠图意词。
部署后重启复测：`图A.1 展示了什么？` → 12.1s，1 cite（p14，Figure A.1 图注）；
`这两个文档一共有多少张图？` → 12.0s，"共 19 张（12 / 7）"；`图3 的内容是什么？`
→ 14.0s，两篇各命中 p5 的 Figure 3，逐条给出图注并各带引用；ChartX 图注全列
→ 16.0s，12 条齐全、12 cites。四轮复测相邻重复徽标均为 **0**。远端 md5：
server.py 0dbac544…、docui_mcp.py c63f7836…、agent_loop.py 614dbbc…。
