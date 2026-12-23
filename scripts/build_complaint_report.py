# -*- coding: utf-8 -*-
"""客诉分类报告生成器 v4（通读标注驱动，无编号体系）

核心逻辑：逐条通读买家留言 → 人工标注（流畅翻译 + "大类|观点名"细粒度观点）→
客诉大类 / 主要客诉点 / 平台退货理由 三模块 HTML 报告 + 行级明细 Excel。

用法：
  1) 导出标注骨架（唯一留言清单，人工填写 zh 翻译与观点）：
     python build_complaint_report.py --corpus 语料.xlsx --export-annotations annotations.json
  2) 生成报告（标注完成后）：
     python build_complaint_report.py --corpus 语料.xlsx --annotations annotations.json \
         --product "商品名" --period "2026-09-24 ~ 2026-12-17" --out-dir output/xxx

标注文件格式（JSON，键为留言原文）：
  {
    "_meta": {"说明": "每条留言填写 [流畅中文翻译, [\"大类|观点名\", ...]]"},
    "留言原文A": ["流畅中文翻译", ["铰链/结构|前屏边框细条断裂"]],
    "留言原文B": ["...", []]                                  # 观点为空 = 无具体观点
  }

观点名格式：`大类|观点名`（观点名自由命名，颗粒度 = 部位 + 症状）。
不写大类的裸观点名会归入"未标注大类"。
"""
import argparse, json, os, re, sys
from collections import Counter, defaultdict
from openpyxl import Workbook, load_workbook

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(SKILL_DIR, 'assets', 'complaint_template.html')

CAT_PRIORITY = ['铰链/结构', '屏幕保护膜', '尺寸/厚重/贴合', '品质/到货', '外观/预期', '订单/主观']
NO_CAT = '未标注大类'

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


def read_corpus(path, note_col, reason_col, type_col, order_col, date_col, type_filter, model_col='型号', color_col='颜色'):
    if str(path).lower().endswith('.csv'):
        import csv as _csv
        with open(path, 'r', encoding='utf-8-sig', newline='') as f:
            rows = [tuple(r) for r in _csv.reader(f)]
    else:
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
    h_asin = col('asin', ['asins', '子asin'])
    h_model = col(model_col, ['型号', '手机型号', '机型', '适配型号', 'model'])
    h_color = col(color_col, ['颜色', 'color_name', '颜色名', 'color'])
    missing = [n for n, h in [('留言', h_note)] if h is None]
    if missing:
        raise SystemExit(f'语料缺少必需列: {missing}；实际表头: {hdr}')
    # 表头识别结果打印（供调用者核对，防止静默错列）
    print('== 表头列识别 ==')
    for label, h in [('买家留言', h_note), ('售后原因', h_reason), ('售后类型', h_type),
                     ('订单号', h_order), ('日期', h_date), ('ASIN', h_asin),
                     ('型号', h_model), ('颜色', h_color)]:
        print(f'  {label}: {h if h else "（未找到，留空）"}')
    if h_model is None or h_color is None:
        print('  ⚠️ 型号/颜色列未在表头中识别到，将回退用 meta.variants 按 ASIN 映射（可用 --model-col/--color-col 显式指定）')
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
            'asin': str(r[hdr.index(h_asin)] or '').strip() if h_asin else '',
            'model': str(r[hdr.index(h_model)] or '').strip() if h_model else '',
            'color': str(r[hdr.index(h_color)] or '').strip() if h_color else '',
        })
    # 语料概况（取数自检：确认数据完整、留言列非空）
    dates_all = sorted(d['date'] for d in data if d['date'])
    n_note = sum(1 for d in data if d['note'])
    print('== 语料概况 ==')
    print(f'  行数: {len(data)}｜日期范围: {dates_all[0] if dates_all else "?"} ~ {dates_all[-1] if dates_all else "?"}'
          f'｜有留言行: {n_note}（{n_note/len(data):.0%}）｜唯一留言: {len(set(d["note"] for d in data if d["note"]))}')
    if n_note == 0:
        raise SystemExit('语料中没有任何买家留言——请检查列名是否读对、或确认数据源确实包含留言列')
    return data


def _split_variant(v):
    """'黑色 · IPH18Fold' → ('黑色','IPH18Fold')"""
    parts = [x.strip() for x in re.split(r'[·・|]', v or '')]
    parts = [p for p in parts if p]
    if len(parts) >= 2:
        return parts[0], ' '.join(parts[1:])
    return '', (parts[0] if parts else '')


def load_meta(meta_path):
    """读取型号/颜色映射与退货趋势元数据（monitor.json variants + monitor-run 合并导出）。

    支持两种输入：
      1) meta json：{"variants": {asin: "黑色 · IPH18Fold"}, "run": {"dates": [...], "items": [{"asin","color","daily","avgRate"}]}}
      2) monitor-run json 本身（仅趋势，无 variants；颜色取 run.items[].color）
    """
    raw = json.loads(io_open(meta_path, 'r', encoding='utf-8').read())
    variants, run = {}, {}
    if 'variants' in raw or 'run' in raw:
        variants = raw.get('variants') or {}
        run = raw.get('run') or {}
    elif 'tags' in raw and 'dates' in raw:
        run = raw
    else:
        raise SystemExit(f'meta 文件格式无法识别: {meta_path}')
    items = run.get('items')
    if items is None and isinstance(run.get('tags'), dict):
        items = [it for arr in run['tags'].values() for it in arr]
    items = items or []
    for it in items:
        a = it.get('asin')
        if a and not variants.get(a) and it.get('color'):
            variants[a] = it['color']
    out_items = []
    dates = run.get('dates') or []
    def _align(val, name, a):
        """把 daily/sales 字段统一为与 dates 对齐的数组；字典自动转换，长度/类型非法报错"""
        if isinstance(val, dict):
            if not dates:
                raise SystemExit(f'meta 校验失败: item {a} 的 {name} 是字典但 run.dates 为空，无法对齐；请提供 dates 或改为数组')
            val = [val.get(d, 0) for d in dates]
            print(f'  ⚠️ meta 修复: item {a} 的 {name} 是字典，已按 dates 自动转换为长度 {len(val)} 的数组（建议直接生成数组格式）')
        elif not isinstance(val, list):
            raise SystemExit(f'meta 校验失败: item {a} 的 {name} 类型为 {type(val).__name__}，必须是数组（与 dates 一一对齐）')
        if dates and len(val) != len(dates):
            raise SystemExit(f'meta 校验失败: item {a} 的 {name} 长度 {len(val)} 与 dates 长度 {len(dates)} 不一致，趋势图将错位；请重新对齐生成')
        return val
    for it in items:
        a = it.get('asin')
        v = variants.get(a, '') or it.get('color', '')
        c, m = _split_variant(v)
        daily = _align(it.get('daily') or [], 'daily', a)
        sales = _align(it.get('sales') or [], 'sales', a) if it.get('sales') else []
        out_items.append({'asin': a, 'color': c, 'model': m,
                          'daily': daily, 'sales': sales, 'rate': it.get('avgRate') or 0})
    if dates and items:
        print(f'meta 趋势校验通过: {len(dates)} 天 × {len(items)} 个 ASIN，daily 合计 '
              f'{sum(sum(it["daily"]) for it in out_items)}'
              + (f'，{sum(1 for it in out_items if it["sales"])} 个 ASIN 附带销量（趋势图可切换退货率）'
                 if any(it["sales"] for it in out_items) else ''))
    if dates and items:
        print(f'meta 趋势校验通过: {len(dates)} 天 × {len(items)} 个 ASIN，daily 合计 '
              f'{sum(sum(it["daily"]) for it in out_items)}')
    return {'variants': variants,
            'run': {'dates': run.get('dates') or [], 'items': out_items,
                    'window': run.get('window', ''), 'days': run.get('days', 0)}}


def export_annotations(data, out_path):
    counter = Counter(d['note'] for d in data if d['note'])
    skel = {'_meta': {'说明': '每条留言填写 [流畅中文翻译, ["大类|观点名", ...]]；观点名自由命名，颗粒度=部位+症状，见 references/v4-classification-guide.md'}}
    for note, cnt in sorted(counter.items(), key=lambda x: -x[1]):
        skel[note] = ['', []]
    io = io_open(out_path, 'w', encoding='utf-8')
    json.dump(skel, io, ensure_ascii=False, indent=1)
    io.close()
    print(f'标注骨架已导出: {out_path}（{len(counter)} 条唯一留言）')
    # 侧车清单：按留言首段预聚类，方便逐组通读标注
    groups = defaultdict(list)
    for note, cnt in sorted(counter.items(), key=lambda x: -x[1]):
        first = note.split('|')[0].strip() or '(无首段)'
        groups[first].append((note, cnt))
    side = out_path.rsplit('.', 1)[0] + '_分组清单.txt'
    with io_open(side, 'w', encoding='utf-8') as f:
        f.write(f'标注分组清单（共 {len(counter)} 条唯一留言，{len(groups)} 组，按首段聚类）\n')
        f.write(f'标注进度可在生成报告时自动打印；建议每组通读后回填 annotations.json\n\n')
        for first, arr in sorted(groups.items(), key=lambda x: -sum(c for _, c in x[1])):
            f.write(f'== [{first}]（{len(arr)} 条 / 共 {sum(c for _, c in arr[1:])+arr[0][1]} 行）==\n')
            for note, cnt in arr:
                f.write(f'  x{cnt} {note[:120]}\n')
            f.write('\n')
    print(f'分组清单已导出: {side}（{len(groups)} 组）')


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
    ap.add_argument('--model-col', default='型号', help='型号列名（自动尝试：型号/手机型号/机型等别名）')
    ap.add_argument('--color-col', default='颜色', help='颜色列名（自动尝试：颜色/颜色名/color 等别名）')
    ap.add_argument('--type-filter', default='退货,换货', help='纳入分析的售后类型，逗号分隔；留空=不过滤')
    ap.add_argument('--min-point-rows', type=int, default=2, help='客诉点进 HTML 表格的最小行数')
    ap.add_argument('--meta', help='可选：型号/颜色映射与退货趋势元数据 json（含 variants + run）；语料无 型号/颜色 列时从 ASIN 映射；趋势图数据来自 monitor-run')
    args = ap.parse_args()

    data = read_corpus(args.corpus, args.note_col, args.reason_col, args.type_col,
                       args.order_col, args.date_col,
                       [t.strip() for t in args.type_filter.split(',') if t.strip()] or None,
                       args.model_col, args.color_col)
    N = len(data)
    print('纳入分析行数:', N)

    if args.export_annotations:
        export_annotations(data, args.export_annotations)
        return

    if not args.annotations:
        raise SystemExit('请先 --export-annotations 导出骨架，人工通读标注后再用 --annotations 生成报告')

    # ---------- 加载标注（支持逗号分隔多个文件，分批标注后合并） ----------
    ann_raw = {}
    ann_files = [p.strip() for p in str(args.annotations).split(',') if p.strip()]
    for af in ann_files:
        part = json.loads(io_open(af, 'r', encoding='utf-8').read())
        overlap = set(part) & set(ann_raw)
        if overlap:
            print(f'!! {af} 与先前文件有 {len(overlap)} 条重复标注，以后者为准')
        ann_raw.update(part)
    note_ann = {k: {'zh': v[0], 'pts': v[1]} for k, v in ann_raw.items()
                if not k.startswith('_')}
    # 标注进度统计
    n_zh = sum(1 for a in note_ann.values() if a['zh'])
    n_pts = sum(1 for a in note_ann.values() if a['pts'])
    n_empty = sum(1 for a in note_ann.values() if not a['zh'] and not a['pts'])
    print(f'标注进度: 翻译已填 {n_zh}/{len(note_ann)}｜含观点 {n_pts}｜完全空白 {n_empty}')

    def parse_pt(p):
        """'大类|观点名|原文片段' → (观点名, 大类, 原文片段)；'大类|观点名' → (观点名, 大类, '')"""
        parts = p.split('|')
        if len(parts) >= 3:
            return parts[1].strip(), parts[0].strip(), parts[2].strip()
        if len(parts) == 2:
            return parts[1].strip(), parts[0].strip(), ''
        return p.strip(), NO_CAT, ''

    note_counter = Counter(d['note'] for d in data if d['note'])

    covered = sum(1 for n in note_counter if n in note_ann)
    print(f'标注覆盖: {covered}/{len(note_counter)} 条唯一留言')
    if covered < len(note_counter):
        unann = [n for n in note_counter if n not in note_ann][:10]
        print('!! 未标注留言示例:', [n[:60] for n in unann])
        raise SystemExit('存在未标注留言——必须通读全部留言后再生成报告')

    # ---------- 型号 / 颜色映射（来自 meta 的 variants，按 ASIN 自动回填） ----------
    meta = None
    variant_map = {}
    if args.meta:
        meta = load_meta(args.meta)
        variant_map = meta['variants']

    # ---------- 逐行分类 ----------
    type_breakdown = ' + '.join(f'{t} {sum(1 for d in data if d["type"]==t)} 行'
                                for t in dict.fromkeys(d['type'] for d in data) if t)
    cat_counter = Counter()
    unmapped_reasons = Counter()
    point_rows = defaultdict(set)
    point_evidence = defaultdict(lambda: defaultdict(int))
    detail = []
    for row in data:
        a = note_ann.get(row['note'])
        pts = [parse_pt(p) for p in (a['pts'] if a else [])]
        if pts:
            cats = {cat for _, cat, _ in pts}
            cat = next((c for c in CAT_PRIORITY if c in cats),
                       next((cat for _, cat, _ in pts), NO_CAT))
        elif row['reason'].startswith('Damaged due to DC/FC') or row['reason'] == 'DAMAGED_BY_FC':
            cat = '品质/到货'
        else:
            cat = REASON_MAP.get(row['reason'], '订单/主观')
            if row['reason'] and row['reason'] not in REASON_MAP:
                unmapped_reasons[row['reason']] += 1
        row['cat'] = cat
        row['zh'] = a['zh'] if a else ''
        row['pts'] = pts  # 逐行保存观点，避免 (订单,日期) 重复键互相覆盖
        v = variant_map.get(row['asin'] or '', '')
        vc, vm = _split_variant(v)
        row['model'] = row['model'] or vm
        row['color'] = row['color'] or vc
        cat_counter[cat] += 1
        row_key = (row['order'], row['date'], row['note'], row['reason'])
        for p in pts:
            pk = (p[0], p[1])  # 按 (观点名, 大类) 聚合，原文引用片段不影响点的归并
            point_rows[pk].add(row_key)
            if row['note']:
                point_evidence[pk][row['note']] += 1
        detail.append(row)

    cat_table = sorted([(c, n, n / N) for c, n in cat_counter.items()], key=lambda t: -t[1])
    point_table = sorted(
        [(p, p[0], p[1], len(rs), len(rs) / N) for p, rs in point_rows.items()],
        key=lambda t: -t[3])
    no_point = sum(1 for r in detail if not (r.get('pts') or []))
    n_uncat = sum(1 for (name, cat) in point_rows if cat == NO_CAT)
    if n_uncat:
        print(f'!! {n_uncat} 个观点未按"大类|观点名"格式书写，已归入[{NO_CAT}]')

    print('== 客诉大类 ==')
    if unmapped_reasons:
        top_unmapped = unmapped_reasons.most_common(8)
        print(f'!! {sum(unmapped_reasons.values())} 行使用了未收录的平台原因码（已按订单/主观兜底），'
              f'建议核对: ' + ', '.join(f'{k}({v})' for k, v in top_unmapped))
    for c, n, p in cat_table:
        print(f'{c}: {n} 行 ({p:.1%})')
    print('== 主要客诉点 ==')
    for p, name, c1, n, pct in point_table:
        print(f'{name} [{c1}]: {n} 行 ({pct:.1%})')
    print('无具体观点的行:', no_point)

    # ---------- 渲染（模板内嵌 JSON，前端按 型号/颜色 筛选联动渲染） ----------
    tpl = io_open(TEMPLATE, 'r', encoding='utf-8').read()
    models = sorted({r['model'] for r in detail if r['model']})
    colors = sorted({r['color'] for r in detail if r['color']})

    data_rows = []
    for r in detail:
        pts = [list(p) for p in dict.fromkeys(r.get('pts') or [])]
        data_rows.append({
            'asin': r['asin'], 'm': r['model'], 'c': r['color'], 'd': r['date'],
            'cat': r['cat'], 'rsn': r['reason'], 'o': r['order'], 't': r['type'],
            'note': r['note'], 'pts': pts,
        })
    used_notes = {r['note'] for r in detail if r['note']}
    ann_out = {}
    for n in used_notes:
        a = note_ann.get(n)
        if a:
            ann_out[n] = {'zh': a['zh'], 'pts': list(a['pts'])}
    trend = {'dates': [], 'items': []}
    overall_rate = None
    if meta:
        run = meta['run']
        trend['dates'] = run.get('dates') or []
        trend['items'] = run.get('items') or []
        rates = [it.get('rate') or 0 for it in trend['items'] if it.get('rate')]
        if rates:
            overall_rate = sum(rates) / len(rates)
    payload = {'rows': data_rows, 'ann': ann_out, 'trend': trend,
               'minPointRows': args.min_point_rows, 'overallRate': overall_rate}
    data_json = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')

    period_end = max((r['date'] for r in detail if r['date']), default='')
    meta_parts = [args.product, args.source, f'统计区间 {args.period}' if args.period else '',
                  type_breakdown + f'，共 {N} 行', '分类方式：识别买家退货留言提取差评点']
    html = (tpl.replace('__TITLE__', args.title)
               .replace('__META__', ' · '.join(m for m in meta_parts if m))
               .replace('__CAT_NOTE__',
                        '留言含具体观点的行按观点归属大类（多条观点取优先级最高者）；'
                        '无留言或无具体观点的行按平台退货原因归类。按占比降序。')
               .replace('__N_MODELS__', str(len(models)))
               .replace('__N_COLORS__', str(len(colors)))
               .replace('__N__', str(N))
               .replace('__TYPE_BREAKDOWN__', type_breakdown or f'共 {N} 行')
               .replace('__UNIQUE_NOTES__', str(len(note_counter)))
               .replace('__PERIOD_END__', period_end)
               .replace('__DATA_JSON__', data_json))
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
    o3.append(['订单号', '售后日期', '售后类型', '型号', '颜色', '平台退货原因', '客诉大类', '提取的观点', '原文依据', '买家留言原文', '留言翻译'])
    for r in detail:
        rpts = dict.fromkeys(r.get('pts') or [])
        pts = '；'.join(p[0] for p in rpts)
        quotes = '；'.join(p[2] for p in rpts if p[2])
        o3.append([r['order'], r['date'], r['type'], r['model'], r['color'], r['reason'], r['cat'], pts, quotes, r['note'], r['zh']])
    xlsx_path = os.path.join(args.out_dir, f'{args.title}_明细.xlsx')
    # 基础排版：冻结首行、自动筛选、常用列宽
    widths = {'行级明细': [16, 12, 9, 13, 9, 22, 12, 30, 26, 42, 34]}
    for ws in (o1, o2, o3):
        ws.freeze_panes = 'A2'
        ws.auto_filter.ref = ws.dimensions
    for name, ws_cols in widths.items():
        ws = out[name]
        for i, w in enumerate(ws_cols, 1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = w
    for i, w in enumerate([16, 9, 9], 1):
        o1.column_dimensions[o1.cell(1, i).column_letter].width = w
    for i, w in enumerate([30, 14, 9, 9], 1):
        o2.column_dimensions[o2.cell(1, i).column_letter].width = w
    out.save(xlsx_path)
    print('xlsx saved:', xlsx_path)


if __name__ == '__main__':
    main()
