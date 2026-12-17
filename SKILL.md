---
name: amz-review-insight
description: 分析亚马逊买家退货留言和商品评论的差评点：自动提炼品类部件维度，按独立观点拆分并统计负面观点（部件→失效模式→具体差评点），逐条配对买家原文与中文译文，生成分部件证据卡的离线可视化网页、Excel 明细和 Markdown 报告，内置配置自检与严格质量门禁。
metadata:
  version: "2.0"
---

# 亚马逊买家差评点分析

默认只交付差评点分析。网页、表格和报告均省略优先改进、行动清单与正向卖点。合并退货留言和评论，自由描述是归因依据，平台选项单列留存。配置使用默认观点模式，移除旧配置的 report_mode: by_source 后运行。

每条留言按独立含义拆分。同一条中同一问题的重复表述计一次，不同问题分别计数。记录总负面观点数、含负面观点的留言数及每条留言的观点数。每个差评点的百分比分母为全部负面观点。

每个差评点名称下列出全部对应证据，逐条配对展示买家原文片段、忠实中文译文、来源位置及本条观点数；需要上下文时展开完整原文和完整译文。例如“支架松动、偏弱、撑不住”下，“Loose kickstand”对应“支架松动”。不同买家的话逐条翻译，保留否定、时间和使用条件。报告发布前复核所有证据翻译，补齐待译项。

## 工作流

### 第 1 步 · 探查输入文件

```bash
python scripts/run.py --probe <文件路径...>
```

输出每个文件的工作表、表头、行数、**文本列候选**。这决定 `text_columns` 怎么填。

### 第 2 步 · 自动提炼部件维度（关键步骤）

```bash
python scripts/discover.py --config taxonomy.json --out candidates.json
```

从语料里挖掘**这个品类的部件/对象**（折叠屏壳是「铰链/支架/磁吸环」，
耳机是「耳塞/电池/充电仓」，保温杯是「杯盖/密封圈/内胆」……）。
输出候选词 + 与各失效现象的共现次数 + 原始证据句。

> **脚本负责统计，语义判断交给 Agent。**
> 必须阅读候选与证据样本，把**真部件**写进 taxonomy 配置。跳过这步 = 后面全是错的。

### 第 3 步 · 写 taxonomy 配置

复制 `examples/taxonomy.example.json` 改写。详见 `references/taxonomy-guide.md`。

三块必填：
- `parts`：本品类的部件（中文名 + 英文别名 + 归属一级大类 + 该部件**专属**的失效模式）
- `failure_modes`：失效现象库（断裂/松动/撑不住/过薄/不贴合/充不进电…跨品类复用）
- `inputs`：文件路径

**通用失效模式**（断裂脱落、贴合不好、做工粗糙…）放进 `failure_modes`，
再用 `global_modes: ["断裂脱落", "不贴合", ...]` 声明它们对所有部件生效；
`parts[].modes` 只写**该部件特有**的模式。这样配置量能减少一半以上。

### 第 3.5 步 · 配置自检（必做，30 秒）

```bash
python scripts/validate_taxonomy.py --config taxonomy.json
```

检查结构完整性、**模式引用是否存在**（静默失效的高发点）、正则能否编译、
一级大类是否合法、命中率预检、词典规模。有 ERROR 必须先修再往下跑。

## 生成与核对

先用 `python scripts/run.py --config taxonomy.json --out-dir output --export-zh-todo zh_todo.jsonl` 导出待译文本，按原文键 en 填写中文 zh。核对短句规则译文，必要时也通过映射覆盖。以 `python scripts/run.py --config taxonomy.json --out-dir output --zh zh_map.jsonl --strict` 生成报告。检查网页中没有“待翻译”，逐项展开核对原文与译文，核对每条留言观点数的合计等于总数。

HTML 统一使用 templates/web/points.html 和 scripts/lib/point_html.py。每次只填入本次数据，沿用固定版式、差评点证据区及原文检索区。差评点证据区按部件/属性维度分卡（取 cat2 的部件段作为卡片名）：同一部件（如支架、屏幕保护膜、摄像头/镜头区、无线充电）的不同失效大类合并在一张卡内，但不同部件之间不合并、不共用一张卡；卡内再按差评点（cat3）展开对应证据。

首屏固定为「退货留言分析」和「问题总览」。配置 html_report 的 product、period、scope 填入商品、来源与日期；row_label 标注记录口径，featured 指定突出主题，overview_groups 映射大类。analyzed_count 填实际纳入分析的记录总数；未提供时使用含负面观点的留言数并注明口径。总览按主题内来源行去重，下方细分按观点统计。

页头单独列出去重记录、有留言和空留言，并说明有留言中含差评点及未提取到差评点的条数，以及提取观点总数。主题占比注明实际分母。
