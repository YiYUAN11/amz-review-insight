"""Render the shared offline negative-feedback report template."""
from collections import Counter, defaultdict
from html import escape
from pathlib import Path
import re


def render(title, rows, ops, scope='', *, product='', period='', row_label='反馈记录', overview_groups=None, featured=None, analyzed_count=None):
    def key(row):
        return row.get('file', ''), row.get('sheet', ''), row.get('row')

    def percent(n):
        return f'{n / len(ops):.1%}' if ops else '0.0%'

    def track(n):
        return f'<span class="track"><i style="width:{percent(n)}"></i></span>'

    by_row = defaultdict(list)
    # 差评点证据区按部件/属性维度分卡：cat2 形如「部件 · 失效大类」，取部件段作为卡片名，
    # 同一部件的不同失效大类合并在一张卡内（如支架、屏幕保护膜、摄像头/镜头区各自成卡，
    # 不与其他部件或不同一级大类混在一起）；卡内再按差评点（cat3）逐条列证据。
    by_group = defaultdict(lambda: defaultdict(list))
    for op in ops:
        by_row[key(op)].append(op)
        dim = op['cat2']
        card = dim.split(' · ', 1)[0] if ' · ' in dim else dim
        label = op.get('cat3')
        heading = label if label and label != dim and label != card else dim.split(' · ')[-1]
        by_group[card][heading].append(op)
    originals, ids = [], {}
    example = ''
    for index, row in enumerate(rows, 1):
        raw = row.get('raw') or row.get('text', '')
        if not raw:
            continue
        matches = by_row.get(key(row), [])
        ref = f'R{index:03}'
        ids[key(row)] = ref
        date = escape(str(row.get('date', ''))[:10])
        labels = '、'.join(dict.fromkeys(o.get('cat3') or o['cat2'] for o in matches))
        zh = row.get('raw_zh') or next((o['raw_zh'] for o in matches if o.get('raw_zh')), '')
        translation = f'<p>{escape(zh)}</p>' if zh else ''
        originals.append(f'<article class="raw-row" id="raw-{ref}"><div class="raw-meta"><strong>{ref}</strong><span>{date}</span><b>{len(matches)} 个负面观点</b></div><p class="raw-copy">{escape(raw)}</p>{translation}<small>{escape(labels)}</small></article>')
        if not example and len(matches) > 1:
            example = f'<section class="card block"><h2>一条留言提取几个观点</h2><p>{ref} 提取 {len(matches)} 个负面观点：{escape(labels)}。</p><blockquote>{escape(raw)}{translation}</blockquote></section>'
    overview = defaultdict(set)
    for op in ops:
        name = (overview_groups or {}).get(op['cat1'], op['cat1'])
        overview[name].add(key(op))
    denominator = len(by_row) if analyzed_count is None else analyzed_count
    if denominator < len(by_row) or denominator > len(rows):
        raise ValueError('分析记录数超出有效范围')
    def rate(n):
        return f'{n / denominator:.1%}' if denominator else '—'
    featured = featured or max(overview, key=lambda name: len(overview[name]), default='反馈')
    bars, cards = [], []
    for name, records in sorted(overview.items(), key=lambda it: -len(it[1])):
        n = len(records)
        width = rate(n) if denominator else '0%'
        bars.append(f'<div class="bar"><span>{escape(name)}</span><span class="track"><i style="width:{width}"></i></span><b>{n}/{denominator} · {rate(n)}</b></div>')
    for cat, topics in sorted(by_group.items(), key=lambda x: -sum(map(len, x[1].values()))):
        n = sum(map(len, topics.values()))
        score = f'{n} 个 · {percent(n)}'
        parts = [f'<section class="card"><h3>{escape(cat)} <span>{score}</span></h3>']
        for heading, items in sorted(topics.items(), key=lambda x: -len(x[1])):
            size = len(items)
            parts.append(f'<details class="topic"><summary><span>{escape(heading)}</span><b>{size} 个 · {percent(size)}</b>{track(size)}</summary><ul class="quotes">')
            for op in items:
                ref = ids[key(op)]
                loc = ' · '.join(map(str, key(op)))
                parts.append(f'<li><small><a href="#raw-{ref}">{ref}</a> · {escape(loc)} · 本条共 {len(by_row[key(op)])} 个负面观点</small><p>观点原文：{escape(op["snippet"])}</p><p>中文译文：{escape(op.get("zh") or "待翻译")}</p></li>')
            parts.append('</ul></details>')
        cards.append(''.join(parts) + '</section>')
    values = dict(TITLE=escape(title), SCOPE=escape(scope), TOTAL=str(len(ops)), NEG_ROWS=str(len(by_row)), RAW_ROWS=str(len(originals)), TOPICS=str(sum(map(len, by_group.values()))), BARS=''.join(bars), EXAMPLE=example, CARDS=''.join(cards), ORIGINALS=''.join(originals), ROWS=str(len(rows)))
    values.update(EMPTY=str(len(rows)-len(originals)), NO_NEG=str(len(originals)-len(by_row)), PRODUCT=escape(product or title), PERIOD=escape(period or scope), ROW_LABEL=escape(row_label), ANALYZED=str(denominator), FEATURE=escape(featured), FEATURE_RATE=rate(len(overview.get(featured, ()))))
    template = (Path(__file__).resolve().parents[2] / 'templates/web/points.html').read_text(encoding='utf8')
    return re.sub(r'<!--([A-Z_]+)-->', lambda m: values[m[1]], template)
