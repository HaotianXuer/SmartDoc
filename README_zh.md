<div align="center">

<img src="docs/assets/logo-color.png" alt="SmartDoc emblem" width="200">

# SmartDoc

**找得到 · 信得过 · 留在本地**

安全、可信、轻量的智能文档处理平台——跑在你自己的硬件上。

[![License](https://img.shields.io/badge/license-Apache--2.0-2E6B4F.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)]()
[![Demo](https://img.shields.io/badge/demo-video-2E6B4F.svg)](docs/assets/demo.mp4)
[![Website](https://img.shields.io/badge/website-GitHub%20Pages-2E6B4F.svg)](https://haotianxuer.github.io/SmartDoc/)

[English](README.md) · [简体中文](README_zh.md)

</div>

<p align="center">
  <a href="https://haotianxuer.github.io/SmartDoc/#demo">
    <img src="docs/assets/demo-preview.gif" alt="SmartDoc 演示——带引用的回答" width="100%">
  </a>
</p>
<p align="center"><sub>▶ <a href="https://haotianxuer.github.io/SmartDoc/#demo"><b>观看 2 分钟完整演示</b></a> &nbsp;·&nbsp; <a href="docs/assets/demo.mp4">demo.mp4</a></sub></p>

![SmartDoc 回答论文问题，引用片段在原文页面上高亮](docs/assets/shot-qa.png)

## 简介

SmartDoc 是一个面向论文、教科书、金融财报和法律文件的智能文档平台。它把 PDF 解析成带页码坐标的章节结构树，支持带页码引用的文档问答、逐句可溯源的报告生成，以及知识图谱构建——全部在本地硬件上运行。

它围绕使用者在把机密文档交给 AI 之前会问的三个问题来设计：

- **内容在哪？** → 本地部署。文档、索引和图谱都留在你的机器上。
- **能不能信？** → 生成内容溯源与证据核验。每条结论都有引用，每个引用都经过检查。
- **有没有东西离开本机？** → 压缩与加速。模型和上下文能放进单张 GPU，联网搜索默认关闭。

## 特性

- **三档模型，一套 harness。** Lite 4B 面向端侧，Turbo 35B-A3B 面向吞吐，Pro 27B 面向长上下文和跨文档分析；换模型不换链路。
- **四类领域，三项功能。** 论文、教科书、金融财报、法律文件；文档问答、可溯源报告生成、结构化解析与知识图谱。
- **五层核验。** 规则预检、轻量 NLI、数值独立复算、大模型复核存疑证据、引用回查。
- **四层压缩。** 模型量化、文档按需阅读、上下文压缩（Token −93.3%）、推理加速。
- **模块化智能体设计。** Harness 负责规划与作答，MCP 工具负责解析、检索、精读、计算与核验；每一步都留下输入、输出和来源页码。

## 模型

| 档位 | 模型 | 精度 | 权重大小 | 适用场景 |
| --- | --- | --- | --- | --- |
| **Lite** | SmartDoc-4B | INT4 AWQ | 4.06 GB | 端侧与离线场景、路由、分类、简单抽取 |
| **Turbo** | SmartDoc-35B-A3B | INT8 | 38.38 GB | 高吞吐文档处理；MoE，激活约 3B 参数 |
| **Pro** | SmartDoc-27B | BF16 | 55.59 GB | 长上下文、跨文档推理、最终作答 |

单卡 80 GB 最高支持 2M 上下文。

### 评测结果

评测集为 SciDoc blind 220（220 题，全页图输入，严格 JSON 输出协议）：

| 模型 | 精度 | 严格准确率 | 过滤后准确率 |
| --- | --- | ---: | ---: |
| SmartDoc-27B | BF16 | **94.55%** | 94.55% |
| SmartDoc-27B | NVFP4 | 91.82% | 92.66% |
| SmartDoc-35B-A3B | INT8 | 10.00% | **91.67%** |
| SmartDoc-4B | BF16 | 62.73% | 80.23% |
| SmartDoc-4B | INT4 AWQ | 51.82% | 80.28% |

严格准确率按固定分母 220 计，格式不合法计为错误；过滤后准确率只对合法 JSON 计分，是诊断口径。Turbo 的严格分主要受冻结协议下的输出格式遵从影响，其知识能力并不弱（过滤后 91.67%）。

## 工作原理

```mermaid
flowchart LR
    U[用户] --> H[Agent Harness<br/>意图 · 规划 · 工具调度 · 上下文]
    H -->|MCP| P[解析<br/>结构与坐标]
    P --> R[检索<br/>混合检索]
    R --> D[精读<br/>页级证据]
    D --> C[计算<br/>独立复算]
    C --> V[核验<br/>五层检查]
    V --> A[带引用的答案 / 报告 / 图谱]
```

| 阶段 | 做什么 | 工具 |
| --- | --- | --- |
| 解析 | PDF → 页码坐标、章节、表格、图、公式 | PaperWeave · MinerU · PaddleOCR-VL |
| 检索 | 候选章节与文本块 | BM25 · Embedding · RRF 融合 |
| 精读 | 抽取原句作为证据，保留块 ID 和页码 | Reader · 证据提取 |
| 计算 | 对解析后的表格做只读参数化查询 | DuckDB · Decimal |
| 核验 | 支持度、数值与引用标签检查 | 规则检查 · MiniCheck · mDeBERTa NLI · 模型复核 |
| 引用 | 带可追溯来源的答案、报告与图谱 | 引用回查 · 覆盖报告 |

### 五层核验

1. **规则预检**——与原文做字面匹配和数字一致性检查。
2. **轻量 NLI**——对不确定陈述用 MiniCheck / mDeBERTa 判断语义支持度。
3. **数值独立复算**——对原文中出现的操作数做确定性 Decimal 复算。
4. **大模型复核**——对存疑证据做一次独立调用判断。
5. **引用回查**——逐条检查证据标签和计算标签是否真的写进了正文。

当文档里没有答案时，SmartDoc 会如实说明，而不是编一个数字。

### 四层压缩

| 层级 | 技术 | 效果 |
| --- | --- | --- |
| 模型压缩 | INT8 / INT4 AWQ / NVFP4 量化 | 4B 权重 9.34 → 4.06 GB（−56.5%） |
| 文档压缩 | 按需阅读、分片覆盖检查、紧凑证据包 | 数值问答案例读取占比 57.1% |
| 上下文压缩 | 历史摘要、关键消息保留、工具调用对保护 | 单次会话 33,056 → 2,213 Token（−93.3%） |
| 推理加速 | FP8 KV Cache、Prefix Caching、MTP、投机解码 | 降低 Prefill 与 Decode 开销 |

## 快速开始

单卡部署共四个服务：PaddleOCR-VL（`:8017`）、模型槽位（`:8010`）、Document Agent 服务（`:8791`）和 Web UI（`:6008`）。

```bash
# 1. 克隆并进入仓库
git clone https://github.com/HaotianXuer/SmartDoc.git
cd SmartDoc

# 2. 配置密钥（填写后的文件不要提交）
cp root/dsh/docagent.env.example root/dsh/docagent.env
cp root/dsh/env.sh.example root/dsh/env.sh

# 3. 安装 Python 环境和 agent harness
bash root/install_docagent.sh
bash root/install_dsh.sh

# 4. 选择模型档位并启动
bash root/dsh/docmodel.sh use 35b     # 35b | 27b | 4b
bash root/dsh/start_docagent.sh
```

说明：

- 运行要求：Python 3.11+、Node.js 22（agent harness）和单张 GPU（参考部署为单卡 80 GB RTX 6000D，vLLM 推理）。
- 脚本默认使用服务器目录（`/root/dsh`、`/auto-tmp`），请按自己的机器调整路径。
- 模型权重不包含在本仓库中。
- `docmodel.sh` 同一时间只在 GPU 上放一个模型，各档位用同一个端点对外服务，切换档位时其余组件不用改。
- API Key 和工作区令牌从 `docagent.env` / `env.sh` 读取，请使用自己的值，并把这两个文件权限设为 `0600`。

## 仓库结构

```text
root/
├── dsh/
│   ├── docui-v2/            # Web UI、API 适配服务、MCP 服务
│   ├── workspace/
│   │   ├── document_agent/  # 入库、规划、检索、核验
│   │   ├── combine_agent/   # 材料层 + 主答链路
│   │   ├── docpack/         # 混合检索、表格修复、评测
│   │   └── .agents/skills/  # 智能体技能（document-reading、document-flows、docui-qa）
│   ├── home/                # harness profile（web / headless）
│   ├── paperweave-src/      # 文档解析器源码
│   ├── docmodel.sh          # 单卡模型槽位
│   └── start_docagent.sh    # 一键启动
├── autodl-tmp/ocr-bench/    # PaddleOCR-VL 适配器
├── install_docagent.sh
└── install_dsh.sh
```

## 相关链接

- 项目主页：<https://haotianxuer.github.io/SmartDoc/>
- 演示视频：[docs/assets/demo.mp4](docs/assets/demo.mp4)
- Hugging Face：<https://huggingface.co/htzhu/SmartDoc>
- English README: [README.md](README.md)

## 引用

```bibtex
@misc{smartdoc2026,
  title  = {SmartDoc: Secure, Trustworthy, Lightweight Document Intelligence},
  author = {SmartDoc Team},
  year   = {2026},
  url    = {https://github.com/HaotianXuer/SmartDoc}
}
```

## 许可

[Apache-2.0](LICENSE)

## 致谢

SmartDoc 的 agent loop 基于 DeepSeek harness（DSH）构建。文档解析使用 PaperWeave（MIT）、MinerU 和 PaddleOCR-VL；支持度检查使用 MiniCheck 和 mDeBERTa；计算使用 DuckDB。感谢这些开源项目及其社区。
