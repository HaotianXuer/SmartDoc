"""combine_agent — 把 docpack 候选导航、document_agent 覆盖式编排、
MiniCheck/NLI 预过滤、DuckDB 只读计算、SmartDoc 压缩与 MCP/persona
组合成一条可运行的文档处理链。

本模块只放路径与参数，所有路径都可由环境变量覆盖。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENDOR = ROOT / "vendor"
REPORTS = ROOT / "reports"

# 测试语料：PaperWeave 已解析的 3 篇 MOT 论文（含 734 blocks、109 张表）
DEFAULT_CORPUS = Path(os.environ.get(
    "COMBINE_CORPUS", "/home/user/agent/DSH/workspace/paperweave-trial"))

DOC_TOOLKIT = Path("/home/user/agent/DSH/doc_toolkit")
MODELS = Path(os.environ.get("COMBINE_MODELS", str(DOC_TOOLKIT / "models")))
MINICHECK_VENDOR = DOC_TOOLKIT / "vendor" / "MiniCheck"
MINICHECK_MODEL = MODELS / "MiniCheck-Flan-T5-Large"
NLI_MODEL = MODELS / "mDeBERTa-v3-base-mnli-xnli"
BGE_M3 = Path(os.environ.get("COMBINE_BGE_M3", "/data/zt/models/BAAI_bge-m3"))
TOKENIZER_JSON = Path(os.environ.get(
    "COMBINE_TOKENIZER", "/home/user/models/Qwen3.6-27B/tokenizer.json"))


@dataclass
class Config:
    corpus: Path = DEFAULT_CORPUS
    # 单条 reader 请求的原文预算（tokens）；document_agent 默认更小，这里留余量
    raw_limit: int = 6000
    overlap_blocks: int = 1
    # 候选导航
    bge_m3: Path = BGE_M3
    candidate_min_sections: int = 3
    candidate_max_sections: int = 8
    candidate_relative_floor: float = 0.35
    candidate_token_floor: float = 0.12
    fts_limit: int = 60
    rrf_k: int = 60
    dense: str = "off"           # off | on | auto
    rewrite: str = "deterministic"   # deterministic | llm | off
    # 预过滤
    prefilter: str = "auto"      # auto | lexical | nli | minicheck
    prefilter_device: str = "cpu"
    # 计算
    duckdb_enabled: bool = True
    # 压缩（对齐 SmartDoc handover：context 32768 / 0.7 / 4096 / 3072 / 2048）
    context_window: int = 32768
    compact_ratio: float = 0.7
    compact_headroom: int = 4096
    summary_max: int = 3072
    retain_tokens: int = 2048
    # 产品层：默认接本机 Qwen（:8000），可用环境变量覆盖到任意 OpenAI 兼容服务
    llm_base_url: str = os.environ.get(
        "COMBINE_LLM_BASE_URL", "http://127.0.0.1:8000/v1")
    llm_model: str = os.environ.get("COMBINE_LLM_MODEL", "qwen38-27b")
    llm_key_env: str = os.environ.get("COMBINE_LLM_KEY_ENV", "COMBINE_LLM_API_KEY")
    llm_key_default: str = os.environ.get("COMBINE_LLM_KEY_DEFAULT", "local-dev-key")
    answer_mode: str = os.environ.get("COMBINE_ANSWER_MODE", "llm")  # llm | extractive
    # 运行
    verbose: bool = False
    reports: Path = field(default_factory=lambda: REPORTS)

    @property
    def compact_threshold(self) -> int:
        return int(self.context_window * self.compact_ratio)

    @property
    def effective_context(self) -> int:
        return self.context_window - self.compact_headroom