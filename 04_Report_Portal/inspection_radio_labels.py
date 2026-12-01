"""Match privately supplied photographs to MMG radio handsets by physical identity."""
import json
import os
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from mmg_asset_barcodes import is_mmg


def _key(value):
    return value.strip().casefold() if isinstance(value, str) else ''


@lru_cache(maxsize=1)
def _read(raw):
    rows = json.loads(raw)
    if not isinstance(rows, list):
        raise ValueError('Expected an array of photographed radio labels.')
    used_marks, serials, sources = set(), set(), set()
    for row in rows:
        if not isinstance(row, dict) or row.keys() - {'mark', 'serial', 'candidate', 'source_ref'}:
            raise ValueError('Invalid radio label fields.')
        mark, serial = row.get('mark'), row.get('serial', row.get('candidate'))
        if (('serial' in row) == ('candidate' in row) or not isinstance(mark, str)
                or not re.fullmatch(r'SD\d+/\d+', mark) or not isinstance(serial, str)
                or not re.fullmatch(r'[A-Z0-9]+', serial) or mark in used_marks):
            raise ValueError('Invalid or repeated radio label.')
        used_marks.add(mark)
        if 'serial' in row:
            if serial in serials:
                raise ValueError('More than one radio label claims the same serial.')
            serials.add(serial)
        if 'source_ref' in row:
            ref = _key(row['source_ref'])
            if not ref or ref in sources:
                raise ValueError('Invalid or repeated archive reference.')
            sources.add(ref)
    return rows


def source():
    file_name = os.environ.get('MMG_RADIO_LABELS_FILE')
    raw = Path(file_name).read_text(encoding='utf-8') if file_name else os.environ.get('MMG_RADIO_LABELS')
    return _read(raw) if raw else []


def _radio(asset):
    return ('radio' in asset.get('registers', ()) and asset.get('serial_applicable')
            and is_mmg(asset.get('owner') or ''))


def attach(assets):
    """Return every observation once, including those awaiting a unique inventory match."""
    try:
        labels = source()
    except (OSError, ValueError):
        return {'radio_photo_records': [], 'radio_photo_notice': 'Radio label photos are temporarily unavailable.'}
    if not labels:
        return {'radio_photo_records': []}

    marks, references, serials = defaultdict(set), defaultdict(set), defaultdict(set)
    for identity, asset in assets.items():
        if asset.get('physical_ref'):
            marks[_key(asset['physical_ref'])].add(identity)
        if identity.startswith('rental:') and asset.get('source_ref'):
            references[_key(asset['source_ref'])].add(identity)
        if 'radio' in asset.get('registers', ()) and asset.get('serial'):
            serials[_key(asset['serial'])].add(identity)

    records = []
    for label in labels:
        # The optional archive reference is evidence for the join, never a new inventory row.
        record = {key: value for key, value in label.items() if key != 'source_ref'}
        record['status'] = 'unlinked'
        records.append(record)
        mark = _key(label['mark'])
        direct, archival = marks.get(mark, set()), references.get(_key(label.get('source_ref')), set())
        matches = direct | archival
        if len(matches) > 1:
            record['status'] = 'ambiguous'
            continue
        if not matches:
            continue
        identity, = matches
        asset = assets[identity]
        if not _radio(asset):
            record['status'] = 'conflict'
            continue
        if not direct:
            if not asset.get('in_inventory'):
                continue
            make = (asset.get('workbook_evidence') or {}).get('make') or ''
            if (asset.get('physical_ref') or 'motorola' not in (_key(make) + ' ' + _key(asset.get('description')))):
                record['status'] = 'conflict'
                continue
        serial = label.get('serial')
        current = asset.get('serial', '')
        record.update(asset_id=identity, match='physical_mark' if direct else 'archived_reference', status='matched')
        asset['radio_photo'] = record
        if current:
            record['recorded_serial'] = current
        if serial and ((current and _key(current) != _key(serial)) or serials[_key(serial)] - {identity}):
            record['status'] = 'conflict'
            continue
        if not direct:
            asset['physical_ref'] = label['mark']
            asset['physical_ref_source'] = 'Radio label photo'
        if serial and not current:
            asset['serial'] = serial
            asset['serial_source'] = 'Radio label photo'
    return {'radio_photo_records': records}
