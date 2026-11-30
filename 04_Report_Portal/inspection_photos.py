"""Exact product photos from the signed-in MMG tooling and consumables catalogues."""
from collections import defaultdict

from qr_product_art import media_key, published_mmg_snapshot


def _name(value):
    return ' '.join(value.casefold().split()) if isinstance(value, str) else ''


def _rows(items):
    return (row for row in items if isinstance(row, dict)) if isinstance(items, list) else ()


def _picture(web, data, index, *, stock=False):
    pictures = data.get('cpics' if stock else 'pics')
    if type(index) is not int or not isinstance(pictures, list) or not 0 <= index < len(pictures):
        return None
    thumb = pictures[index]
    if not media_key(web, thumb):
        return None
    details = data.get('detail_cpics' if stock else 'detail_pics')
    detail = details.get(str(index)) if isinstance(details, dict) else None
    sources = data.get('tool_photo_sources')
    credit = sources.get(str(index)) if not stock and isinstance(sources, dict) else None
    caption = ' · '.join(credit[key] for key in ('reference', 'supplier', 'note')
                         if isinstance(credit.get(key), str) and credit[key]) if isinstance(credit, dict) else ''
    return thumb, detail if media_key(web, detail) else None, caption


def catalogue(web):
    data = published_mmg_snapshot(web) or {}
    index = {}

    def add(kind, reference, names, picture):
        if not reference:
            return
        key = kind, _name(reference)
        if key in index:
            previous_names, previous_picture = index[key]
            names = names | previous_names
            if previous_picture != picture:
                picture = None
        index[key] = names, picture

    def remember_tool(item, names, picture):
        names.discard('')
        add('asset', item, names, picture)
        for name in names:
            add('tool name', name, {name}, picture)

    assets = list(_rows(data.get('assets')))
    tools = data.get('tools') or {}
    descriptions = defaultdict(set)
    for asset in assets:
        item, desc = asset.get('i'), asset.get('dk')
        tool = tools.get(desc) if isinstance(desc, str) and isinstance(tools, dict) else None
        if isinstance(tool, dict) and isinstance(item, str):
            descriptions[item].update((_name(desc), _name(tool.get('name'))))

    covered = set()
    usage = data.get('utilisation') or {}
    for group in _rows(usage.get('variants') if isinstance(usage, dict) else None):
        names = {_name(group.get('name'))}
        if isinstance(group.get('aliases'), list):
            names.update(_name(alias) for alias in group['aliases'])
        photo = None if group.get('picture_conflict') else _picture(web, data, group.get('pic'))
        for asset in _rows(group.get('assets')):
            item = asset.get('id')
            if isinstance(item, str) and item:
                covered.add(item)
                remember_tool(item, names | descriptions[item], photo)

    # Older dashboards predate the variant catalogue and record pictures on the tool entry.
    for asset in assets:
        item, desc = asset.get('i'), asset.get('dk')
        if not isinstance(item, str) or item in covered or not isinstance(desc, str) or not isinstance(tools, dict):
            continue
        tool = tools.get(desc)
        if isinstance(tool, dict):
            photo_index = tool.get('staff_pic') if tool.get('staff_pic') is not None else tool.get('pic')
            remember_tool(item, set(descriptions[item]), _picture(web, data, photo_index))

    stock_names = defaultdict(set)
    usage = data.get('consumable_usage') or {}
    for line in _rows(usage.get('rows') if isinstance(usage, dict) else None):
        sku = line.get('sku')
        if isinstance(sku, str) and sku:
            stock_names[sku].add(_name(line.get('name')))
    for line in _rows(data.get('clines')):
        sku = line.get('sku')
        if isinstance(sku, str) and sku:
            names = stock_names[sku] | {_name(line.get('name'))}
            add('stock', sku, names, _picture(web, data, line.get('cp'), stock=True))
    return index


def attach(result, index):
    """Decorate response rows only. The inspection ledger and workbook evidence stay separate."""
    def apply(row, stock_line=False):
        for field in ('photo_url', 'photo_detail_url', 'photo_caption'):
            row.pop(field, None)
        name = _name(row.get('description'))
        ref = _name(row.get('source_ref'))
        if stock_line:
            candidate = index.get(('stock', ref))
        elif str(row.get('id', '')).startswith('site:'):
            candidate = index.get(('stock', ref), index.get(('tool name', name)))
        else:
            candidate = index.get(('asset', ref), index.get(('tool name', name)))
        if not name or not candidate or name not in candidate[0] or not candidate[1]:
            return
        thumb, detail, caption = candidate[1]
        row['photo_url'] = thumb
        if detail:
            row['photo_detail_url'] = detail
        if caption:
            row['photo_caption'] = caption

    if 'asset' in result:
        apply(result['asset'])
    for row in result.get('assets', ()):
        apply(row)
    for row in result.get('stock_lines', ()):
        apply(row, stock_line=True)
