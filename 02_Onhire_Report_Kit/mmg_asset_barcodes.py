"""Verify the physical MMG label against the literal asset in the current SiteIQ register."""
import datetime as dt
import json
import os
import tempfile
import re
from collections import defaultdict
from pathlib import Path


PRIVATE_SEED = 'mmg_asset_references.json'
PROJECT = 'MMG Dugald River Mine'
SOURCE_FIELDS = {'item', 'mmg_barcode', 'source_schedule', 'source_kind', 'source_requested'}
SOURCE_KINDS = {'RENTAL_STOCK', 'ON_HIRE', 'STOCKTAKE', 'TRANSACTION_CHARGES',
                'TRANSACTION_WITHOUT_CHARGES', 'CUSTOMER_CONTRACTOR_EQUIP'}
ASSET_TAG = re.compile(r'[A-Z0-9](?:[A-Z0-9 ./_:-]{0,126}[A-Z0-9])?', re.IGNORECASE | re.ASCII)


def text(value):
    return str(value).strip() if value is not None else ''


def is_mmg(owner):
    return text(owner).casefold() in ('mmg', 'mmg australia limited')


def matching_project(reference, field):
    # Several SiteIQ formats contain only the project schedule.
    return field not in reference or text(reference[field]).casefold() == 'mmg dugald river mine'


def physical_reference(item, barcode):
    """Preserve the literal equipment marking, including slashes and leading zeros."""
    item, barcode = text(item), text(barcode)
    if (barcode.casefold() == item.casefold() or barcode.upper().startswith('ZINI')
            or not ASSET_TAG.fullmatch(barcode) or not any(c.isdigit() for c in barcode)
            or not barcode.strip('0')):
        return None
    return barcode


def observation(kind, item, barcode, owner):
    barcode = physical_reference(item, barcode)
    return (kind, text(item), barcode, text(owner)) if barcode else None


def prior_observations(previous):
    """Older private snapshots can carry verified physical references on individual rental facts."""
    if 'mmg_asset_barcode_observations' in previous:
        return previous['mmg_asset_barcode_observations']
    prior = set()
    for group in ('hires', 'movements'):
        for row in previous.get(group, ()):
            owner = row.get('source_owner')
            if is_mmg(owner) and row.get('item'):
                pair = observation('tool', row['item'], row.get('mmg_barcode'), owner)
                if pair:
                    prior.add(pair)
    return prior


def seed_entries(payload, *, merging=False):
    """Validate the complete private register before updating or consuming it."""
    from mmg_schedule_history import schedule_register

    if (not isinstance(payload, dict) or set(payload) != {'schema', 'project', 'entries'}
            or type(payload['schema']) is not int or payload['schema'] != 1 or payload['project'] != PROJECT):
        raise ValueError('Expected the MMG Dugald River asset reference register.')
    rows = payload['entries']
    if not isinstance(rows, list) or not 0 < len(rows) <= (20000 if merging else 10000):
        raise ValueError('The register must contain between 1 and 10,000 references.')
    known_schedules = {r['schedule'] for r in schedule_register()}
    by_item, by_tag = {}, {}
    for row in rows:
        if (not isinstance(row, dict) or set(row) != SOURCE_FIELDS
                or any(not isinstance(v, str) or not v or len(v) > 256 or v.strip() != v for v in row.values())):
            raise ValueError('Each asset reference needs an item, physical reference and source record.')
        item, barcode = row['item'], row['mmg_barcode']
        if (not ASSET_TAG.fullmatch(item) or not observation('tool', item, barcode, 'MMG')
                or row['source_schedule'] not in known_schedules or row['source_kind'] not in SOURCE_KINDS):
            raise ValueError('The register contains an invalid identifier or unrecognised SiteIQ source.')
        try:
            stamp = dt.datetime.strptime(row['source_requested'], '%Y-%m-%dT%H:%M')
        except ValueError:
            raise ValueError('A source timestamp is invalid.') from None
        if stamp.isoformat(timespec='minutes') != row['source_requested']:
            raise ValueError('A source timestamp is invalid.')
        key, tag = item.casefold(), barcode.casefold()
        if (key in by_item and (by_item[key]['item'], by_item[key]['mmg_barcode']) != (item, barcode)
                or tag in by_tag and by_tag[tag] != key):
            raise ValueError('The register contains conflicting asset references.')
        by_item.setdefault(key, row)
        by_tag[tag] = key
    if len(by_item) > 10000:
        raise ValueError('The register exceeds the asset limit.')
    if by_item.keys() & by_tag.keys():
        raise ValueError('A physical reference collides with an item number.')
    return list(by_item.values())


def load_seed(path):
    return seed_entries(json.loads(Path(path).read_text(encoding='utf-8')))


def merge_seed(directory, incoming):
    rows = seed_entries(incoming)
    path = Path(directory) / PRIVATE_SEED
    existing = load_seed(path) if path.exists() else []
    merged = seed_entries({'schema': 1, 'project': PROJECT, 'entries': [*existing, *rows]}, merging=True)
    if len(merged) != len(existing):
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=directory, delete=False) as tmp:
                temp_path = Path(tmp.name)
                json.dump({'schema': 1, 'project': PROJECT, 'entries': merged}, tmp, separators=(',', ':'))
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(temp_path, path)
        finally:
            if temp_path:
                temp_path.unlink(missing_ok=True)
    return {'received': len(rows), 'added': len(merged) - len(existing), 'total': len(merged)}


def build(raw_rental, rental, sales, transactions, stocktake, prior, *, history=()):
    """Return the public lookup and private same-schedule observations for the next pull."""
    eligible = {text(r.get('ITEM_NUMBER')) for r in rental if is_mmg(r.get('OWNER'))}
    current = set()
    claims = defaultdict(set)
    product_codes = set()
    for row in raw_rental:
        item = text(row.get('ITEM_NUMBER'))
        for column in ('SKU_NUMBER', 'PRODUCT_VARIANT'):
            product = text(row.get(column)).casefold()
            if product and product != item.casefold():
                product_codes.add(product)
        for column in ('ITEM_NUMBER', 'ITEM_BARCODE'):
            value = text(row.get(column))
            if value:
                claims[value.casefold()].add(('tool', item))
        pair = observation('tool', item, row.get('ITEM_BARCODE'), row.get('OWNER'))
        if pair:
            current.add(pair)
    for row in sales:
        for column in ('SKU_NUMBER', 'SKU_BARCODE'):
            value = text(row.get(column))
            if value:
                claims[value.casefold()].add(('cons', text(row.get('SKU_NUMBER'))))

    current.update(stocktake)
    for row in transactions:
        for column in ('PRODUCT_VARIANT', 'PRODUCT_VARIANT_ID', 'SKU_NUMBER'):
            product = text(row.get(column)).casefold()
            if product and product != text(row.get('SKU/ITEM_NUMBER')).casefold():
                product_codes.add(product)
        kind = 'tool' if text(row.get('PRODUCT_CATEGORY')).casefold() == 'rental' else 'other'
        pair = observation(kind, row.get('SKU/ITEM_NUMBER'), row.get('LATEST_BARCODE'), row.get('ITEM_OWNER'))
        if pair:
            current.add(pair)
    for row in prior:
        pair = observation(*row)
        if pair:
            current.add(pair)
    historical = {('tool', row['item'], row['mmg_barcode'], 'MMG') for row in history}
    for barcode in {row[2] for row in current | historical}:
        if barcode.casefold() in product_codes:
            current.add(('product', '', barcode, ''))

    labels = defaultdict(set)
    disputed_owners = set()
    for kind, item, barcode, owner in current | historical:
        claims[barcode.casefold()].add((kind, item))
        if kind == 'tool' and item in eligible:
            if owner and not is_mmg(owner):
                disputed_owners.add(item)
            else:
                labels[item].add(barcode)

    verified = {}
    for item, candidates in labels.items():
        if len(candidates) != 1 or item in disputed_owners:
            continue
        barcode = next(iter(candidates))
        own_claim = {('tool', item)}
        if claims[item.casefold()] == own_claim and claims[barcode.casefold()] == own_claim:
            verified[item] = barcode
    return verified, sorted(current)
