# -*- coding: utf-8 -*-
"""客诉分类报告生成器 v3（通读标注驱动）

核心逻辑：逐条通读买家留言 → 人工标注（流畅翻译 + 细粒度观点编号）→
客诉大类 / 主要客诉点 / 平台退货理由 三模块 HTML 报告 + 行级明细 Excel。

用法：
  1) 导出标注骨架（唯一留言清单，人工填写 zh 翻译与 pts 观点编号）：
     python build_complaint_report.py --corpus 语料.xlsx --export-annotations annotations.json
  2) 生成报告（标注完成后）：
     python build_complaint_report.py --corpus 语料.xlsx --annotations annotations.json \
         --product "商品名" --period "2026-09-24 ~ 2026-12-17" --out-dir output/xxx

标注文件格式（JSON，键为留言原文）：
  {
    "_catalog": {"X1": ["自定义观点名", "所属大类"], ...},   # 可选，扩展/覆盖内置观点目录
    "留言原文A": ["流畅中文翻译", ["S1", "L1"]],
    "留言原文B": ["...", []]                                  # pts 为空 = 无具体观点
  }
"""
import argparse, json, os, sys
from collections import Counter, defaultdict
from openpyxl import Workbook, load_workbook

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(SKILL_DIR, 'assets', 'complaint_template.html')

# ---------- 内置观点目录：编号 → (客诉点名称, 所属大类) ----------
DEFAULT_POINTS = {
 'S1': ('支架/指环断裂', '铰链/结构'),
 'S2': ('支架松动/撑不住', '铰链/结构'),
 'S3': ('支架单薄/不耐用', '铰链/结构'),
 'S4': ('支架卡滞/无法旋转/自动合上', '铰链/结构'),
 'S5': ('支架凸出/背面不平整', '铰链/结构'),
 'S6': ('支架与钱包/配件冲突', '铰链/结构'),
 'S7': ('支架尺寸/位置设计不合理', '铰链/结构'),
 'S8': ('不喜欢支架/指环设计', '铰链/结构'),
 'C1': ('戴壳无线充电失效', '铰链/结构'),
 'C2': ('磁吸吸力弱', '铰链/结构'),
 'C3': ('车载/充电座充不了电', '铰链/结构'),
 'C4': ('充电发热', '铰链/结构'),
 'C5': ('MagSafe 兼容差', '铰链/结构'),
 'F1': ('尺寸不符/装不上', '尺寸/厚重/贴合'),
 'F2': ('机型版本错', '尺寸/厚重/贴合'),
 'F3': ('与镜头膜/屏幕膜冲突', '屏幕保护膜'),
 'F4': ('与手机功能不兼容', '尺寸/厚重/贴合'),
 'F5': ('不兼容（泛化）', '尺寸/厚重/贴合'),
 'L1': ('与图文描述不符', '外观/预期'),
 'L2': ('颜色不符/不喜欢颜色', '外观/预期'),
 'L3': ('与预期不符（泛化）', '外观/预期'),
 'M1': ('偏软/塑料感/廉价材质', '品质/到货'),
 'M2': ('厚重/笨重', '尺寸/厚重/贴合'),
 'M3': ('太薄', '尺寸/厚重/贴合'),
 'M4': ('滑手/握持不稳', '尺寸/厚重/贴合'),
 'M5': ('材质/表面与预期不符', '外观/预期'),
 'Q1': ('做工质量差', '品质/到货'),
 'Q2': ('保护不足（摄像头/机身）', '品质/到货'),
 'Q3': ('到货破损/有缺陷', '品质/到货'),
 'Q4': ('屏幕膜缺失/破损/被揭起', '屏幕保护膜'),
 'O1': ('改主意/不再需要', '订单/主观'),
 'O2': ('订错商品/机型', '订单/主观'),
 'O3': ('找到更低价/替代品', '订单/主观'),
 'O4': ('配送延迟', '订单/主观'),
 'O5': ('主观不喜欢（无具体原因）', '订单/主观'),
 'O6': ('留言无效/未说明', '订单/主观'),
}
CAT_PRIORITY = ['铰链/结构', '屏幕保护膜', '尺寸/厚重/贴合', '品质/到货', '外观/预期', '订单/主观']
INVALID_PTS = {'O6'}   # 视为“无具体观点”的编号

# 平台退货原因代码 → 大类（留言无观点时的兜底归类）
REASON_MAP = {
    'NOT_AS_DESCRIBED': '外观/预期',
    'UNWANTED_ITEM': '订单/主观',
    'NOT_COMPATIBLE': '尺寸/厚重/贴合',
    'DEFECTIVE': '品质/到货',
    'ORDERED_WRONG_ITEM': '订单/主观',
    'FOUND_BETTER_PRICE': '订单/主观',
    'POOR_FIT': '尺寸/厚重/贴合',
    'UNDELIVERABLE_UNKNOWN': '订单/主观',
    'MISSED_ESTIMATED_DELIVERY': '订单/主观',
    'NO_REASON_GIVEN': '品质/到货',
    'QUALITY_UNACCEPTABLE': '品质/到货',
    'Other(其他)': '订单/主观',
    'Defective(存在缺陷)': '品质/到货',
}
PLAT_LABEL = {   # 平台退货理由归并显示
    'NOT_AS_DESCRIBED': '不符合说明',
    'UNWANTED_ITEM': '采买自有理由',
    'FOUND_BETTER_PRICE': '改变主意',
    'ORDERED_WRONG_ITEM': '错发商品',
    'DEFECTIVE': '商品有缺陷',
    'QUALITY_UNACCEPTABLE': '商品有缺陷',
    'Defective(存在缺陷)': '商品有缺陷',
    'NOT_COMPATIBLE': '尺寸/兼容问题',
    'POOR_FIT': '尺寸/兼容问题',
}


def read_corpus(path, note_col, reason_col, type_col, order_col, date_col, type_filter):
    wb = load_workbook(path, read_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    hdr = list(rows[0])
    low = {str(h).strip().lower(): h for h in hdr if h}
    def col(name, aliases):
        for a in [name] + aliases:
            if a.lower() in low:
                return low[a.lower()]
        return None
    h_note = col(note_col, ['买家留言原文', '买家留言', '留言', 'customercomments', 'note'])
    h_reason = col(reason_col, ['售后原因', '退货原因', 'reason'])
    h_type = col(type_col, ['售后类型', 'type'])
    h_order = col(order_col, ['订单号', 'amazonorderid', 'orderid'])
    h_date = col(date_col, ['售后时间', '退货日期', '售后日期', 'date'])
    missing = [n for n, h in [('留言', h_note)] if h is None]
    if missing:
        raise SystemExit(f'语料缺少必需列: {missing}；实际表头: {hdr}')
    data = []
    for r in rows[1:]:
        if h_type is not None and type_filter and str(r[hdr.index(h_type)] or '').strip() not in type_filter:
            continue
        data.append({
            'order': r[hdr.index(h_order)] if h_order else '',
            'date': str(r[hdr.index(h_date)] or '')[:10] if h_date else '',
            'type': str(r[hdr.index(h_type)] or '').strip() if h_type else '',
            'reason': str(r[hdr.index(h_reason)] or '').strip() if h_reason else '',
            'note': str(r[hdr.index(h_note)] or '').strip(),
        })
    return data


def export_annotations(data, out_path):
    counter = Counter(d['note'] for d in data if d['note'])
    skel = {'_catalog': {}, '_meta': {'说明': '每条留言填写 [流畅中文翻译, [观点编号...]]；观点编号见 references/v3-annotation-guide.md，可用 _catalog 扩展'}}
    for note, cnt in sorted(counter.items(), key=lambda x: -x[1]):
        skel[note] = ['', []]
    io = io_open(out_path, 'w', encoding='utf-8')
    json.dump(skel, io, ensure_ascii=False, indent=1)
    io.close()
    print(f'标注骨架已导出: {out_path}（{len(counter)} 条唯一留言）')


def io_open(path, mode, encoding):
    return open(path, mode, encoding=encoding)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--corpus', required=True, help='语料 xlsx（售后/退货明细）')
    ap.add_argument('--annotations', help='人工标注 json（通读留言后填写）')
    ap.add_argument('--export-annotations', help='导出标注骨架到指定路径（仅导出模式）')
    ap.add_argument('--out-dir', default='output', help='输出目录')
    ap.add_argument('--title', default='退货客诉分类分析')
    ap.add_argument('--product', default='', help='商品名（页头）')
    ap.add_argument('--period', default='', help='统计区间（页头）')
    ap.add_argument('--source', default='', help='数据来源说明（页头）')
    ap.add_argument('--note-col', default='买家留言原文')
    ap.add_argument('--reason-col', default='售后原因')
    ap.add_argument('--type-col', default='售后类型')
    ap.add_argument('--order-col', default='订单号')
    ap.add_argument('--date-col', default='售后时间')
    ap.add_argument('--type-filter', default='退货,换货', help='纳入分析的售后类型，逗号分隔；留空=不过滤')
    ap.add_argument('--min-point-rows', type=int, default=2, help='客诉点进 HTML 表格的最小行数')
    args = ap.parse_args()

    data = read_corpus(args.corpus, args.note_col, args.reason_col, args.type_col,
                       args.order_col, args.date_col,
                       [t.strip() for t in args.type_filter.split(',') if t.strip()] or None)
    N = len(data)
    print('纳入分析行数:', N)

    if args.export_annotations:
        export_annotations(data, args.export_annotations)
        return

    if not args.annotations:
        raise SystemExit('请先 --export-annotations 导出骨架，人工通读标注后再用 --annotations 生成报告')

    # ---------- 加载标注 ----------
    ann_raw = json.loads(io_open(args.annotations, 'r', encoding='utf-8').read())
    points = dict(DEFAULT_POINTS)
    extra = ann_raw.get('_catalog') or {}
    for k, v in extra.items():
        points[k] = (v[0], v[1])
    priority = CAT_PRIORITY + [c for c in dict.fromkeys(v[1] for v in points.values())
                               if c not in CAT_PRIORITY]
    note_ann = {k: {'zh': v[0], 'pts': v[1]} for k, v in ann_raw.items()
                if not k.startswith('_')}

    note_counter = Counter(d['note'] for d in data if d['note'])
    covered = sum(1 for n in note_counter if n in note_ann)
    print(f'标注覆盖: {covered}/{len(note_counter)} 条唯一留言')
    if covered < len(note_counter):
        unann = [n for n in note_counter if n not in note_ann][:10]
        print('!! 未标注留言示例:', [n[:60] for n in unann])
        raise SystemExit('存在未标注留言——必须通读全部留言后再生成报告')

    # ---------- 逐行分类 ----------
    type_breakdown = ' + '.join(f'{t} {sum(1 for d in data if d["type"]==t)} 行'
                                for t in dict.fromkeys(d['type'] for d in data) if t)
    cat_counter = Counter()
    point_rows = defaultdict(set)
    point_evidence = defaultdict(lambda: defaultdict(int))
    row_pts_map = {}
    detail = []
    for row in data:
        a = note_ann.get(row['note'])
        pts = [p for p in (a['pts'] if a else []) if p in points]
        if pts:
            cats = {points[p][1] for p in pts}
            cat = next((c for c in priority if c in cats), pts and points[pts[0]][1])
        elif row['reason'].startswith('Damaged due to DC/FC') or row['reason'] == 'DAMAGED_BY_FC':
            cat = '品质/到货'
        else:
            cat = REASON_MAP.get(row['reason'], '订单/主观')
        row['cat'] = cat
        row['zh'] = a['zh'] if a else ''
        cat_counter[cat] += 1
        key = (row['order'], row['date'])
        row_pts_map[key] = pts
        for p in pts:
            point_rows[p].add(key)
            if row['note']:
                point_evidence[p][row['note']] += 1
        detail.append(row)

    cat_table = sorted([(c, n, n / N) for c, n in cat_counter.items()], key=lambda t: -t[1])
    point_table = sorted(
        [(p, points[p][0], points[p][1], len(rs), len(rs) / N) for p, rs in point_rows.items()],
        key=lambda t: -t[3])
    no_point = sum(1 for pts in row_pts_map.values() if not [p for p in pts if p not in INVALID_PTS])

    print('== 客诉大类 ==')
    for c, n, p in cat_table:
        print(f'{c}: {n} 行 ({p:.1%})')
    print('== 主要客诉点 ==')
    for p, name, c1, n, pct in point_table:
        print(f'{name} [{c1}]: {n} 行 ({pct:.1%})')
    print('无具体观点的行:', no_point)

    # ---------- 渲染 ----------
    def bar(p):
        return f'<span class="track"><i style="width:{p:.1%}"></i></span>'

    cat_rows = ''.join(
        f'<tr><td>{c}</td><td class="num">{n}</td><td class="pct">{p:.1%}</td><td>{bar(p)}</td></tr>'
        for c, n, p in cat_table)

    pt_rows = ''
    for pi, (p, name, c1, n, pct) in enumerate([t for t in point_table if t[3] >= args.min_point_rows]):
        entries = sorted(point_evidence[p].items(), key=lambda kv: -kv[1])
        items = ''.join(
            f'<div class="ev"><div class="ev-en">{en}</div><div class="ev-zh">{note_ann[en]["zh"]}</div>'
            + (f'<div class="ev-n">×{cnt}</div>' if cnt > 1 else '') + '</div>'
            for en, cnt in entries)
        pt_rows += (
            f'<tr class="pt-row" onclick="tg(\'d{pi}\',this)">'
            f'<td>{name}</td><td class="cat">{c1}</td><td class="num">{n}</td>'
            f'<td class="pct">{pct:.1%}</td><td>{bar(pct)}</td><td class="exp">▶</td></tr>'
            f'<tr class="detail" id="d{pi}"><td colspan="6"><div class="evs">{items}</div></td></tr>')

    plat_counter = Counter()
    for r in detail:
        rs = r['reason']
        if rs.startswith('Damaged due to DC/FC'):
            plat_counter['到货已破损'] += 1
        else:
            plat_counter[PLAT_LABEL.get(rs, '其他/未归类')] += 1
    plat_rows = ''.join(
        f'<tr><td>{k}</td><td class="num">{v}</td><td class="pct">{v/N:.1%}</td><td>{bar(v/N)}</td></tr>'
        for k, v in plat_counter.most_common())

    tpl = io_open(TEMPLATE, 'r', encoding='utf-8').read()
    meta_parts = [args.product, args.source, f'统计区间 {args.period}' if args.period else '',
                  type_breakdown + f'，共 {N} 行', '分类方式：逐条通读买家留言提取观点']
    html = (tpl.replace('__TITLE__', args.title)
               .replace('__META__', ' · '.join(m for m in meta_parts if m))
               .replace('__CAT_NOTE__',
                        '留言含具体观点的行按观点归属大类（多条观点取优先级最高者）；'
                        '无留言或无具体观点的行按平台退货原因归类。按占比降序。')
               .replace('__CAT_ROWS__', cat_rows)
               .replace('__N__', str(N))
               .replace('__TYPE_BREAKDOWN__', type_breakdown or f'共 {N} 行')
               .replace('__UNIQUE_NOTES__', str(len(note_counter)))
               .replace('__PT_NOTE__', '一条留言可提取多个观点，按行数排序；'
                        '<b>点击任意客诉点展开该点的买家留言原文与中文翻译</b>。')
               .replace('__PT_ROWS__', pt_rows)
               .replace('__NO_POINT__', str(no_point))
               .replace('__PLAT_ROWS__', plat_rows))
    os.makedirs(args.out_dir, exist_ok=True)
    html_path = os.path.join(args.out_dir, f'{args.title}.html')
    io_open(html_path, 'w', encoding='utf-8').write(html)
    print('HTML saved:', html_path)

    # ---------- 明细 xlsx ----------
    out = Workbook()
    o1 = out.active; o1.title = '客诉大类'
    o1.append(['大类', '行数', '占比'])
    for c, n, p in cat_table:
        o1.append([c, n, p])
    o1.append(['合计', N, 1.0])
    o2 = out.create_sheet('主要客诉点')
    o2.append(['客诉点', '所属大类', '行数', '占比'])
    for p, name, c1, n, pct in point_table:
        o2.append([name, c1, n, pct])
    o3 = out.create_sheet('行级明细')
    o3.append(['订单号', '售后日期', '售后类型', '平台退货原因', '客诉大类', '提取的观点', '买家留言原文', '留言翻译'])
    for r in detail:
        pts = '；'.join(points[p][0] for p in dict.fromkeys(row_pts_map[(r['order'], r['date'])]))
        o3.append([r['order'], r['date'], r['type'], r['reason'], r['cat'], pts, r['note'], r['zh']])
    xlsx_path = os.path.join(args.out_dir, f'{args.title}_明细.xlsx')
    out.save(xlsx_path)
    print('xlsx saved:', xlsx_path)


if __name__ == '__main__':
    main()
