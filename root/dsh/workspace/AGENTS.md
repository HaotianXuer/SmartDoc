# 工作目录

这是 dsh 的默认工作目录（/root/dsh/workspace）。除非另有说明，产出文件放在这里。

## 文档阅读（必须走 Document Agent，不要自己写解析脚本）

- 在聊天里附上 PDF / DOCX / PPTX / XLSX / HTML 并提问；文档桥接会把附件入库并阅读，答案带页码与原文引文。
- 追问沿用同一聊天已选中的版本；`/compare 问题` 可把新附件与此前选中文档对比；`/chat 问题` 回到普通对话。
- 底层 pipeline：PaperWeave 0.4.3 → MinerU 兼容 shim `/auto-tmp/ocr-bench/bin/paddle-mineru`
  → PaddleOCR-VL-1.8 vLLM（:8017）。**禁止用 PyMuPDF/pypdf 之类临时脚本代替这条链**。
- 文档服务 API：`http://127.0.0.1:8791`，数据目录 `/root/dsh/document-agent-data`；
  凭据在 `/root/dsh/docagent.env`（0600）。技能说明见 `.agents/skills/document-reading/SKILL.md`。
- 接口全表见 `document_agent/INTERFACES.md`（HTTP 端点、Flow YAML、溯源清单、Python API）。

## 文档功能组装（Flow：领域 × 功能）

- 12 个内置 Flow：`paper|textbook|finance|legal` × `qa|report|graph`，查询：`GET /flows`。
- 生成可溯源报告：在聊天里发 `/report [flow_id] <主题>`（如 `/report finance-report 经营摘要`；
  默认 `paper-report`）；有附件先入库，无附件沿用本聊天已选中文档。报告逐句附原文块与页码，
  末尾给回溯摘要，Markdown 在文档服务数据目录 `reports/<report_id>/report.md`。
- 知识图谱：`POST /versions/{id}/graph/build`（`llm_sections=0` 仅确定性层）；
  检索：`GET /versions/{id}/retrieve?q=`；指标/回归门：`/flows/{id}/metrics|gate`。
- 详细契约见 `.agents/skills/document-flows/SKILL.md`。

## 模型与运行环境

- 对话模型：`qwen3.5-35b-a3b` @ `http://127.0.0.1:8010/v1`（35B FP8，单卡 RTX 6000D）。
- 小模型路由：`qwen3.5-4b` @ `http://127.0.0.1:8012/v1`（4B int4，`GPU_UTIL=0.09`、
  `MAX_MODEL_LEN=8192`、`--enforce-eager --no-enable-prefix-caching`），供文档图谱
  `profile=small` 使用；主模型/长上下文任务仍走 8010。
- OCR 后端：PaddleOCR-VL-1.8 @ `:8017`（与对话模型共用单卡）。
- 其他已下载模型未常驻：`/auto-tmp/scripts/serve_qwen.sh 27b-int4|4b-int4`。
- Python：vLLM `/auto-tmp/envs/vllm/bin/python`；Paddle `/auto-tmp/envs/paddle/bin/python`；
  文档服务 `/root/dsh/venv/bin/python`。
- 部署总览：`/auto-tmp/DEPLOY_STATUS.md`。