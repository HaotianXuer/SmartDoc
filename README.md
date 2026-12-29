<div align="center">

<img src="docs/assets/logo-color.png" alt="SmartDoc emblem" width="200">

# SmartDoc

**Find it. Trust it. Keep it local.**

Secure, trustworthy, and lightweight document intelligence — on your own hardware.

[![License](https://img.shields.io/badge/license-Apache--2.0-2E6B4F.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)]()
[![Demo](https://img.shields.io/badge/demo-video-2E6B4F.svg)](docs/assets/demo.mp4)
[![Website](https://img.shields.io/badge/website-GitHub%20Pages-2E6B4F.svg)](https://haotianxuer.github.io/SmartDoc/)

[English](README.md) · [简体中文](README_zh.md)

</div>

<p align="center">
  <a href="https://haotianxuer.github.io/SmartDoc/#demo">
    <img src="docs/assets/demo-preview.gif" alt="SmartDoc demo — cited answers" width="100%">
  </a>
</p>
<p align="center"><sub>▶ <a href="https://haotianxuer.github.io/SmartDoc/#demo"><b>Watch the 2-minute demo</b></a> &nbsp;·&nbsp; <a href="docs/assets/demo.mp4">demo.mp4</a></sub></p>

![SmartDoc answering a question about a paper, with the cited passage highlighted on the source page](docs/assets/shot-qa.png)

## Overview

SmartDoc is a document AI platform for papers, textbooks, financial reports, and legal documents. It parses a PDF into a page-coordinate structure tree, answers questions with page-level citations, drafts cited reports, and builds a knowledge graph — all on local hardware.

It is built around three questions people ask before handing a confidential document to an AI assistant:

- **Where is it?** → Local deployment. Documents, indexes, and graphs stay on your machine.
- **Can I trust it?** → Provenance and verification. Every claim is cited and checked.
- **Did anything leave my machine?** → Compression and acceleration. Models and context fit on a single GPU, and web search is off by default.

## Highlights

- **Three model tiers, one harness.** Lite 4B for on-device use, Turbo 35B-A3B for throughput, Pro 27B for long-context and cross-document work. Swap the tier without changing the pipeline.
- **Four domains, three functions.** Papers, textbooks, financial reports, and legal documents; document QA, cited report generation, and structured parsing with knowledge graphs.
- **Five layers of verification.** Rule pre-check, lightweight NLI, independent numeric re-computation, model review of doubtful evidence, and citation lookup.
- **Four layers of compression.** Model quantization, on-demand document reading, context compaction (−93.3% tokens), and inference acceleration.
- **Modular agent design.** The harness plans and writes; MCP tools parse, retrieve, read, compute, and verify. Every step leaves an input, an output, and a source page behind.

## Models

| Tier | Model | Precision | Weights | Best for |
| --- | --- | --- | --- | --- |
| **Lite** | SmartDoc-4B | INT4 AWQ | 4.06 GB | On-device and offline use, routing, classification, simple extraction |
| **Turbo** | SmartDoc-35B-A3B | INT8 | 38.38 GB | High-throughput document processing; MoE with ~3B active parameters |
| **Pro** | SmartDoc-27B | BF16 | 55.59 GB | Long context, cross-document reasoning, final answers |

Up to 2M tokens of context on a single 80 GB GPU.

### Results

Evaluated on SciDoc blind 220 (220 questions over full-page images, strict JSON output protocol):

| Model | Precision | Strict accuracy | Filtered accuracy |
| --- | --- | ---: | ---: |
| SmartDoc-27B | BF16 | **94.55%** | 94.55% |
| SmartDoc-27B | NVFP4 | 91.82% | 92.66% |
| SmartDoc-35B-A3B | INT8 | 10.00% | **91.67%** |
| SmartDoc-4B | BF16 | 62.73% | 80.23% |
| SmartDoc-4B | INT4 AWQ | 51.82% | 80.28% |

Strict accuracy uses a fixed denominator of 220: format failures count as wrong. Filtered accuracy scores only valid JSON outputs and is a diagnostic measure. Turbo's strict score is dominated by output-format compliance under the frozen protocol, while its knowledge stays strong (91.67% filtered).

## How it works

```mermaid
flowchart LR
    U[User] --> H[Agent harness<br/>intent · planning · tool dispatch · context]
    H -->|MCP| P[Parse<br/>structure &amp; coordinates]
    P --> R[Retrieve<br/>hybrid search]
    R --> D[Read<br/>page-level evidence]
    D --> C[Compute<br/>re-calculation]
    C --> V[Verify<br/>five checks]
    V --> A[Cited answer / report / graph]
```

| Stage | What it does | Tooling |
| --- | --- | --- |
| Parse | PDF → page coordinates, sections, tables, figures, formulas | PaperWeave · MinerU · PaddleOCR-VL |
| Retrieve | Candidate sections and blocks | BM25 · embeddings · reciprocal rank fusion |
| Read | Extract evidence as original sentences with block IDs and pages | Reader · evidence extraction |
| Compute | Read-only, parameterized queries over parsed tables | DuckDB · Decimal |
| Verify | Support, numbers, and citation labels | Rule checks · MiniCheck · mDeBERTa NLI · model review |
| Cite | Answers, reports, and graphs with traceable sources | Citation lookup · coverage report |

### Five-layer verification

1. **Rule pre-check** — literal match and numeric consistency against the source.
2. **Lightweight NLI** — MiniCheck / mDeBERTa support check for uncertain claims.
3. **Independent numeric re-computation** — deterministic Decimal arithmetic on operands found in the source.
4. **Model review** — a separate call judges doubtful evidence on its own.
5. **Citation lookup** — every evidence tag and calculation tag is checked against what the answer actually cites.

When the document does not contain the answer, SmartDoc says so rather than inventing a number.

### Four-layer compression

| Layer | Technique | Effect |
| --- | --- | --- |
| Model | INT8 / INT4 AWQ / NVFP4 quantization | 4B weights: 9.34 → 4.06 GB (−56.5%) |
| Document | On-demand reading, shard coverage checks, compact evidence packs | 57.1% of pages read on a numeric QA case |
| Context | History summaries, key message retention, tool-call pair protection | 33,056 → 2,213 tokens per session (−93.3%) |
| Inference | FP8 KV cache, prefix caching, MTP, speculative decoding | Lower prefill and decode cost |

## Quick start

A single-GPU deployment runs four services: PaddleOCR-VL on `:8017`, the model slot on `:8010`, the Document Agent service on `:8791`, and the web UI on `:6008`.

```bash
# 1. Clone and enter the repository
git clone https://github.com/HaotianXuer/SmartDoc.git
cd SmartDoc

# 2. Configure keys (never commit the filled-in files)
cp root/dsh/docagent.env.example root/dsh/docagent.env
cp root/dsh/env.sh.example root/dsh/env.sh

# 3. Install the Python environment and the agent harness
bash root/install_docagent.sh
bash root/install_dsh.sh

# 4. Pick a model tier, then start everything
bash root/dsh/docmodel.sh use 35b     # 35b | 27b | 4b
bash root/dsh/start_docagent.sh
```

Notes:

- Requirements: Python 3.11+, Node.js 22 for the agent harness, and one GPU (the reference deployment runs on a single 80 GB RTX 6000D with vLLM).
- The scripts assume the server layout (`/root/dsh`, `/auto-tmp`). Adjust the paths for your machine.
- Model weights are not included in this repository.
- `docmodel.sh` keeps one model on the GPU at a time and serves every tier under the same endpoint, so the rest of the stack does not change when you switch tiers.
- API keys and workspace tokens are read from `docagent.env` / `env.sh`. Use your own values and keep both files at mode `0600`.

## Repository layout

```text
root/
├── dsh/
│   ├── docui-v2/            # web UI, API adapter, MCP server
│   ├── workspace/
│   │   ├── document_agent/  # ingestion, planning, retrieval, verification
│   │   ├── combine_agent/   # material layer + answer chain
│   │   ├── docpack/         # hybrid retrieval, table repair, benchmarks
│   │   └── .agents/skills/  # agent skills (document-reading, document-flows, docui-qa)
│   ├── home/                # harness profiles (web / headless)
│   ├── paperweave-src/      # document parser source
│   ├── docmodel.sh          # single-GPU model slot
│   └── start_docagent.sh    # one-command startup
├── autodl-tmp/ocr-bench/    # PaddleOCR-VL adapter
├── install_docagent.sh
└── install_dsh.sh
```

## Links

- Project page: <https://haotianxuer.github.io/SmartDoc/>
- Demo video: [docs/assets/demo.mp4](docs/assets/demo.mp4)
- Hugging Face: <https://huggingface.co/htzhu/SmartDoc>
- 中文说明: [README_zh.md](README_zh.md)

## Citation

```bibtex
@misc{smartdoc2026,
  title  = {SmartDoc: Secure, Trustworthy, Lightweight Document Intelligence},
  author = {SmartDoc Team},
  year   = {2026},
  url    = {https://github.com/HaotianXuer/SmartDoc}
}
```

## License

[Apache-2.0](LICENSE)

## Acknowledgements

SmartDoc's agent loop builds on the DeepSeek harness (DSH). Document parsing uses PaperWeave (MIT), MinerU, and PaddleOCR-VL; support checking uses MiniCheck and mDeBERTa; computation uses DuckDB. Thanks to the open-source community behind these projects.
