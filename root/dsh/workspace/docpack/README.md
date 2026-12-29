# docpack — 文档专用上下文压缩原型

上一轮讨论的结论是：**文档解析场景里文档占 90% 上下文，压缩应当只针对“下一轮要重带的文档内容”**。
这个原型把那条结论落成可运行的代码，并给出“压缩前后是否一致”的验收手段。

它不替代 PaperWeave：PaperWeave 负责解析、分块、建索引；docpack 负责**按预算挑证据、保真渲染、验收**。

## 用法

```bash
PY=/home/sxz/miniconda3/envs/sxz_C/bin/python
PV=/tmp/paperweave-trial.9XnSqbKm/venv/bin/python   # 带 PyMuPDF / MinerU 的环境

# 1) 生成一份证据包（按 Qwen tokenizer 精确计量）
$PY docpack.py pack "OC-SORT 和 ByteTrack 在 MOT20 上的 HOTA、MOTA 分别是多少？" \
    --budget 8000 --out out/mot20_pack.md

# 2) 一致性验收：全文 / 压缩 / 预算内证据 三种上下文互相比对
#    --docs 指问题实际针对的文档；不加则会把整个语料当成"必须有"
$PY docpack.py audit "OC-SORT 和 ByteTrack 在 MOT20 上的 HOTA、MOTA 分别是多少？" \
    --budget 8000 --docs doc_2b5453384ed60b6e --out out/audit_mot20_scoped_8000.json

# 3) 超长文档分批：按块切批，报告覆盖是否完整
$PY docpack.py plan doc_fc01521f4d4724ba --batch-tokens 8000 --out out/plan_survey_8000.json

# 4) 压缩后回查：给引用，取回原文块
$PY docpack.py fetch doc_fc01521f4d4724ba:blk_3c24c69c7e2bafee5b6b:p26

# 5) 分批是否真读全：逐批问模型，再与索引里的表号核对
$PY batch_check.py doc_fc01521f4d4724ba --plan out/plan_survey_8000.json --metric HOTA

# 6) 压缩后能否靠引用取回数值
$PY compact_recall.py doc_2b5453384ed60b6e --budget 8000 \
    "OC-SORT 和 ByteTrack 在 MOT20 上的 HOTA、MOTA 分别是多少？"

# 7) 图表：裁图 + 视觉描述（描述会写回 figure_text.jsonl，可检索可引用）
$PY figures.py --corpus ../paperweave-trial --report out/figures_report.json
$PY vlm_caption.py --corpus ../paperweave-trial --port 8011

# 8) 扫描件探针：造一张无文字层 PDF，再解析并校验其中的数值表
$PV tools/make_scan_probe.py --pdf ../paperweave-trial/pdfs/<论文>.pdf --page 6 --out /tmp/scan_probe/scan.pdf
$PY tools/check_scan_probe.py --corpus /tmp/pw_scan_corpus

# 9) 回归测试（81 个：docpack / 跨页表 / 多级表头 / 引用范围 / 聚合器 / 图表读数）
$PY -m unittest discover -p "test_*.py"

# 10) 「求极值」类问题：由索引算，不交给模型（5/5，确定性，0 次模型调用）
$PY tools/aggregate_bench.py --corpus ../corpus-wide --out out/aggregate_bench.json

# 11) 文档路由随语料规模的行为（6/12/30/60/120 篇，注入近重复做压力）
$PY tools/route_scale.py --corpus ../corpus-wide --out out/route_scale.json

# 12) 图表：像素读数 vs 只有文字描述（需要 :8011 的 Qwen2.5-VL-7B）
$PY tools/chart_bench.py --corpus ../corpus-wide --out out/chart_bench.json

# 13) 表注归属修复（MinerU 按阅读顺序分 caption，不按几何）
$PY tools/repair_captions.py --corpus ../corpus-wide --report out/caption_repair.json

# 14) 子代理探针答案重打分（不重跑模型；改评分口径时用）
$PY tools/rescore_probe.py out/subagent_probe_full7.json

# 15) 图表读数：逐图读一次 → 与本论文表格互证 → 只把通过的那几条写进索引
$PY tools/chart_read.py --corpus ../corpus-wide   # 需要 :8011 的 Qwen2.5-VL-7B
$PY tools/reparse_chart.py                        # 改解析器后重解析，0 次 GPU 调用
$PY tools/verify_chart_read.py --write            # 表格互证；当前通过 1 张 / 7 点
$PY tools/sync_layers.py --corpus ../corpus-wide --include-figures --include-charts
$PY tools/chart_pack_bench.py                     # 端到端；chart_lines=0 的用例标 invalid
$PY tools/attribute_chart_errors.py               # 65 张逐张归因（文本/裁切/模型/解析/表格）
```

检索默认走 `hybrid`（BM25 + bge-m3 稠密 + 查询改写）。`--retrieval bm25` 可复现纯词法基线，
`--retrieval dense` 只看向量。查询改写只作用于 hybrid：纯 BM25 上加了也没有增益（见下表），白付一次模型调用。

`audit` 的 `pack_vs_compact` 用 2× 预算的包当"压缩前"基线，用于回答“压缩这一步本身有没有改数”。
`--wide-factor` 可调这个倍数。

默认语料 `--corpus` 指向 `../paperweave-trial`，默认 tokenizer 指向
`/home/sxz/agent/models/Qwen3.5-35B-A3B`（只读文件，不占 GPU）。

## 打包规则

| 顺位 | 来源 | 目的 |
|---|---|---|
| 1 | FTS5 命中块 | 直接证据 |
| 1 | 命中页上的数值表格 | 保留原始数值，整表不截断 |
| 2 | 命中页的相邻块 | 表注、条件、定义 |
| 3 | 命中章节的背景块 | 章节语境 |
| 4 | 范围内其余数值表（`table-catalog`） | 预算有余时补齐对照表，预算不足直接丢 |

- **表格整块保留**：HTML 表压成 Markdown，`colspan` 展开，表号与标题钉在表前。
- **表头按真实列宽归一**：多行表头（上方一行是窄的分组合并行）先补齐到最宽行，再合并成型。
  否则会按分组行宽度截断，最后一列数值静默消失（Table 4 曾丢 7 个 KITTI 数值）。
- **图注/页码/页眉降级**：它们很少回答定量问题，却常占掉预算。
- **超预算不硬塞**：放不下的块被丢弃并计数（`blocks_dropped`），绝不截断一张表。
- **页码必须带文档 ID**：不同论文的 `page_index` 会重叠，热页/邻域一律按
  `(document_id, page_index)` 比较，否则 A 论文的第 7 页会拉进 B 论文的第 7 页。
- **图块靠数字钉住**：问题里出现「图 N / Figure N」且该图有视觉描述时，无条件以
  `figure-anchor` 入包（tier `-1`，高于一切检索命中）。图注与问题几乎不共享词，
  FTS/dense 都给它接近 0 分，靠分数永远选不中。该判定必须放在 `score > 0` 之前。
- **图块的两段文本**：`图注原样保留` + `\n[visual] <VLM 描述>`。引用时用图注，回答内容可用描述；
  包内渲染追加 `[image: assets/figures/xxx.jpg]`，多模态请求可直接挂这张图。
- **跨页表在载入时合并**：`tables.stitch()` 以「同文档 + 相邻页 + 无新表号 + 表头重复」为判据，
  保守合并后所有消费者（pack/audit/fetch）看到同一份行。判据不满足就不合并——错并比漏并更糟。

## 验收口径

`audit` 不只比较“文本像不像”，而是把数值抽成结构化事实再比。事实键是
`(文档, 表号, 数据集, 行号, 列号, 单元格内序号)`：两篇论文都叫 “Table 3” 不会互相覆盖，
同一行里多个数值、`colspan` 展开后重名的空列也各占一个键。散文键同样带文档 ID 和句内序号，
比对前先剥离 `[12, 13-15]` 这类引用编号——它们不是测量值。

`audit` 输出三组互不代替的结论：

| 字段 | 回答的问题 | 预算不足时 |
|---|---|---|
| `fidelity` | 已经进包的每张表，是不是一格不少、一格没改 | 与预算无关，必须 `intact` |
| `coverage` | 范围内该有的数值表，进了几张；没进的列出来 | 会低，`complete=false` |
| `pack_vs_full` | 拿全文当基线，包里少了哪些**与问题相关**的数值 | 明确报缺口，不假装通过 |

`pack_vs_full.consistent` 只统计命中问题词的事实（表注、列名、行名任一命中），
所以“Survey 里一张 DanceTrack 消融表没进包”不会被算成本题漏答；
`tables_consistent` 则是严格全量口径，预算装不下所有表时它就应当是 `false`。

这三项的分工是刻意的：压缩可能**丢块**（coverage 下降，可接受）也可能**改坏数字**
（fidelity 失败，不可接受），过去只看一个总数会把两者混为一谈。

## 语料范围（两套，互相独立）

| 语料 | 篇数 | 用途 |
|---|---|---|
| `../paperweave-trial` | 3 | 早期单篇/跨篇基准、扫描件探针、prompt 敏感性实验 |
| `../corpus-wide` | 6 | 本轮主战场：路由、聚合器、8 题三通道对比、65 张图 |

`corpus-wide` 多了 CenterTrack / BoT-SORT / GRB 三天体物理论文，专门用来测"多篇 + 干扰项"。
两套语的 `document_id` 不同，**不要混用 gold**——旧语料的 69.62、63.68 在新语料里不存在
（详见 `../corpus-wide/README.md` 与 `../../REPORT_2026-11-26.md` 第八节）。

### paperweave-trial（3 篇）明细

`--corpus` 默认是 `../paperweave-trial`，现在包含 3 篇论文：

| document_id | 论文 | 页数 |
|---|---|---|
| `doc_2b5453384ed60b6e` | Observation-Centric SORT (OC-SORT) | 11 |
| `doc_3c9458961a9960ef` | CD-RMOT-Bench（跨域指代 MOT 基准） | 19 |
| `doc_fc01521f4d4724ba` | Tracking-by-detection in MOT: Survey and Experiments | 32 |

PDF 原件：Survey 与 CD-RMOT-Bench 在 `../corpus-sources/pdfs/`（下载来源与 sha256 记录在
`../corpus-sources/meta/downloads.json`）；OC-SORT 由上一轮测试直接提供，保存在
`../paperweave-trial/pdfs/`。

**审计应当用 `--docs` 指定范围。** 不加时基线是全语料全文：此时 `coverage` 与
`tables_consistent` 反映的是整个书库（必然偏低），不是本题答错。`consistent` 仍按问题词
过滤，但跨库时热页/章节邻域也会混入别篇，结论不如限定范围时干净。
限定范围后的数字才是“压缩是否可靠”的证据。

## 实测（单篇 OC-SORT，Qwen token 计量）

| 问题 | 预算 | 包 token | 压缩比 | 表覆盖 | 保真 | 一致 |
|---|---|---|---|---|---|---|
| MOT20 HOTA/MOTA | 8000 | 7971 | 43.8% | 7/7 | 完好 | 是 |
| MOT20 HOTA/MOTA | 12000 | 10545 | 59.0% | 7/7 | 完好 | 是 |
| KITTI HOTA/MOTA | 8000 | 7945 | 44.5% | 7/7 | 完好 | 是 |
| KITTI HOTA/MOTA | 12000 | 10944 | 61.3% | 7/7 | 完好 | 是 |
| DanceTrack HOTA | 8000 | 7947 | 44.5% | 7/7 | 完好 | 是 |
| DanceTrack HOTA | 12000 | 10783 | 60.4% | 7/7 | 完好 | 是 |
| ORU/OCM 消融 | 8000 | 7959 | 44.5% | 7/7 | 完好 | 是 |
| ORU/OCM 消融 | 12000 | 11935 | 66.8% | 7/7 | 完好 | 是 |
| ORU/OCM 方法 | 8000 | 7957 | 44.5% | 7/7 | 完好 | 是 |
| ORU/OCM 方法 | 12000 | 11966 | 67.0% | 7/7 | 完好 | 是 |
| MOT20 HOTA/MOTA | 2000 | 1970 | 11.0% | 2/7 | 完好 | 否（预算不足，如实报缺口） |

逐条数值断言仍由 `test_docpack` 的反向对照覆盖（把 62.1 改成 61.3 必须被抓出来），
审计统计只是聚合视图。完整数据见 `out/matrix_results.json`。

> 上表混合了两轮测量：切片与打包规则未变，但检索侧加入了查询改写与两个缓存修复。
> 最后一行与 MOT20 行是修复后重测的值（7971 tokens / 43.8%），其余行为同口径的早期测量。

CD-RMOT-Bench（范围内 6 张数值表）：

| 问题 | 预算 | 包 token | 压缩比 | 表覆盖 | 保真 | 一致 |
|---|---|---|---|---|---|---|
| 基准包含哪些数据集、规模 | 12000 | 11,958 | 50.5% | 6/6 | 完好 | 是 |
| vKITTI 上的 HOTA | 12000 | 11,966 | 50.6% | 6/6 | 完好 | 是 |

跨文档（OC-SORT + Survey，全文 39,022 tokens，范围内 23 张数值表）：

| 预算 | 包 token | 压缩比 | 进包表 | 保真 | 数值一致 |
|---|---|---|---|---|---|
| 16000 | 15,951 | 30.0% | 13/23 | 13/13 完好 | 否（781 格未进包） |
| 24000 | 23,945 | 45.0% | 21/23 | 21/21 完好 | 否（105 格未进包） |
| 32000 | 31,816 | 59.8% | 23/23 | 23/23 完好 | 是（0 缺失、0 改动） |

反向对照：把 Table 2 里 OC-SORT 的 `HOTA=62.1 / MOTA=75.5` 手动改成 ByteTrack 的
`61.3 / 77.8`，校验器立刻报 `tables_consistent=false`，并精确指出这两个单元格。

## 图表视觉：从「只有标题」到能回答图里的问题

MinerU 给图块保留的是图注文字，图片本身在 PDF 路径下常有、在 office 路径下几乎全无。
两条修复叠加后，图才真正可检索、可引用：

1. **`figures.py` 取图，原生裁图优先。** 若 MinerU 的 JSON 里有 `img_path`，直接复制它的裁图
   （1020×415 这类原生分辨率）；没有才用 PyMuPDF 按 bbox 重裁。重裁必须先判别坐标空间：
   语料存的是 **0–1000 归一化坐标**，当点坐标用会切掉右半张图。判据是
   `max(x1,y1) > 页宽高 × 1.05`。即使纠正坐标，重裁仍会切掉溢出块框的部分，
   所以原生裁图才是正解。
2. **`vlm_caption.py` 把图变成文本。** 本地 Qwen2.5-VL-7B 对每张图输出 3–6 行事实
   （组件、箭头、图例、坐标轴、图中打印的数字），缓存在 `papers/<doc>/figure_text.jsonl`。
   `load_corpus` 把它作为 `\n[visual] ...` 追加到图注之后，于是稠密检索、包内渲染和审计
   都把它当成正文。

端到端验证（Survey 的 Figure 1，问题点名「Kalman Filter Update Strategy 框里列了哪三种策略」）：

| 上下文 | 回答 | 结论 |
|---|---|---|
| 只有图注文本 | 「滤波器更新 / 量测更新 / 状态预测」 | 错，这三个词来自图注 |
| 图注 + 视觉描述 + 裁图 | **CKWU / ORU / ReID Feature Update** | 对，来自图内文字 |

当前语料 65 张图，65 张有原生裁图、65 条视觉描述（`out/figures_wide.json`、`vlm_caption.py`）。

**图表数值 vs 图表语义**（`tools/chart_bench.py`，`out/chart_bench.json`）：
同一张裁图，纯文字路径（图注 + `[visual]` 描述）与附图路径的差别是决定性的。

| 问法 | 只有文字描述 | 裁图 + Qwen2.5-VL-7B |
|---|---|---|
| 「图中 ByteTrack 的 MOTA / FPS」 | 0/4 题（模型明确说「片段没有数据点」） | **3/4 题，7/8 值** |
| 整图逐点读表（12 个点，348 tokens） | — | 12/12 点读出，抽查 5/5 在 ±1.5 内 |

`want` 里的 gold 全部取自**论文自己的表**（例如 ByteTrack 的 MOTA 80.3 / FPS 29.6 在 Table 4、
MOT20 的 IDF1 75.2 在 Table 5）。这一栏测的是「挂图当场读」，**不是**「缓存读数进索引」——
后者只有 1/65，见下一节。两者不要混为一谈。

结论很干脆：**图的「讲了什么」靠描述就够，图的「数值是多少」必须有像素**。
描述里写的是「横轴 FPS、纵轴 MOTA」，而读数要求落在网格线上——这是两件事。
所以包内图块永远同时带 `[visual]` 文本和 `[image: assets/...]` 路径，不是二选一。

### 把读数缓存下来：`tools/chart_read.py`（避免每次查询都挂图）

挂图能读数，但每次查询都挂图有代价：一张裁图 350–1800 prompt tokens，而且调用方必须
记得挂。更省的做法是**每张图只读一次**，把点值写进块文本，查询时随检索进入证据包。

```bash
python tools/chart_read.py --corpus ../corpus-wide   # 读全量（要 :8011 的 VLM）
python tools/reparse_chart.py                        # 改解析器后重解析，0 次 GPU
python tools/verify_chart_read.py --write            # 与本论文表格互证，决定入库
python tools/sync_layers.py --corpus ../corpus-wide --include-figures --include-charts
python tools/chart_pack_bench.py                     # 端到端对照（会标出无效用例）
python tools/attribute_chart_errors.py               # 65 张逐张归因
```

缓存条目长这样（`[chart]` 行追加在 `[visual]` 之后，`[image:]` 仍在渲染时挂）：

```
[chart] 读自图中坐标轴，约 ±1.5：ByteTrack≈(75, 78); FairMOT≈(73, 77.5); ...
```

`≈` 与「约 ±1.5」是刻意的：这是网格线读数，不能当表格单元格引用。

**覆盖率是 1/65（7 个点），而且是刻意压低的。** 65 张逐张归因后（`out/chart_error_attribution.json`）：

| 阶段 | 张数 | 说明 |
|---|---|---|
| 文本门跳过 | 32 | 19 张确实不是坐标图（流程图/跟踪照片/t-SNE）；**11 张真实坐标图被误杀**（9 张只因 `panel` 一词，2 张因描述没写绘图词）；2 张是折线图，无逐点标签 |
| 裁切错 | 2 | PNG 只有轴下沿 + 正文，绘图区在裁切框外 |
| 模型明确读不出 | 3 | 每行都回 `无法读取`（密集多面板） |
| 模型编造 | 8 | 等距斜坡、像素行号、轴刻度当数据、两列 y 完全相同 |
| 形状可疑（无法归属） | 12 | 标签不足/重复/像行号；可能真，但不能当索引事实 |
| 与本文表格矛盾 | 5 | 看着合理的读数，拿同文档表格一对就露 |
| 表格查无此行 | 2 | corner plot，标签是拟合参数 |
| 通过 | 1 | 7 个点两轴全对 |

三道规则各自抓到的假读：

| 规则 | 抓到的假读 |
|---|---|
| `looks_like_plot`：图注写「each frame」「visualization results」→ 不是坐标图 | 拼图被读出 59 个点，全落在 42 像素网格上 |
| `suspicious`：点阵 / 等差斜坡 / 占位符 / 两列 y 完全相同 | 曲线被"读"成 0.01,0.02,…；`OSI` 与 `U` 22 个 y 一模一样 |
| `verify_chart_read`：拿**本文表格**核对，同行不同列 | 等距 2.0 点阵：标签全真、坐标全假；对数轴上 `3e-7` 与 `0.64` 差不到 1.5 也算"对上"（已加 3 倍比值约束） |

**端到端那三行旧结论已删。** 重跑发现三个用例里只有一个证据包真的带 `[chart]` 行，
另两个两条通道逐字节相同，"有读数答对"是采样抖动；剩下那条的 gold 又来自被判废的读数，
属于循环论证。bench 现在会输出 `chart_lines=0 → invalid`，不会再给出虚假的 3/3。

真瓶颈按影响排序：**文本门误杀（10 张多面板）> 模型编造（8 张）> 无法归属（12 张）> 裁切（2 张）**。
裁切修起来最便宜，但不是主因。

## 中文检索：为什么加稠密 + 改写

中文问英文论文时，BM25 只能碰运气——问题里的中文不出现在任何英文块里。
`hybrid.py` 有三段，各自可单独关闭：

- **术语表扩展**：把「轨迹/消融/卡尔曼…」映射到论文实际用词。
- **稠密检索**：bge-m3（1024 维，中英跨语言），只对正文与表头编码，表体只留行名，
  避免「所有 HTML 表看起来都一样」。
- **查询改写（`rewrite.py`）**：本地 8006 让模型回答「这篇论文会用哪些英文词」，
  返回纯词表，再按**文档频率**过滤——`multi-object`、`tracking` 这类每页都有的词没有区分度，
  保留会让两个排序都被稀释。结果缓存在 `indexes/query_rewrite.json`，离线服务不可用时静默回退到术语表。

实测（8 个纯中文问题，gold 为人工认定的证据块；预算 8000）：

| 检索 | 全对题数 | 命中块 | 中位名次 |
|---|---|---|---|
| BM25 | 5/8 | 5/10 | 18 |
| dense | 6/8 | 8/10 | 20 |
| hybrid（无改写） | 6/8 | 8/10 | 23 |
| **hybrid + 改写** | **7/8** | **9/10** | **15.5** |

客观基准（29 张数值表，问题由中文术语模板生成，不含原文句子）：

| 检索 | 表召回 | 中位名次 |
|---|---|---|
| BM25 | 27/29 | 10 |
| dense | 28/29 | 10 |
| hybrid（无改写） | 27/29 | 9 |
| **hybrid + 改写** | **29/29** | **7** |

（这两个数字在本轮表头修复后变好，见下一节。）

两项都指向同一结论：**改写只在 hybrid 上有增益**。纯 BM25 加改写仍是 27/29、中位 10（与不加相同），
却多一次模型调用；hybrid 则由 27→28/29、中位 10→8。所以代码把它门控在 `retrieval == "hybrid"`。

## 多级表头：MinerU 丢掉分组名（已修）

OC-SORT Table 4 的表头在 PDF 里是两级：

```
        Car                        Pedestrian
    Tracker HOTA MOTA AssA IDs Frag | HOTA MOTA AssA IDs Frag
```

MinerU 输出的第一级是 `<td colspan="4"></td><td colspan="5"></td>`——**文字全丢，跨度还错了**
（4+5=9，而表体 11 列）。渲染成单行表头后是两个同名的 `HOTA` 列，问「KITTI car 的 HOTA」
会稳定地答成行人列的 52.95。这不是模型看错，是证据包里根本没有「哪一列是 car」这个信息。

`tools/fix_group_headers.py` 按 PDF 几何还原：定位表头行 → 读它上方的文本带 → 按标签中心
把每个指标列归属到组 → 写成限定列名 `Car HOTA↑` / `Pedestrian HOTA↑`。选择改列名而不是补
`colspan`，是因为限定列名不依赖模型理解表格拓扑，也不会再把列数写错。

触发条件刻意收窄（首行有空跨度且跨度合计对不上列宽；或者空跨度旁边有真实组名），
并且会跳过「文本带其实是表注」「文本带是数据」「组名已在表头里」这三种情况——后两种
是 row-label 列被误判的典型。写回 `blocks.jsonl` 与 FTS 外部内容索引（UPDATE 不会自动同步
FTS，必须显式重建那一行）。本次修了 3 张表，`test_group_headers.py` 7 个用例锁住触发与跳过。

## 索引缓存的两个坑（都已修）

- **指纹而不是块数**：`dense.npz` 原来只比较「块数」。给已存在的图块追加视觉描述不改块数，
  旧向量被静默复用，图注永远检索不到。现在缓存里存 `(id, text)` 的 SHA-1 指纹，
  文本一变就重建。
- **缓存是全库的，不是单篇的**：`build_pack --docs` 曾把过滤后的块传给建库函数，
  一次单篇提问就把 496 条索引覆盖成 101 条，之后全库问题都对着残缺索引打分。
  现在始终用全语料建库，只把**命中**限制在 `--docs` 范围；回归测试锁死了这条。

## 跨文档打包：预算要按文档分，不能全局排

跨文档题暴露了两个只有在多篇论文下才会出现的失真：

1. **同名表号抢名额**：问「OC-SORT 论文和 Survey 论文里 Table 5 分别是什么」，
   fused 排序把 OC-SORT 的表一路排到前面，Survey 的 Table 5 根本没进包，
   模型于是自信地回答了一半。修法：题目点到表号时，把所有在范围内、表号相同的表
   **直接锚定**（`table-name-anchor` 档）。
2. **最佳文档吃满预算**：单篇措辞匹配度最高的论文会把预算占满。修法：题目跨文档时，
   排序改成**按文档轮转**（每篇轮流取一个），篇内仍按分数排。单篇提问不动，仍用纯分数序。

两个门控都很窄，否则会污染单篇题：
- 只有题目出现「三篇/两篇/各篇/每篇」或**同时点名了两篇以上**才算跨文档。
  「HOTA、MOTA 分别是多少」里的「分别」是数值并列，不是跨文档。
- 论文名按标题里的**区分性词**匹配（去掉 multi/object/tracking/bench 这类每篇都有的词），
  取最高分那篇；「三篇论文」等于全选。

两个门控修好之后，跨文档 8K 只剩 1 题不一致，而那一题**不是检索或预算问题**：
包里 Table 16 和 `69.62` 都在，是模型没有遍历全部候选就收尾（详见下一节）。
所以在 8K 下跨文档仍然会漏 1 题，16K 才追平全文——预算不够时**明确少答**，比编一个数好。

> 上述是 `paperweave-trial`（3 篇）上的测量。换到 `corpus-wide`（6 篇）后，这条已经被
> `aggregate.py` 从根上解决：极值不再由模型遍历，而由索引扫表算出（MOT20 → 63.3），
> 赢家表以 `aggregate-anchor` 钉进包。8 题的三通道对比现在是 **8/8（全文）、8/8（8K 包）、
> 8/8（路由+分片）**，见 `out/ab_wide_full12.json`。

## 提示词与 `max_tokens`：一个实测的坑

同一份证据包、同一个问题，只把「以下是证据片段。」改成「以下是证据片段，请回答问题。」，
在「三篇论文里 MOT20 最高 HOTA」这题上从 **0/4 变成 6/6**。差别不在检索，在模型被要求
「说结论」还是「随便说说」。所以：

- 评测脚本统一用「……请回答问题」的措辞；
- `max_tokens` 必须给够。320 会把两篇论文的对比答案截断在第二篇开头，看起来像模型漏读；
  跨文档题给 1200 才稳。
- **读回答时要看 `finish_reason` 和 `completion_tokens`**，别只看前 200 字。
  `ab_crossdoc.py` 现在就记录这两个字段。

## 部署到 A800（与开发机的差异）

| 项 | 本机 RTX 6000D (SM120) | A800 (SM80) |
|---|---|---|
| INT8 W8A8 内核 | cutlass 不支持，必须 `--linear-backend triton` | 默认 cutlass 原生支持，**不要**加 triton |
| FP8 权重 | 可用 | **不可用**（Ampere 无 FP8），必须 INT8 |
| KV cache | `--kv-cache-dtype fp8` 可用 | 同左，需要 SM89+；A800 上改用 `auto`（bf16 KV） |
| MTP | `num_speculative_tokens: 1`（模型只有 1 层 MTP） | 同 |

权重：`/home/sxz/models/qwen3.5-35b-a3b-int8-w8a8`（38.4 GB，GPTQ W8A8，MTP 层保留 BF16）。

## 与子代理的衔接（已用同构装置实测）

多文档多到一次 `pack` 装不下时，按篇各起一个子代理，各自返回
**结论 + `doc_id:block_id:page` + 已读范围 + 待查项**；主会话只收结构化证据。

`tools/subagent_probe.py` 用同构装置实测（独立 pack → 独立调用 → 汇总）：

| 装置 | 本片答对 | 串到邻篇 | 合并 prompt 答对 | 合并串值 |
|---|---|---|---|---|
| 整篇全文 31–33K/篇 | 4/4 | 0 | **0/4** | 3 |
| 6K 证据包 | 4/4 | 0 | 2/4 | 0（2 次答了选项外数值） |

结论：买到的是**隔离**，不是"更聪明"。收益随"每篇要读多少"上升；
单篇问答不要开子代理（打包已足够小，委派只是多一次搬运）。
注意这是同构实现，**DSH 进程内 `spawn`/`fork` 链路仍未验证**。

## 超长文档分批（`plan` / `batch_check`）

`plan` 只做切批和记账：按块顺序装批，每块必须恰好落进一批，并报告
`blocks_expected / blocks_planned / blocks_unique / missing_blocks`。它证明的是**结构上没漏**，
不证明模型真的读了。Survey（212 块、40,441 tokens）按 8000 切出 6 批：
212 块全部覆盖，重复 0，遗漏 0。

`batch_check` 才是读没读全的验收：它知道每批里哪几张表有 `HOTA` 列，逐批提问后再比对
模型报出的表号。第一次跑时第 3 批漏了 Table 7，查下来是回答撞上 `max_tokens` 被截断，
不是模型判断错。现在遇到 `finish_reason=length` 直接报错重跑，并把“整批回 NONE 但预期有表”
判为漏读。最终结果：

| 批 | 页 | 预期待查表 | 模型报出 | 漏读 |
|---|---|---|---|---|
| 1 | 1–9 | — | — | 0 |
| 2 | 9–16 | — | — | 0 |
| 3 | 16–19 | 3,4,5,6,7 | 3,4,5,6,7 | 0 |
| 4 | 20–22 | 8,9,10,11 | 8,9,10,11 | 0 |
| 5 | 22–25 | 12,13,14,15 | 12,13,14,15 | 0 |
| 6 | 26–32 | 16 | 16 | 0 |

另有一个值得记下的现象：第 4 批最初问“MOT20 上各 **tracker** 的数值”，模型答“本批无”。
那几张表的行名是距离度量（IoU / Mahalanobis…）而不是 tracker 名，措辞把它的判断带偏了。
换成“不管行名是 tracker、距离度量还是策略名，只要有 HOTA 列就报”，同一批全部报对。
**分批汇总的提问不能依赖模型自己判断相关性**，模板里要把“有该指标列就必须报”写死。

## 求极值：由索引算，而不是交给模型（`aggregate.py`）

「六篇里最高/最低」是**确定性的扫描**，不是语言任务。可证据是：同一份 8K 包，
曾经把 BoT-SORT 自己的 Table 3（MOT17）选进包、Table 4（MOT20，63.3）没进，
模型于是稳定地回答 **65.0**——那是同一篇论文 MOT17 的值，答得又快又自信。
问题不在预算：两张表同文档、同措辞、同列名，检索**没有任何信号**能区分它们。

现在 `aggregate.evaluate()` 直接扫表：
- 题目必须有极值词（最高/最低/max/min/best），否则**拒绝**（返回 `answer=None` + 原因），
  普通问题照常走检索；
- 数据集按「表头出现几个数据集」判歧义，不轻信表注散文（曾经因此把 KITTI 列当成 MOT17）；
- 数值必须落在该指标的物理范围内（0–100），越界视为列漂移丢弃并计数；
- 返回**带坐标**的赢家：`(表号, 行, 列, 文档, 页)`，再把它作为 `aggregate-anchor`（tier −3）
  钉进包，并写一条 `Pack.notes["aggregate"]`。

`tools/aggregate_bench.py`：5/5 正确、跑两遍完全一致、**0 次模型调用**
（`out/aggregate_bench.json`）。fan-out 场景下 `--docs` 会把扫描限制在该文档内，
所以每个分片报的是**它自己那篇**的极值，比较仍由汇总方做
（`test_aggregate.py::SuperlativePackAnchor` 4 条锁住这一点）。

| 题 | 答案 |
|---|---|
| MOT20 最高 HOTA | 63.3（BoT-SORT-ReID） |
| MOT17 测试集最高 HOTA | 65.0（BoT-SORT-ReID） |
| MOT17 最高 MOTA | 80.6 |
| DanceTrack 最高 HOTA | 55.6（StrongSORT++） |
| KITTI 最高 HOTA | 77.75（Car 列） |

## 压缩后回查（`fetch` / `compact_recall`）

`fetch` 接受 `doc:block:pN` 或裸 `block_id`，取回原文（表格走同一套渲染），未知引用返回值并以
退出码 2 失败——静默返回空会让“查不到”看起来像“没有”。

`compact_recall` 模拟最坏情况：上下文里只剩引用列表，文档正文已丢。它取出包内每条表格事实，
沿引用回到源块，确认那个数值在源块里仍然存在：

| 文档 | 包内表格事实 | 回查命中 | 结论 |
|---|---|---|---|
| OC-SORT @ 8K | 407 | 407 | 完整 |
| Survey @ 16K | 1008 | 1008 | 完整 |

数值比对要先做同样规范化：事实存 `5243`，原文渲染是 `5,243`，直接比字符串会假报丢失。

## PPTX / DOC 端到端（不只是"能入库"）

格式支持以前只验证到"块数对"，没有验证"能不能回答"。本轮补了端到端，两步都没跳：

| 格式 | 解析 | 全文 tokens | 4K 包 | 全文答对 | 包答对 | 压缩比 |
|---|---|---|---|---|---|---|
| PPTX（81 页汇报） | MinerU office → 826 块（12 表 / 246 图） | 34,581 | 3,972 | ✓ 0.355 | ✓ 0.355 | 11.5% |
| DOC（申请书，antiword→docx） | MinerU office → 138 块（14 表） | 19,396 | 3,975 | ✓ 6.04 | ✓ 6.04 | 20.5% |

（`out/format_smoke.json`。复现：把语料目录指向 `/tmp/pptx-smoke/corpus` 或
`/tmp/doc-smoke/corpus`，这两个目录由 `paperweave index` + `docindex.py` 生成。）

注意：`.doc` 的 `page_index` 全部是 0（antiword 不保留分页），引用只能靠 `block_id`；
PPTX 的 `page_index` 是幻灯片序号。两者都不影响检索与打包，影响的是"页码"这个引用字段。

## 扫描件 OCR（已验证，含复现脚本）

「扫描件没处理过」此前是真实短板。现在有了可复现的证据，而不是口头结论。

**造样本**：把 OC-SORT 第 7 页（MOT20 Table 2 所在页）渲染成 200 dpi 图片，再塞回空白 PDF，
得到一个**文字层 0 字符**的 PDF——这正是 OCR 必须面对的输入。

```bash
PV=/tmp/paperweave-trial.9XnSqbKm/venv/bin/python
$PV tools/make_scan_probe.py \
  --pdf ../paperweave-trial/pdfs/Observation-Centric_SORT_Rethinking_SORT_for_Robust_Multi-Object_Tracking.pdf \
  --page 6 --out /tmp/scan_probe/scan.pdf     # text_layer_chars: 0
```

**解析**：PaperWeave 默认传 `-m auto`，MinerU 对无文字层 PDF 自动切到 OCR（日志里出现
`Table-ocr det/rec`），不需要额外参数。

```bash
PATH=/home/sxz/miniconda3/envs/sxz_C/bin:$PATH CUDA_VISIBLE_DEVICES=2 \
  /tmp/paperweave-trial.9XnSqbKm/venv/bin/paperweave run /tmp/scan_probe \
  --corpus /tmp/pw_scan_corpus --device gpu --backend pipeline --method auto \
  --semantic-provider deterministic \
  --mineru-path /tmp/paperweave-trial.9XnSqbKm/venv/bin/mineru
```

**结果**：

| 检查 | 结果 |
|---|---|
| 块 | 8 块（text 4 / **table 3** / page_number 1） |
| 表结构 | Table 1: 10×14；Table 2: 10×9；Table 3: 6×13 |
| 关键数值 | `62.1 / 75.5 / 61.3 / 77.8` **全部正确** |
| 端到端打包 | 4000 预算下 3197 tokens，8 块全进包，4 个数值都在包内 |

数值校验脚本（同时覆盖 parser → corpus → pack 三段，任何一段坏了都会失败）：

```bash
python tools/check_scan_probe.py --corpus /tmp/pw_scan_corpus
# {'blocks': 8, 'tables': 3, 'pack_tokens': 3197, ... 'all_present': True}
```

**边界**：这验证的是「文本型 PDF 被栅格化后的扫描件」。真实手机拍摄/歪斜/低对比度扫描
还需要透视校正与增强，本机没有这类素材，**未验证**。
