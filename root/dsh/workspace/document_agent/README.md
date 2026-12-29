# Accuracy-First Document Agent

DSH 工作区的全文阅读服务。PaperWeave 原文块与原生图表资产发布到版本库。每轮问答固定文档快照，在一个常驻模型上安排独立阅读、原文回查、验证和汇总。

## 启动

在 `/home/sxz/agent/DSH/workspace` 下执行。需要 Python 3.11+、PaperWeave 和 MinerU CLI、目标模型 tokenizer 以及兼容的常驻推理服务。开发机可使用 `sxz_C` Python。应用依赖执行 `python -m pip install -r document_agent/requirements.txt`，模型权重由独立服务管理。

使用 [配置模板](config.example.toml)。以下为开发机路径。开发机的 PaperWeave CLI 需要在 parser 配置中设置 `parser_library_path = "/home/sxz/miniconda3/envs/sxz_C/lib"`。部署到目标 A800 时，按实际模型限制、量化配置、解析器路径和评测结果修改配置。

```bash
export DOCUMENT_MODEL_ENDPOINT='http://127.0.0.1:8006'
export DOCUMENT_MODEL_ID='Qwen3.5-35B-A3B-INT8'
export DOCUMENT_TOKENIZER_PATH='/home/sxz/models/qwen3.5-35b-a3b-int8-w8a8'
export DOCUMENT_PAPERWEAVE='/tmp/paperweave-trial.9XnSqbKm/venv/bin/paperweave'
export DOCUMENT_MINERU='/tmp/paperweave-trial.9XnSqbKm/venv/bin/mineru'
```

通过环境注入已有的 `DOCUMENT_MODEL_API_KEY`，并设置 `DOCUMENT_AGENT_WORKSPACE_KEYS` 为工作区名到独立访问令牌的 JSON 对象。每个工作区用一个不同的随机令牌。配置中的数据路径相对于配置文件，服务监听本地回环地址。

```bash
python -m document_agent --config document_agent/config.example.toml serve
```

可直接导入旧语料，复用 PaperWeave 的原始块和保留的 MinerU 产物。导入时校验原始文档内容哈希。

```bash
python -m document_agent --config document_agent/config.example.toml \
  import-corpus corpus-wide --workspace research
```

SQLite 启动时创建并使用 WAL。每个数据目录运行一个 API 进程，所有任务共享 Worker Pool。服务异常退出后，重启会把未结束的任务标记为 `interrupted`，可按原版本 ID 重新提交。

## DSH Web 与中转机

Web 通过 [文档桥接插件](../../scripts/dsh-document-bridge.mjs) 使用本地 API。中转机仍转发至现有 DSH Web 入口。浏览器沿用 DSH 登录和附件上传。桥接从当前会话的附件存储读取原始文件并流式导入，解析和问答均由 Document Agent 执行。

- 在聊天里附上 PDF、DOCX、PPTX、XLSX 或 HTML，再发送问题。只发送附件时，完成入库后可以直接提问。相同内容复用已入库版本。
- 追问沿用该聊天选中的版本。默认问答范围是本轮新附上的文档。输入 `/compare 问题` 可把本轮附件和该聊天之前选中的文档一起比较。
- 没有文档的聊天和单独上传普通图片沿用 DSH 模型。已经选中文档的聊天可以输入 `/chat 问题` 使用普通聊天。
- 切换到不同 DSH 聊天后需要重新选文件。文档问答会显示任务 ID、引文页码、原文片段及处理覆盖。

部署时在 DSH Web 的 Cordis overlay 加载插件，分别给 Document Agent 和 DSH Web 注入同一份 `DOCUMENT_AGENT_WORKSPACE_KEYS`。当前桥接使用独立的 `web` 工作区，连接 `http://127.0.0.1:8791`。现有部署的服务名为 `dsh-document-agent.service` 和 `dsh-web.service`。可在服务器上通过 `systemctl --user is-active` 检查两项服务。检查中转时还需要确认反向 SSH 已连接，循环重试的进程也可能显示 `active`。

2026-11-26 浏览器通过本机隧道代理入口上传 13 页 BoT-SORT PDF 并提问，任务 `fe14435b163547bf8d95c7e4ecaf663c` 引用第 10 页表 4，返回 MOT20 HOTA 63.3。该次处理了 121 个文本块，其中 15 块仅部分通过校验，13 个视觉对象未完成。无附件追问进入任务 `a80e64122ac741db8b4ad18c80814c25`，沿用同一个版本。它找到了表 4 和 MOT20，也把正文中的另外两张表误说成上一轮用过的引用。验收时远端 SSH 端口拒绝连接。

## 上传与问答

以下把工作区令牌放在 `DOCUMENT_WORKSPACE_KEY`。上传使用原始字节作为请求体，并返回版本 ID。更新已有文档时，通过上传接口的 `doc_id` 参数追加版本，历史任务继续指向原版本。相同内容的同一文档上传会复用版本。

```bash
DOCUMENT_API=http://127.0.0.1:8791/workspaces/research
curl -fsS -H "Authorization: Bearer $DOCUMENT_WORKSPACE_KEY" \
  -H 'Content-Type: application/octet-stream' --data-binary @manual.pdf \
  "$DOCUMENT_API/documents?filename=manual.pdf"
curl -fsS -H "Authorization: Bearer $DOCUMENT_WORKSPACE_KEY" \
  -H 'Content-Type: application/json' \
  --data '{"session_id":"analysis","question":"试验有哪些适用条件？","mode":"selected","version_ids":["v_..."]}' \
  "$DOCUMENT_API/tasks"
curl -fsS -H "Authorization: Bearer $DOCUMENT_WORKSPACE_KEY" \
  "$DOCUMENT_API/tasks/TASK_ID"
```

| 操作 | 相对于工作区的路径 |
|---|---|
| 上传、更新、列出文档 | `POST /documents?filename=...&doc_id=...`、`GET /documents` |
| 版本列表、归档 | `GET /documents/{doc_id}/versions`、`POST /documents/{doc_id}/archive` |
| 目录、章节、原文块、字面查询 | `GET /versions/{version_id}/outline`、`GET /versions/{version_id}/sections/{section_id}`、`GET /versions/{version_id}/blocks/{block_id}`、`GET /versions/{version_id}/search?term=...` |
| 会话选中的文档版本 | `GET /sessions/{session_id}/selection`、`PUT /sessions/{session_id}/selection` |
| 提交、查看或取消任务 | `POST /tasks`、`GET /tasks/{task_id}`、`POST /tasks/{task_id}/cancel` |
| 覆盖详情、证据、引用及资产 | `GET /tasks/{task_id}/coverage`、`GET /tasks/{task_id}/evidence`、`GET /tasks/{task_id}/evidence/{evidence_id}`、`GET /tasks/{task_id}/evidence/{evidence_id}/assets/{asset_id}` |

提交后轮询 `status_url`。`mode` 支持 `selected`、`current`、`active`、`previous`、`all` 和 `current_and_history`。同一会话可续用已选范围并显式设置 `follow_up: true`。问新上传的文档时，将版本放在 `uploaded`。可用 `dimensions` 固定比较维度，或用 `review_all: true` 增加一轮独立文本复读。标题重名或“这份文档”有歧义时，请选择文档 ID。

结果包括证据支持的陈述、文档快照、块偏移量、可用页码及覆盖。归档后的历史引用仍对同一工作区可读。资产以下载方式返回。

## 模型和解析兼容性

- 应用预算取模型配置、服务公布上限、应用限制和有效上下文的最小值。请求使用服务 `/tokenize` 按最终消息和视觉处理器预检，响应中的 prompt token 必须吻合。替换服务时实现 `Backend.limit/count/complete` 和 `Tokenizer.text/chat`。
- 默认单 Worker。验证显存容量后配置 `max_concurrent_workers` 和 `max_inflight_tokens`。汇总、验证和视觉请求共用预算。TTFT 来自流式响应，可用 `stream=false` 切换非流式入口。
- `vision=true` 将原图送入同一个多模态服务。视觉关闭、原图缺失、模型执行失败都会反映在视觉覆盖。
- PaperWeave 可导入与页、坐标完全匹配的 MinerU 原生裁图。HTML 适配器补存漏掉的原始表格和嵌入图。远端图片保留未获取标记。Word、PPTX/XLSX 支持取决于部署时的 PaperWeave/MinerU，参见 [本地 PaperWeave 补丁](../paperweave-patches/README.md)。旧 Word 经 antiword 时页码为空。
- 新上传的 PDF 遇到跨行或跨列的解析表格时，会从原始 PDF 复查表格结构。保留独立的解析版本和修复来源，无法确认的表格写入解析告警。早期未修复的历史版本可重新上传生成新解析版本。

## 测试和评测

```bash
python -m unittest discover -s document_agent/tests -v
(cd docpack && python -m unittest discover -s . -q)
python -m document_agent.eval.runner --config document_agent/config.example.toml \
  --corpus corpus-wide --output /tmp/document-agent-results.json \
  --arm A --arm B --arm C --arm D --arm E
```

`--case` 可指定用例，`--split validation` 选择验证集，`--repeat` 测重复性，`--long-scale` 控制合成长文长度。更换配置可测试不同有效上下文和并发度。结果见 [评测报告](eval/REPORT.md)，实现细节见 [架构说明](ARCHITECTURE.md)。
