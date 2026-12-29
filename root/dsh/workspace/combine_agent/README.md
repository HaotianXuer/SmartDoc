# combine_agent

把四套东西组合成一条可运行的文档处理链：

- **docpack** 的 hybrid 候选导航（FTS5/BM25 + 术语改写 + bge-m3 + RRF）
- **document_agent** 的覆盖式分片与 `assert_coverage`
- **MiniCheck / mDeBERTa NLI** 的验证预过滤
- **DuckDB** 只读、参数化的跨表计算
- **Qwen3.8-27B 主规划与主答**：先看章节目录决定阅读范围，材料准备完成后再规划计算、依据证据与计算结果作答
- **SmartDoc** 的上下文压缩（compaction）与 MCP/persona 产品层

> 规则、检索、分片和校验只负责“打下手、喂材料”；**是否计算与最终答案由大模型决定**。
> 抽取式答案只在 LLM 不可用或输出不可解析时兜底，并把整题标成 `partial`。
> 产品化多轮交互才走 MCP/persona；批处理评测直接调 `Pipeline.ask()`，两者不混。
>
> **本项目是在 DeepSeek harness 基础上改进的**：harness 负责会话/工具/逐步追踪的
> 外骨骼，combine_agent 负责文档材料层与 LLM 主答链路；`webdemo` 把两者接成
> “用户上传 → 提问 → 每一步输入/输出可见”的交互 demo。

## 一键运行

```bash
cd /home/sxz/agent/DSH/workspace/combine_agent
./run.sh                  # doctor + 自检 + 三个示例问题（默认 LLM 主答）
./run.sh doctor
./run.sh selftest --models both     # 连 MiniCheck + NLI 一起测（CPU）
./run.sh ask "What is the HOTA of OC-SORT on DanceTrack?" --doc doc_2b5453384ed60b6e
./run.sh ask "Compare the evaluation datasets used by OC-SORT and CD-RMOT-Bench."   # 自动多文档
./run.sh ask "..." --docs doc_2b5453384ed60b6e,doc_3c9458961a9960ef                # 显式多文档
./run.sh llm-demo          # 5 个 LLM 用例 + 逐步回放页（reports/COMBINE-AGENT-LLM.html）
./run.sh multi             # 跑五个多文档示例并输出汇总 JSON
./run.sh mcp              # MCP stdio 服务（产品层）
./run.sh webdemo          # 交互式上传即问，默认 http://0.0.0.0:8902
```

### 接入 DeepSeek harness（MCP）

`home/cordis.patch.yml` 已把本服务作为 MCP stdio 挂进所有 DSH profile
（`mcp-combine-agent`，serverName=`combine`）。工具名形如
`mcp__combine__combine_ingest`：

| 工具 | 作用 |
|---|---|
| `combine_ingest` | PDF/DOCX/TXT/MD → 新语料会话：`attachment_ids`（网页附件，首选）/ `paths` / 省略时入库 `inbox/` |
| `combine_sessions` / `combine_catalog` | 列会话、文档、章节数、表格目录 |
| `combine_search` → `combine_read_section` | 定位章节、读原文（带 `[block_id] p页码`） |
| `combine_query_tables` | 只读参数化 SQL（`cells`，数值列 `value_num`） |
| `combine_ask` | 一条龙作答（路由/覆盖/预过滤/DuckDB/引用校验） |

**网页上传的附件怎么入库**：DSH 把上传文件按内容寻址存到
`$DSH_HOME/attachments/v1/files/<sha前2>/<sha256>/<原文件名>`，用户消息里的
`[file]` 带 `attachmentId`（`sha256:<64 hex>`）。直接

```json
{"name": "combine_ingest", "arguments": {"attachment_ids": ["sha256:...", "sha256:..."]}}
```

即可，服务自己解析到文件（`DSH_ATTACH_ROOT` 可改，默认如上）；附件目录已并入
ingest 白名单，但**不要**让模型拼长路径或 `bash cp`——长路径塞进工具参数会
触发 `Unterminated string in JSON`。`COMBINE_INGEST_ROOTS`（冒号分隔）可追加
白名单目录。

实测（2026-12-03）：网页上传的两篇 PDF（OC-SORT 515 KB / AgentGER 2.1 MB）用
`attachment_ids` 一次入库 9.1 s（232 + 1762 blocks，5 + 8 表），随后
`combine_ask("分别说明下这两个论文讲了什么")` 返回中文分篇综述、逐句 `[E#]`、
`coverage.ok=true`、`answer_source=llm`。

```bash
# 上传收件箱：把 PDF 放这里，然后让 harness 用 combine_ingest
mkdir -p /home/sxz/agent/DSH/workspace/combine_agent/inbox
# 启一次 harness（web / headless 都会加载 mcp__combine__*）
cd /home/sxz/agent/DSH && ./run_dsh_web.sh          # 或 ./run_dsh_headless.sh "问题"
```

会话与语料落盘在 `harness_sessions/<session_id>/`（与 webdemo 的
`webdemo_sessions/` 分开）。MCP 服务内部的 LLM 调用默认走
`COMBINE_LLM_BASE_URL=http://127.0.0.1:8001/v1` / `Qwen3.5-35B-A3B`，
与 harness 主模型同实例（vLLM 排队）；`COMBINE_LLM_API_KEY` 从
`VLLM_API_KEY` 注入。本轮实测（2026-12-03）：headless 用
`combine_ask` 回答 OC-SORT DanceTrack HOTA=54.6 `[C1]`，4.0 s。

### 上传即问 demo（8902）

```bash
./run.sh webdemo                     # 或 PORT=8903 ./run.sh webdemo
# 打开 http://<host>:8902          上传即问
# 打开 http://<host>:8902/report   评测/工具/流程总览 + 同源 demo
```

浏览器里可以像用户一样：

1. 拖入/选择多个 PDF、DOCX、TXT、MD（最多 12 个，单个 ≤80 MB）；
2. 服务在 `webdemo_sessions/<session_id>/` 下生成独立语料：
   `papers/<doc_id>/{document.json,blocks.jsonl}` + `indexes/doc_cards.json`；
3. 勾选 1 篇（单文档）或多篇（对比），或不勾选由 `scope` 自动路由；
4. 提问后展示：最终答案、`[E#]`/`[C#]` 引用、每步输入/输出、所用工具与竞品、
   `llm_plan`/`llm_answer` 的完整 prompt 与模型原始 JSON、DuckDB 计算、
   证据包、覆盖占比、耗时；
5. 历史会话保留在磁盘，刷新页面后可重新打开；`asks/` 里保存每次问答的完整 JSON。

页面**不提供模式/阅读策略开关**：读候选还是全读由 `llm_route` 先看章节目录决定
（`full` / `candidates` + 定位查询），导航覆盖率只做安全兜底（覆盖不足才升级全读，
并记录 `policy_reason`），是否需要 DuckDB 计算由 `llm_plan` 决定，作答固定走 LLM、
抽取式只在失败时内部兜底；
结果区回显 agent 实际选的 `coverage.policy`、`fallback`、`calculations` 与
`answer_source`。CLI 的 `--mode` / `--policy` 只用于消融与回归，不属于用户界面。

上传解析走 `ingest.py`（不依赖 MinerU）：PDF 用 PyMuPDF 的字体/编号规则识别标题，
`find_tables(strategy="text")` 定位表格、按单元格坐标重建行列（修复小数点/千分位
被拆行的问题）；DOCX 用 python-docx 按文档顺序保留段落与表格；TXT/MD 按 Markdown
标题与空行分段。下游仍然是原来的 PaperWeave 兼容 blocks，所以覆盖断言、导航、
DuckDB、LLM 主答与静态 demo 完全共用同一套逻辑。

实测（2026-12-03）：

| 上传 | 解析 | 提问 | 结果 |
|---|---|---|---|
| OC-SORT PDF（11 页） | 232 blocks / 5 表 / 8.2 s | HOTA on DanceTrack | `succeeded`，54.6 `[C1]`，2.4 s |
| OC-SORT + CD-RMOT（2 篇） | 779 blocks / 11 表 / 18.1 s | 对比评估数据集 | `succeeded`，两篇各 8 条证据，LLM 汇总 |
| 测试 DOCX（含 1 表） | 5 blocks / 1 表 / 0.1 s | HOTA of Alpha on ToyBench | `succeeded`，61.2 `[C1]` |

`run.sh` 固定用 `/home/sxz/miniconda3/envs/sxz_C/bin/python`（可用 `PY=` 覆盖）。
说明：本机 `doc_toolkit/venv` 有 DuckDB 但没有 transformers；`sxz_C` 有
transformers/torch 但没有 DuckDB。因此这里把 DuckDB 2.0.1 复制进
`vendor/`（同 Python 3.12），统一在 `sxz_C` 里跑。

## 节点与工具

| 节点 | combine_agent 用什么 | 竞品/来源 |
|---|---|---|
| scope | doc_cards 路由 + 标题/方法/数据集别名（含 OC-SORT 这类缩写） | docpack `score_card`、document_agent `select_scope` |
| ingest | PaperWeave `blocks.jsonl`；上传时由 `ingest.py` 生成等价 blocks（PyMuPDF / python-docx） | MinerU 4.x、PaddleOCR-VL 1.6、Docling、Marker |
| toc | `heading_level` 栈推导章节树 | PyMuPDF `get_toc`、pypdf outline、Docling heading tree、document_agent `sections` 表 |
| llm_route | 主模型只看章节目录，决定每篇 `full` / `candidates` 并给出定位查询 | Adaptive-RAG、Self-RAG retrieval decision、ReAct planner |
| navigate | FTS5 BM25 + 术语表/改写 + bge-m3 dense + RRF(k=60) | bm25s+jieba、Qwen3-Embedding-0.6B+sqlite-vec、ColQwen2、bge-reranker-v2-m3 |
| shard | 章节优先分片 + `assert_coverage`（空洞/重叠/漏块直接拒绝） | document_agent `ShardPlanner` / `assert_coverage` |
| table | DuckDB 内存库；把表格压成 LLM 可读目录（LLM 模式） | DuckDB 2.0.1、numexpr、SymPy、jupyter_client+llm-sandbox、document_agent `table_lookup` |
| read | 抽取式材料筛选（claim=原文句子）；**最终回答交给 LLM** | document_agent reader、Qwen3.5-4B VLM |
| prefilter | 逐字/数字检查 → MiniCheck Flan-T5-Large / mDeBERTa NLI | rapidfuzz+search_for、MiniCheck、HHEM-2.1、mDeBERTa-xnli |
| verify | 只复核 `uncertain`；Decimal 算术校验 | document_agent `VERIFY`、`verify_calculation` |
| llm_plan | 主模型看证据包 + 表格目录，决定是否需要计算并提交只读查询 | 无（本项目新增；只输出 JSON 工具请求） |
| calc | DuckDB 只读、参数化执行 LLM 请求，返回操作数/算式/来源 | DuckDB 2.0.1、document_agent `table_lookup` |
| llm_answer | 主模型只依据 EVIDENCE + CALCULATIONS 作答，逐句标 `[E#]`/`[C#]`；事后机械回查标签 | 无（本项目新增） |
| synthesize | 记录 `answer_source`；LLM 失败/不可解析时才退回抽取式并标 `partial` | document_agent `SYNTHESIZE` |
| coverage | 覆盖/状态门 | document_agent `coverage` 表 |
| compact | SmartDoc：0.7 阈值 / 4096 headroom / 3072 summary / 2048 retain | SmartDoc compaction、LangGraph SqliteSaver、Mem0 |
| mcp | MCP stdio + 固定 persona | SmartDoc `smartdoc-mcp` 12 presets |

## 多文档怎么答

1. **选文档**：`--docs a,b` 显式指定；否则用 `doc_cards` 的标题/方法/数据集/表题
   生成别名打分（标题全词、全词拼接、首字母缩写、`OC + SORT → ocsort`）：
   标题/方法命中 3 分，数据集/指标命中 2 分，正文/表题兜底整篇最多 +1；
2. **对比路由**：问题含 compare/comparison/对比/分别 等标记，且至少有**两篇文档
   被标题/方法名点名**（也支持中文问句里直接出现的别名，如“对比OC-SORT和
   CD-RMOT-Bench”）→ 多文档；含 all documents/三篇 等全量词 → 强制全量；
   只点名一篇 → 单文档。这样 “Compare MOT17 and DanceTrack 的 HOTA” 这种篇内
   跨表比较不会被误升级；没点名又要求对比时分数并列或全 0，交给主模型
   （`pick_documents`）按标题/方法/任务选文档，选不出就回退全部文档，不报错；
3. **规划**：`llm_route` 一次看所有文档的目录，逐篇给出 `full` / `candidates`
   与定位查询；**逐篇执行**：每篇各自 navigate → shard → `assert_coverage` → read；
   任一篇覆盖失败整题 `partial`，不会拿另一篇的覆盖冒充；
4. **计算（LLM 模式）**：表格先压成目录交给主模型；主模型在 `llm_plan` 里决定
   是否需要 `table_lookup` / `table_difference` / `doc_difference`，DuckDB 只读、
   参数化执行。没有请求就不计算，不再由规则预先心算；
5. **合并验证**：预过滤/复核按 `(doc_id, evidence_id)` 合并，数值题命中篇的
   证据直接 supported；
6. **LLM 作答**：所有文档的证据合成一个带 `[E#]` 的证据包，计算结果带 `[C#]`；
   主模型只依据这两份材料写答案，随后机械校验引用标签是否真实存在。
   只有 LLM 不可用或输出不可解析时才退回抽取式，并把整题标成 `partial`。

```bash
./run.sh ask "Compare the evaluation datasets used by OC-SORT and CD-RMOT-Bench."
./run.sh ask "Compare the evaluation protocols and benchmark datasets of all documents."
./run.sh ask "What are the main contributions of OC-SORT and CD-RMOT-Bench?" \
  --docs doc_2b5453384ed60b6e,doc_3c9458961a9960ef
```

实测（2026-12-03，`reports/demo-llm-*.json`，模型 `qwen38-27b`）：

| 用例 | 文档 | 读取占比 | LLM 规划 | DuckDB | 结果 |
|---|---|---|---|---|---|
| HOTA of OC-SORT on DanceTrack | 1 | 57.1% | 1 次 `table_lookup` | 54.6 | `succeeded`，4.6 s |
| MOT17 vs DanceTrack HOTA 差值 | 1 | 100% | 1 次 `table_difference` | 63.2−54.6=8.6 | `succeeded`，5.6 s |
| ORU 方法解释 | 1 | 64.4% | 无需计算 | — | `succeeded`，8 条证据，5.9 s |
| OC-SORT vs CD-RMOT 数据集 | 2 | 100% | 无需计算 | — | `succeeded`，24 条证据，6.2 s |
| 跨篇 HOTA（OC-SORT + Survey） | 2 | 100% | 2 次 `table_lookup` | 一篇 54.6；一篇 `no matching cell` | `succeeded`，模型如实说明无法直接比较，8.1 s |

逐步回放页：`reports/COMBINE-AGENT-LLM.html`（拷贝在 `doc_toolkit/reports/`），
包含每个节点的输入/输出、完整 plan/answer prompt、模型原始 JSON、DuckDB 算式与
证据包。8901 静态服务：`http://<host>:8901/reports/COMBINE-AGENT-LLM.html`。

多文档的规则/覆盖细节仍有历史快照：`reports/COMBINE-AGENT-MULTI.html`
（其中 synthesize 与“LLM 未接入”的描述已被 LLM 主答取代，页首有提示）。

## 候选导航怎么“兜底”

0. 先由 `llm_route` 只看章节目录决定每篇 `full` / `candidates`（并给出 1–4 条
   定位查询）；LLM 不可用或输出不可解析时回落到原来的自动启发式；
1. 先 hybrid 召回，按 `max + 0.5×次高` 聚合到章节，取前若干节；
2. 摘要/结论（定义/方法题再加引言）强制纳入，避免漏掉全局结论；
3. 汇总/比较/枚举题，或候选术语覆盖率 < 0.5、候选区域 < 12%，自动升级全读；
   LLM 选了 `candidates` 但导航判定覆盖不足时也会升级，原因写进 `policy_reason`；
4. 无论候选还是全读，分片后都跑 `assert_coverage`；失败则回退全读并记录原因；
5. 输出里 `coverage.policy`、`coverage.fallback`、`read_share/saved` 都是实测值。

## DuckDB 安全边界

- 只允许单条 `SELECT`/`WITH`；`;`、注释、`ATTACH/COPY/PRAGMA/read_*` 等全部拒绝；
- 所有值走 `?` 参数；结果默认最多 500 行；
- 连接设置 `enable_external_access=false`，关闭扩展自动加载；
- 表格只来自已解析文档的 HTML 表，不读任意文件。

## 实测（2026-12-03）

- 语料：3 篇 MOT 论文，734 blocks，29 张表，259 个数据行；
- 确定性自检 13 项全过（15.3 s），新增 `llm_core`：plan→calc→answer 全链、
  `54.6`、引用校验与 `answer_source=llm` 都实测通过；加 MiniCheck + NLI 后相应增加模型耗时；
- LLM 主答：数值题 plan 1,727 ms、answer 1,281 ms，plan prompt 3,380 tokens；
  5 个 demo 用例全部 `succeeded`，端到端 4.6–8.1 s；
- `llm_route`（2026-12-03）：数值题判 `candidates`（3 条定位查询，读 61.5%）；
  总结题判 `full`（读 100%）；两篇数据集对比判两篇 `candidates`，但导航因
  `aggregate_question` 安全升级全读，逐篇 `policy_reason=navigation_escalation:...`；
  路由耗时 1.4–2.4 s，只看目录、不读正文；
- 多文档：自动路由 2 篇（OC-SORT + CD-RMOT-Bench），证据包 24 条、31,163 tokens，
  `llm_plan` 判断无需计算，答案由 LLM 汇总；
- 数值题：`HOTA of OC-SORT on DanceTrack = 54.6`（Table 3，p6），LLM 引用 `[C1]`；
  跨表：MOT17-test 63.2 vs DanceTrack 54.6，`table_difference` 差值 8.6；
- ORU 题：候选阅读 9,537 / 14,806 tokens（省 35.6%），8 条证据进入 LLM，
  答案逐句标 `[E#]`；
- LLM 模式刻意保留材料读取（用于引用），不再像纯数值模式那样 `bypass_reader`：
  数值题读取占比 57.1%、计划 8,450 tokens；
- 跨篇数值：Survey 篇没有 OC-SORT×DanceTrack 单元格，`C2` 返回
  `no matching cell`；模型没有编造差值，而是明确说无法直接比较；
- MiniCheck（CPU，2 对含加载 8.1 s）：真陈述 0.824 supported，假陈述 0.071 refuted；
- NLI（CPU，加载后 1.8 s）：真陈述 0.625 entailment，假陈述 neutral 0.011 →
  uncertain，升级给 LLM（NLI 不强行判否，这是保守行为）；
- 压缩：33,056 → 2,213 tokens，丢弃 47 条，保留 6 条，检查点 213 tokens；
- MCP：7 个工具（ingest/sessions/catalog/search/read_section/query_tables/ask），
  `initialize/tools/list` 与各工具实测通过；已由 `home/cordis.patch.yml` 挂进 DSH
  web/headless profile，headless 实跑 `combine_ask` 返回 HOTA 54.6 `[C1]`。

## 文件

```
combine_agent/
├── config.py        路径与参数（含 SmartDoc 压缩参数）
├── corpus.py        blocks.jsonl → 文档/章节树（heading 栈）
├── navigation.py    FTS5/BM25 + 术语表 + bge-m3 + RRF
├── sharding.py      章节分片 + 覆盖断言
├── reader.py        抽取式阅读
├── prefilter.py     lexical / MiniCheck / NLI
├── verification.py  Decimal 算术与最终判定
├── llm.py           OpenAI 兼容客户端（chat_detail / available）
├── answerer.py      LLM plan / DuckDB 工具执行 / LLM answer / 引用校验
├── duckdb_tool.py   只读表格库 + 数值问答
├── tables.py        HTML 表格 → 单元格
├── compaction.py    SmartDoc 式压缩
├── pipeline.py      15 节点编排 + trace（LLM 主答）
├── session.py       多轮会话
├── mcp_server.py    MCP stdio（产品层）
├── selftest.py      真实语料自检（含 llm_core）
├── demo_page.py     demo-llm-*.json → 静态逐步回放页
├── ingest.py        上传 PDF/DOCX/TXT/MD → PaperWeave 兼容 blocks
├── webdemo.py       FastAPI 上传即问服务（8902）
├── webdemo.html     交互页面（逐步输入/输出、证据、计算）
├── report.html      评测/工具/流程总览 + 同源 demo（/report）
├── webdemo_sessions/ 每个上传会话的独立语料与问答记录
├── vendor/duckdb/   DuckDB 2.0.1（从 doc_toolkit venv 复制）
├── reports/         运行报告
└── run.sh           一键脚本
```

## 未跑/边界（如实记录）

- **跨文档数值对比仍受语料限制**：LLM 可以提出 `doc_difference` / 两次
  `table_lookup`，但 paperweave-trial 里只有 OC-SORT 一篇有
  `OC-SORT × DanceTrack × HOTA` 单元格；Survey 篇请求会得到
  `no matching cell`，答案只能说明无法直接比较，不会伪造跨篇差值。
- **LLM 主答依赖 :8000 可用**：`llm.available()` 只检查 base_url/model/key
  配置，不探测端口健康；调用失败、超时或输出不可解析时，退回抽取式并把
  `status` 标成 `partial`、写明 `degraded_reason`。每道题最多 4 次模型调用
  （路由歧义时 `pick_documents` + `llm_route` + `llm_plan` + `llm_answer`）；
  `pick_documents`/`llm_route` 失败只回落文档选择/阅读范围，不会直接让整题失败；
  prompt 成本随文档数与证据数线性增长。
- **引用校验是机械的**：只检查 `[E#]`/`[C#]` 是否真实存在、是否出现在正文；
  不判断引用是否语义支持该句。模型声明了但正文没写的标签会记录在
  `declared_but_not_in_text`，目前不单独降级。
- **reader 仍是抽取式材料筛选**：这样每句话都能回查到原 block；LLM 负责最终
  归纳与措辞，不再让规则拼答案。`llm.read()` 仍保留但默认链路不用。
- **LLM 模式下 `numeric` 字段为空**：精确数值只放在 `calculations`（含操作数、
  算式、表/页来源）；`numeric` 是旧规则数值路径的字段，避免两套答案混淆。
- **文档路由是启发式优先、LLM 兜底**：标题/方法别名决定“是否被点名”，数据集/指标
  只用于排序，不做实体链接。启发式分数并列或全为 0（如“请对比这两篇论文的评估
  数据集”）时，`pick_documents` 让主模型按标题/方法/任务选文档；LLM 不可用或输出
  不可解析则回退全部文档并标 `fallback`，不再抛“无法唯一确定文档”。`--docs` 仍是
  显式缩小范围的手段，不是必需。
- **汇总/对比题逐篇升级全读**：token 成本随文档数线性增长（三篇 61,802
  tokens）；候选阅读只在非汇总题或 `--docs` 的非聚合问法上省 token。
- **dense 默认关**：`--dense on` 实测可用（bge-m3 CPU 查询编码约 11 s/进程，
  含模型加载），BM25+术语改写仍是默认速度路径。
- **rowspan 未合并**：语料里主要出现在表头，列名查询不受影响；复杂合并表需扩展。
- **抽取式基线仍可用**：`--mode extractive` 会按原文句子拼答案，用于没模型时的
  确定性对照；它不再是默认路径，也不会被标成 `answer_source=llm`。
- **数据集识别靠 caption 关键词**；caption 同时出现两个数据集（如消融表）时不猜。
- **强制压缩在很短的会话上可能变大**：检查点本身有开销，报告里
  `beneficial=false` 会明确写出。
- **上传解析是快速通道，不是 MinerU 等价物**：PyMuPDF 对普通论文的正文/标题/
  单层表格足够，但多级表头、跨行合并、扫描版 PDF 可能丢结构；服务会在
  `warnings` 里写“skipped a low-quality table”，不伪造表格。扫描版 PDF
  没有文本层时直接报“解析结果为空”。本机 MinerU 4.3 与 PaperWeave 0.4.3
  不兼容，因此上传链不调用 MinerU。
- **通用数据集名靠 caption 启发式**：优先识别 MOT17/MOT20/DanceTrack/KITTI；
  其他文档从 “on ToyBench”“ToyBench test set” 这类 caption 取一个名字
  （CamelCase/含数字/连字符），同时出现多个数据集时不猜。
- **上传会话的定位符是内容 sha256 前 16 位**：同一文件重复上传会落到同一
  `doc_id`；不同文件名但内容相同也视为同一文档。
- **webdemo 是单机 demo，不是多租户服务**：无登录、无上传鉴权，默认监听
  0.0.0.0:8902，仅适合内网演示；会话目录可被同机用户读取。