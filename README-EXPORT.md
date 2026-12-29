# DocAgent 源码快照

生成时间为 2026-12-22T15:11:23+08:00。来源为 the AutoDL container 当前磁盘文件。
文件路径按原服务器根目录组织。请先解压到独立目录。进入解压后的顶层目录执行 `sha256sum -c SHA256SUMS` 即可逐文件校验。

## 目录和运行依赖

- 主应用在 `root/dsh`。DocUI v2 包含前端、Python 服务和 MCP。workspace 包含 document_agent、combine_agent、docpack 以及 .agents/skills。home/profiles 包含 headless 和 web 配置。旧版 docui 单独保留。
- `root/dsh/paperweave-src` 是解析工具源码。`root/autodl-tmp/ocr-bench` 包含 PaddleOCR 适配器，原服务器的 /auto-tmp 指向 /root/autodl-tmp。
- Python 3.12 的三个环境在 versions/ 内分别列出已装包版本，供迁移核对。包中保留原项目随附的前端静态库（DuckDB Linux 二进制未收录，按需自行安装 duckdb）。Node.js v22.21.1，@deepseek-ai/dsh 0.2.2-rc.1。需另装 DSH，再把包内 root/node 下定制的 dsh-compaction-basic 0.2.2-rc.1 模块放回对应路径，保留 SmartDoc 压缩逻辑。
- 一键启动入口是 /root/dsh/start_docagent.sh，开机钩子副本为 etc/autodl.sh。默认端口是 OCR 8017、主模型 8010、文档服务 8791、DocUI 6008。部署前核对路径、模型、可用 GPU 和网关。旧文档中的域名与运行状态仅作历史参考。
- 包内未收录模型权重、Python 虚拟环境、完整 Node 依赖树、上传文档、用户会话、服务日志、缓存、历史备份、认证文件和 Git 历史。源码快照需要配齐运行环境后使用。

## 配置

将 root/dsh/docagent.env.example 和 root/dsh/env.sh.example 分别复制为同目录的 docagent.env 和 env.sh，设置为 0600 并填写新值。REPLACE_MODEL_KEY 在 docmodel.sh、两份环境配置以及相应工具之间应保持一致。REPLACE_WORKSPACE_TOKEN 用于文档工作区。REPLACE_SMALL_KEY 用于可选小模型。请使用自己的密钥，避免直接以占位符运行或提交填写后的配置。

以下文件中的凭据已替换，其他源码按原文件内容保留。

- root/dsh/docagent.env.example
- root/dsh/docmodel.sh
- root/dsh/env.sh.example
- root/dsh/home/AGENTS.md
- root/dsh/workspace/docpack/batch_check.py
- root/dsh/workspace/docpack/out/ab_retrieval.py
- root/dsh/workspace/docpack/rewrite.py
- root/dsh/workspace/docpack/subagents.py
- root/dsh/workspace/docpack/tools/ab_crossdoc.py
- root/dsh/workspace/docpack/tools/ab_raw_pdf.py
- root/dsh/workspace/docpack/tools/ab_wide.py
- root/dsh/workspace/docpack/tools/chart_bench.py
- root/dsh/workspace/docpack/tools/chart_pack_bench.py
- root/dsh/workspace/docpack/tools/chart_read.py
- root/dsh/workspace/docpack/vlm_caption.py
