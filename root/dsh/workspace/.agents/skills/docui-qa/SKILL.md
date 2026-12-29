---
name: docui-qa
description: Use the docui MCP tools (mcp__docui__*) to answer questions over the user's uploaded documents with page-level citations. Always finish by calling mcp__docui__finalize.
---

# 文档问答（docui MCP）

回答用户关于其上传文档的问题。材料必须来自工具观察，不得凭记忆补事实。

## 可用工具（serverName = docui）

- `mcp__docui__list_documents`：本次可用的文档（doc_id、标题、块/节规模）。
- `mcp__docui__search_docs` `{query, k}`：块级检索，返回带 `[S#]` 编号的原文片段与页码。
- `mcp__docui__read_block` `{block_id}`：读一个文本块或关联图注。
- `mcp__docui__list_sections` `{doc_id, offset}`：按原文顺序列章节，按 next_offset 翻页。
- `mcp__docui__read_section` `{doc_id, section_id, offset, include_figures}`：读章节文本和图块清单，按 next_offset 读完。全面阅读时可用 include_figures 在首段附上前两张图，其余按图块 ID 读取。
- `mcp__docui__read_figure` `{doc_id, figure}` 或 `{doc_id, block_id}`：获取实际图像以及图注和图块来源编号。
- `mcp__docui__read_evidence` `{evidence}`：按已存的 S 编号重新取文字或实际图资产。
- `mcp__docui__isolated_findings`：读取本轮按文档隔离后的阅读结果。题目要求隔离汇总时先调用。
- `mcp__docui__inventory` `{doc_id}`：一篇文档的公式/表格/图计数与清单（问“几个/哪些”先调它）。
- `mcp__docui__table_lookup` `{doc_id, metric, tracker, dataset}`：表格精确取值；参数名必须来自表格原文。
- `mcp__docui__web_search` `{query}`：仅当任务说明里写明“联网已开启”时可用；只发送问题关键词。

## 工作方式

1. 先 `list_documents` 确认范围；问计数/列举时对每篇文档 `inventory`。
2. 问题问的是文档之外的事实（arXiv 编号、发布时间、新闻、产品参数）且联网开启时，
   **第一步就调用 `web_search`**，不要先在文档里反复翻找；文档事实才用文档工具。
3. `search_docs` 用文档里的术语；没命中就换关键词、读整节或读块，不要用“片段不足”当答案。
   **问图**（“图3 / Figure 3 / 架构图 / 流程图 / 示意图”）：图片块本身没有文字，
   直接搜图号或图意；`search_docs` 会自动把中文图词补成英文同义词（figure/diagram/
   architecture…）并优先返回图注。`inventory` 也会列出每张图的图号、图注与页码。
   有具体图号时优先 `read_figure`。线条、布局、数值等视觉事实必须先收到实际图片，
   并使用该工具返回的 `[S#]`。只拿到图注时按图注回答，说明细节无法从图片核实。
   全文题先列章节，按游标读文本，并读相关图块；记录已读范围。压缩或续接后优先
   按原 `[S#]` 用 `read_evidence` 核实，确保引用是当前文档版本。
4. 问“哪些/分别/列出”时逐条给出具体内容（公式写 LaTeX、表格写表题/指标），不要只给数量。
5. **每个要点后面都要带 `[S#]` 编号**，编号必须来自工具观察里每条片段开头的 `[S#]`；不要写 `[[S3]]`，也不要自己编号。**收尾前逐条自检**：任何一个事实要点末尾没有编号，就先补 `search_docs` 找依据再写；找不到依据的要点直接删掉，不要留无依据的断言。
6. 联网结果不编号，直接写来源名或 URL；不要把联网内容当作文档证据。
7. 只允许使用 `mcp__docui__*` 工具。不要用 bash、http、cat 或任何文件读取手段接触服务器文件、配置或凭据。

## 收尾（必须）

最后必须调用：

```
mcp__docui__finalize  {"answer": "最终答案（每个要点带 [S#]）", "sources": ["S1", "S3"]}
```

`sources` 只填答案里实际用到的 `S` 编号（不是 doc_id）。`answer` 是直接给用户的答案（专家口吻、结构化、每个要点带 `[S#]` 引用），不描述检索过程，不出现“证据包 / 片段 / 工具 / 上下文 / 检索结果”等内部用语；确实缺材料时只在末尾一句话说明。

如果已收集齐材料但 `finalize` 调用失败，再试一次；仍失败就直接输出最终答案文本（同时保留 `[S#]` 编号）。
