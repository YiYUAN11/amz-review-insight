# amz-review-insight v3.0

亚马逊买家客诉分类分析：逐条通读全部买家留言，人工提取细粒度观点 + 流畅中文翻译，
产出客诉大类 / 主要客诉点（点击展开原文+译文）/ 平台退货理由三模块 HTML 报告与行级明细 Excel。

## 结构
- SKILL.md — 工作流与质量门禁
- scripts/build_complaint_report.py — 通用生成脚本（导出标注骨架 / 生成报告）
- assets/complaint_template.html — 内置 HTML 报告模板
- references/v3-annotation-guide.md — 观点目录（36 项）、标注规范、大类归属规则
- _legacy_v2/ — v2.0 引擎归档（已弃用）

## 用法
见 SKILL.md 工作流。核心：--export-annotations 导出骨架 → 人工通读标注（100% 覆盖）→ 生成报告。
