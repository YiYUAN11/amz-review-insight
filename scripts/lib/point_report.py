"""Aggregate described opinions without source or order weighting."""
from collections import Counter, defaultdict
from pathlib import Path
from html import escape
import re

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter


def write(directory, title, rows, ops, html_options=None):
    ops = [o for o in ops if o['sentiment'] == '负面']
    row_counts = Counter((o['file'], o['sheet'], o['row']) for o in ops)
    groups = defaultdict(list)
    for op in ops:
        label = op.get('cat3') or op['cat2']
        groups[(op['sentiment'], op['cat1'], op['cat2'], label)].append(op)
    ordered = sorted(groups.items(), key=lambda item: -len(item[1]))
    counts = Counter(op['sentiment'] for op in ops)
    summary = [['情感', '大类', '二级标签', '具体观点', '观点数', '占同情感观点比例']]
    details = [['文件', '工作表', '源表行', '情感', '大类', '二级标签', '具体观点', '原文片段', '中文译文', '完整描述']]
    for keys, items in ordered:
        summary.append([*keys, len(items), len(items)/counts[keys[0]]])
    for o in ops:
        details.append([o['file'], o['sheet'], o['row'], o['sentiment'], o['cat1'], o['cat2'],
                        o.get('cat3') or o['cat2'], o['snippet'], o.get('zh',''), o['raw']])
    base = Path(directory)
    base.mkdir(exist_ok=True, parents=True)
    prefix = re.sub(r'[\\/:*?"<>|]', '_', title)
    book = Workbook()
    for name, table, widths in [('观点汇总', summary, [10,20,30,36,12,22]),
                                ('逐点核对', details, [35,14,12,10,20,30,30,60,48,65])]:
        sheet = book.active if name == '观点汇总' else book.create_sheet()
        sheet.title = name
        for row in table:
            sheet.append(row)
        for cells in sheet.iter_rows():
            for cell in cells:
                if cell.data_type == 'f':
                    cell.data_type = 's'
                cell.alignment = Alignment(wrap_text=True, vertical='top')
        for cell in sheet[1]:
            cell.font = Font(color='FFFFFF',bold=True)
            cell.fill = PatternFill('solid',fgColor='225E65')
        for i,width in enumerate(widths,1):
            sheet.column_dimensions[get_column_letter(i)].width = width
        sheet.freeze_panes='A2'
        sheet.auto_filter.ref=sheet.dimensions
    for cell in book.worksheets[0]['F'][1:]:
        cell.number_format='0.00%'
    book.save(base/(prefix+'_洞察分析.xlsx'))
    note = f"原始描述 {len(rows)} 条，其中 {len(row_counts)} 条提到差评点，共提取 {len(ops)} 个负面观点。"
    lines = ['# '+title, '', note, '', '每个独立观点计一次。下表占比的分母为同情感的全部观点。']
    for sentiment in ('负面',):
        lines.extend(['', '## '+sentiment+'观点', ''])
        for (sent, cat, sub, label), items in ordered:
            if sent != sentiment:
                continue
            n=len(items)
            pct=f'{n/counts[sent]:.2%}'
            heading = sub if sub == label else sub + ' · ' + label
            if heading == '未指明（原文无具体落点）':
                heading = '待核对（自动分类未匹配）'
            lines.append(f'- {cat} / {heading}：{n} 个（{pct}）。例：{items[0]["snippet"]}')
    from point_html import render
    page = render(title, rows, ops, **(html_options or {}))
    (base/(prefix+'_可视化.html')).write_text(page,encoding='utf8')
    (base/(prefix+'_分析报告.md')).write_text('\n'.join(lines),encoding='utf8')
    return dict(raw_total=len(rows), total=len(ops), counts=dict(counts), detail=ops)
