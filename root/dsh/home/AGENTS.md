# AutoDL 容器环境说明（dsh 自动加载 DSH_HOME/AGENTS.md 与工作目录 AGENTS.md）

## 可用的本地模型（OpenAI 兼容；api key 占位 REPLACE_MODEL_KEY）
- `qwen3.5-35b-a3b` → http://127.0.0.1:8010/v1  （单卡 RTX 6000D 85GB，context 65536，多模态，FP8 blockwise）
- 其他已下载但未常驻：`qwen3.8-27b`（:8011，AWQ INT4）、`qwen3.5-4b`（:8012，AWQ INT4）。
  需要时先 `bash /auto-tmp/scripts/serve_qwen.sh 27b-int4`（或 4b-int4），一次只起一个模型。
- 默认模型在 `DSH_HOME/cordis.patch.yml` 的 `agent-default-model`。
- 模型权重目录 `/auto-tmp/models/`。

## 运行环境
- Python（vLLM）：`/auto-tmp/envs/vllm/bin/python`；PaddleOCR：`/auto-tmp/envs/paddle/bin/python`。
- OCR 工具：`cd /auto-tmp/ocr-bench && bash serve_vllm.sh 8017 0` 起服务后，
  `bin/paddle-mineru -p <pdf> -o <dir> -b pipeline -m auto` 解析文档。
- 工作目录 `/root/dsh/workspace`。

## 其他
- 文件沙盒默认 `danger-full-access`（不限制读写），仍请谨慎删除/覆盖。
- 部署与验证总览：`/auto-tmp/DEPLOY_STATUS.md`。