---
name: amz-review-insight
description: 分析亚马逊买家退货留言/售后明细的客诉分类（v3.0）：逐条通读全部买家留言，人工提取细粒度观点并给出流畅中文翻译，产出客诉大类、主要客诉点（点击展开原文+译文证据）、平台退货理由三模块的可视化 HTML 报告和行级明细 Excel。适用于任何品类的售后语料。
metadata:
  version: "3.0"
---

# 亚马逊买家客诉分类分析（v3.0）

核心逻辑：**逐条通读全部买家留言，人工提取观点 + 流畅翻译**——禁止关键词正则自动分类，
禁止机械拼接式直译。观点编号体系、大类归属规则、标注文件格式见
`references/v3-annotation-guide.md`（必读）。

HTML 报告内置模板 `assets/complaint_template.html`，由生成脚本渲染，不要手写模板。

## 工作流

### 第 1 步 · 取数

语料为售后/退货明细 xlsx，必需列：买家留言原文（或 customerComments）；
可选列：订单号、售后时间/日期、售后类型（退货/换货）、售后原因/退货原因。
数据可来自领星 MCP（如 `amazon_after_sales_order_list`、`asin360_fba_return_orders`，
二者均含买家留言字段）、用户导出的买家之声表格等。

### 第 2 步 · 导出标注骨架

```bash
python scripts/build_complaint_report.py --corpus <语料.xlsx> \
    --export-annotations annotations.json
```

生成按出现频次排序的唯一留言骨架（含 `_catalog` 扩展位）。

### 第 3 步 · 人工通读标注（关键步骤，不可跳过、不可交给脚本）

逐条阅读 `annotations.json` 中的每一条留言，填写：

```json
"留言原文": ["流畅中文翻译", ["S2", "L1"]]
```

- 编号用内置观点目录（见 guide）；本品类没有对应观点时在 `_catalog` 自定义
- 翻译整条读通后译成通顺中文，保留否定、时间、使用条件；非英语留言注明语种
- **标注覆盖必须 100%**，脚本发现未标注留言会报错退出

### 第 4 步 · 生成报告

```bash
python scripts/build_complaint_report.py --corpus <语料.xlsx> \
    --annotations annotations.json \
    --title "B0XXXXXXXX_客诉分类分析" \
    --product "商品名" --period "2026-09-24 ~ 2026-12-17" \
    --source "领星售后订单明细" --out-dir output/B0XXXXXXXX
```

产出：`<title>.html`（客诉大类 + 主要客诉点 + 平台退货理由三模块，
客诉点行可点击展开原文/译文证据卡）+ `<title>_明细.xlsx`
（客诉大类 / 主要客诉点 / 行级明细含"留言翻译"列三个 sheet）。

常用参数：`--type-filter`（默认"退货,换货"，留空=不过滤）、
`--min-point-rows`（客诉点进表最小行数，默认 2）、
`--note-col/--reason-col/--type-col/--order-col/--date-col`（列名适配）。

### 第 5 步 · 质量门禁（生成后核对）

1. 脚本输出"标注覆盖 100/100"无缺标注报错
2. 打开 HTML 展开 3-5 个客诉点，抽查译文通顺、无拼接腔、无"待翻译"
3. 客诉大类合计 = 纳入行数；主要客诉点行数 ≤ 大类行数（一条留言可含多个观点）
4. 行级明细抽查 10 行：大类与观点归属一致
5. 用 `present_files` 交付 HTML + 明细 xlsx

## 大类归属规则（速查）

- 留言有观点 → 观点所属大类，跨大类按优先级：
  铰链/结构 > 屏幕保护膜 > 尺寸/厚重/贴合 > 品质/到货 > 外观/预期 > 订单/主观
- 无留言/无具体观点 → 平台退货原因代码兜底
- 客诉大类表按占比降序；分母 = 全部纳入分析行数
