# amz-review-insight · 亚马逊买家差评点分析

**当前版本：v2.0**（2026-12）

把亚马逊「买家之声退货导出」和「商品评论」两类 Excel，转成一份可核对原文的差评点分析：自动提炼品类的部件维度，把每条留言拆成独立观点，按 **部件 → 失效模式 → 具体差评点** 统计负面观点，并逐条配好买家原文与中文译文，最终输出离线可视化网页、Excel 明细和 Markdown 报告。

---

## 一、版本信息

| 项目 | 内容 |
|---|---|
| 版本 | **v2.0**（`SKILL.md` → `metadata.version: "2.0"`） |
| 更新日期 | 2026-12-17 |
| 适用环境 | WorkBuddy（Agent Skill 格式，含 `SKILL.md`） |
| 运行依赖 | Python 3.10+，`openpyxl` |
| 仓库地址 | https://github.com/YiYUAN11/amz-review-insight |

**v2.0 更新内容**
- 升级为「差评点分析」：默认只交付差评点结果，不再输出优先改进、行动清单和正向卖点。
- 每条留言按独立含义拆分观点，同一问题的重复表述只计一次；差评点占比统一以全部负面观点为分母。
- 网页改为固定模板 `templates/web/points.html`：首屏为「退货留言分析 / 问题总览」，下钻到差评点证据与原文检索。
- 差评点证据区按**部件**独立成卡（支架、屏幕保护膜、摄像头/镜头区、无线充电等互不合并），卡内按差评点展开证据。
- 新增 `--strict` 严格质量门禁与待译清单导出（`--export-zh-todo` / `--zh`），要求译文全覆盖、无中英混排才允许交付。
- 配置不再使用 `report_mode: by_source`，旧配置需移除该字段。

**旧版**：v1.x（2026-11），按来源（退货 / 评论）双视图 + 7 个工作表的洞察报告模式，已由 v2.0 取代。

---

## 二、技能简介

**输入**
- 买家之声退货导出表、商品评论导出表（`.xlsx`），可多文件合并。

**核心能力**
1. **自动提炼部件维度**：从语料中挖掘本品类真实被吐槽的部件（如手机壳的支架、磁吸环、屏幕保护膜、摄像头/镜头区），脚本统计、Agent 判定后写入配置。
2. **观点拆分与归因**：一条留言里的多个独立问题分别拆分计数；平台固定退货选项（Not as Expected / Defective / Changed Mind 等）单列留存，不参与归因。
3. **逐条证据配对**：每个差评点下展示买家原文片段、中文译文、来源位置及本条观点数，可展开完整原文与译文。
4. **配置自检**：`validate_taxonomy.py` 检查部件、失效模式引用、正则编译、命中率预检，避免规则静默失效。
5. **质量门禁**：`--strict` 校验未归类占比、部件/模式命中率、译文覆盖率与中英混排占比，不达标返回非 0。
6. **三类交付物**：
   - `*_可视化.html`：单文件离线网页，分部件证据卡 + 原文检索，零外部依赖；
   - `*_洞察分析.xlsx`：「观点汇总」+「逐点核对」两个工作表；
   - `*_分析报告.md`：差评点排行与占比汇总。

**配置结构（taxonomy.json）**
- `parts`：本品类部件（中文名 + 英文别名 + 一级大类 + 该部件特有失效模式）
- `failure_modes`：跨品类复用的失效现象与识别正则
- `global_modes`：对所有部件生效的通用失效模式
- `inputs` / `text_columns`：输入文件与文本列指定
- `extra_translations`：品类专属词的中文译法
- `html_report`：网页标题、商品、周期、口径说明

---

## 三、安装教程

### 1. 环境准备

- Python 3.10 及以上
- 安装依赖（仅需 openpyxl）：

```bash
pip install openpyxl
```

### 2. 安装技能

**方式 A：git clone（推荐）**

macOS / Linux：

```bash
mkdir -p ~/.workbuddy/skills
cd ~/.workbuddy/skills
git clone https://github.com/YiYUAN11/amz-review-insight.git amz-review-insight
```

Windows PowerShell：

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.workbuddy\skills" | Out-Null
cd "$env:USERPROFILE\.workbuddy\skills"
git clone https://github.com/YiYUAN11/amz-review-insight.git amz-review-insight
```

**方式 B：手动安装**

下载仓库 ZIP 并解压，把文件夹放到 `~/.workbuddy/skills/amz-review-insight/`，确保该目录下直接能看到 `SKILL.md`（不要多套一层目录）。

> 如果已有旧版目录，请先备份并移除旧目录（或把旧目录的联接改指向新版目录）后再安装，保持 `~/.workbuddy/skills/amz-review-insight` 这个路径不变。

### 3. 验证安装

```bash
cd ~/.workbuddy/skills/amz-review-insight
python scripts/run.py --help
python scripts/validate_taxonomy.py --help
```

能正常打印参数说明即安装成功。之后在 WorkBuddy 新建对话，直接描述需求（如「用 amz-review-insight 分析这份退货留言」）或提及技能名即可触发。

### 4. 升级 / 卸载

```bash
# 升级
cd ~/.workbuddy/skills/amz-review-insight
git pull

# 卸载（确认不再需要后）
rm -rf ~/.workbuddy/skills/amz-review-insight
```

---

## 四、快速开始

```bash
# 1. 探查输入表，确认文本列
python scripts/run.py --probe "退货导出.xlsx" "评论导出.xlsx"

# 2. 复制示例配置并改写 inputs / text_columns / parts / failure_modes
cp examples/taxonomy.iphone-duo-case.json taxonomy.json

# 3. 配置自检（必做）
python scripts/validate_taxonomy.py --config taxonomy.json

# 4. 导出待译文本
python scripts/run.py --config taxonomy.json --out-dir ./output --export-zh-todo zh_todo.jsonl
# 按 en 字段填写 zh 译文，保存为 zh_map.jsonl

# 5. 带译文与严格门禁生成报告
python scripts/run.py --config taxonomy.json --out-dir ./output --zh zh_map.jsonl --strict

# 6. 抽样复核
python scripts/run.py --config taxonomy.json --out-dir ./output --audit
```

产出位于 `./output/`：`*_可视化.html`、`*_洞察分析.xlsx`、`*_分析报告.md`。

更详细的配置说明见 `references/taxonomy-guide.md`，交付物与口径规范见 `references/output-spec.md`。

---

## 许可证

MIT
