# 取数标准流程（数据源 → 语料 xlsx/CSV）

语料必需列：**买家留言原文**（或 customerComments）；可选列：订单号、售后时间/日期、
售后类型（退货/换货）、售后原因/退货原因、ASIN、手机型号、颜色。
**开始标注前必须先核对列清单**——脚本会打印"表头列识别"与"语料概况"，两者都要看。

## 1. 钉钉群文件（在线表格 .axls）

钉钉群文件的在线表格走 `dws sheet` 通道，不在本机磁盘，需分块拉取：

```bash
# 1) 定位群（群名搜群 → 取 extension.newCSpaceIdIM 作为群文件空间 space-id）
dws chat +chat-search --query "<群名>" --format json
# 2) 列群文件空间根目录 → 找目标文件夹 nodeId
dws drive +list --space-id <space-id> --page-all --format json
# 3) 列文件夹内容 → 找表格 nodeId；列出工作表
dws sheet +list-sheets --node <nodeId> --format json
# 4) 分块读取（单次全表读取可能超 2MB 限制，务必分块；列范围要读全——
#    买家留言列常排在最后如 K 列，只用 A1:J 会漏！先读第 1 行确认表头列数）
dws sheet +read --node <nodeId> --sheet-id s3 --range "A1:K300" --format json
# 5) 本地合并为 CSV（utf-8-sig），直接作为 --corpus 输入（v4.3 起支持 CSV）
```

自检要点：读表头行确认**实际列数与列名**；行数应与语料概况打印一致。

## 2. 领星ERP（售后订单/买家留言）

`amazon_after_sales_order_list` 含 `itemList[].buyersNote`（买家留言）：
- 按 ASIN 批量：`searchField=asin, multiple=true, searchValue=逗号拼接`
- 按 `searchFieldTime=1`（售后时间）+ `startDate/endDate` 对齐监控区间
- `pageSize=200` 逐页翻（data.isLast 判断末页），单次返回超大会落盘为文件，
  用 Python 解析落盘文件而不是让模型读全文
- 关键字段：`itemList[].buyersNote`（留言）、`afterReason`（平台原因码）、
  `afterType`（退款/退货/换货）、`asin`、`afterTime`
- 注意：领星的商品标题/MSKU 命名可能与监控表不一致，**型号/颜色以用户指定的源表为准**

## 3. 用户导出的买家之声 / 品牌健康表格

直接转 CSV 或 xlsx 后按 `--note-col` 等参数适配列名即可。

## 通用自检（生成报告前）

1. 表头列识别打印：每列实际匹配到的表头名，逐一核对
2. 语料概况：行数 / 日期范围 / 有留言行占比 / 唯一留言数
3. meta 趋势校验：daily 必须为与 dates 对齐的数组；总量须与语料行数对得上
4. 标注覆盖必须 100%，脚本会拒绝生成
