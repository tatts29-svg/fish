"""The 30 November MMG closeout approval for stock lines identified in the current exports."""
import datetime as dt
import json
from functools import lru_cache
from zipfile import BadZipFile

from openpyxl import load_workbook

from upload_policy import MMG_SCHEDULE, check_workbook

APPROVED_ON = '2026-11-30'
SOURCES = {'zero_available': ('cons', 'SALES_STOCK', 'SKU_NUMBER', 'AVAILABLE_QUANTITY'),
           'failed_baseplan': ('tool', 'RENTAL_STOCK', 'ITEM_NUMBER', 'ITEM_STATUS')}


@lru_cache(maxsize=4)
def _eligible_keys(path, version, reason, as_at):
    from stocktake import quantity
    from variant_history import requested_time

    _, sheet, id_field, field = SOURCES[reason]
    check_workbook(path)
    book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        if requested_time(book).isoformat(timespec='minutes') != as_at:
            return None
        ws = book[sheet]
        ws.reset_dimensions()
        rows = iter(ws.values)
        headers = [str(value or '').strip().upper() for value in next(rows)]
        if headers.count(id_field) != 1 or headers.count(field) != 1:
            return None
        id_col, value_col = headers.index(id_field), headers.index(field)
        # SiteIQ Sales Stock carries both shelf balances and individual worker movements.
        company_col = headers.index('COMPANY_NAME') if reason == 'zero_available' else None
        eligible, others = set(), set()
        for row in rows:
            if not any(row) or (company_col is not None and str(row[company_col] or '').strip()):
                continue
            key = str(row[id_col] or '').strip().casefold()
            value = row[value_col]
            matched = (quantity(value) == 0 if reason == 'zero_available'
                       else ' '.join(str(value or '').casefold().split()) == 'failed baseplan')
            (eligible if matched else others).add(key)
        # One conflicting source line is enough to prevent an administrative completion.
        return eligible - others - {''}
    finally:
        book.close()


def _stamp(value, reason):
    if reason == 'failed_baseplan':
        return dt.datetime.strptime(value, '%d %b %Y %H:%M').isoformat(timespec='minutes')
    return dt.datetime.fromisoformat(value).isoformat(timespec='minutes')


def _approval(conn, reason, stamp, eligible, preview):
    prior = conn.execute('SELECT * FROM closeout_approvals WHERE schedule=? AND reason=?',
                         (MMG_SCHEDULE, reason)).fetchone()
    if not prior:
        if preview or not '2026-11-25' <= stamp[:10] <= APPROVED_ON:
            return None
        keys = json.dumps(sorted(eligible)) if eligible is not None else None
        conn.execute('INSERT INTO closeout_approvals VALUES (?, ?, ?, ?, ?, ?, ?)',
                     (MMG_SCHEDULE, reason, APPROVED_ON, stamp, keys, stamp, keys))
        return (stamp, len(eligible), eligible) if eligible is not None else None
    if eligible is None or stamp < prior['last_source_asat']:
        return None
    if prior['approved_keys'] is None:
        # A workbook can be changing during publication. Only the originally
        # selected report may supply this reason's initial set on a retry.
        if preview or stamp != prior['approved_source_asat']:
            return None
        keys = json.dumps(sorted(eligible))
        conn.execute('UPDATE closeout_approvals SET approved_keys=?,active_keys=? WHERE schedule=? AND reason=?',
                     (keys, keys, MMG_SCHEDULE, reason))
        return stamp, len(eligible), eligible
    active = set(json.loads(prior['active_keys']))
    keep = active & eligible
    if not preview and (stamp != prior['last_source_asat'] or keep != active):
        conn.execute('''UPDATE closeout_approvals SET last_source_asat=?, active_keys=?
                        WHERE schedule=? AND reason=?''',
                     (stamp, json.dumps(sorted(keep)), MMG_SCHEDULE, reason))
    return prior['approved_source_asat'], len(json.loads(prior['approved_keys'])), keep


def eligible_sources(rows, stamps, job):
    """Match each report source against the exact original export before allowing the closeout exception."""
    sources = {}
    for reason, (kind, sheet, _, _) in SOURCES.items():
        path = job / 'kit' / 'Data_SiteIQ' / (sheet + '.xlsx')
        try:
            stamp = _stamp(stamps[reason], reason)
        except (ValueError, TypeError, KeyError):
            continue
        sources[reason] = stamp, None
        try:
            status = path.stat()
            keys = _eligible_keys(path, (status.st_ino, status.st_mtime_ns, status.st_size), reason, stamp)
            current = path.stat()
            if keys is None or (current.st_ino, current.st_mtime_ns, current.st_size) != (
                    status.st_ino, status.st_mtime_ns, status.st_size):
                continue
        except (OSError, ValueError, TypeError, KeyError, BadZipFile, IndexError, StopIteration):
            continue
        # Stocktake's display status may fold Failed Baseplan into Available for Hire.
        # The raw export above retains the exact SiteIQ status.
        eligible = {row['key'].strip().casefold(): row['key'] for row in rows
                    if row['kind'] == kind and row['key'].strip().casefold() in keys and
                    (type(row.get('expected')) is int and row['expected'] == 0 if reason == 'zero_available'
                     else (row.get('status') or '').casefold() in {'available for hire', 'failed baseplan'})}
        sources[reason] = stamp, eligible
    return sources


def reconcile(conn, sources, preview):
    rows, captured = [], {}
    for reason, (stamp, names) in sources.items():
        selected = _approval(conn, reason, stamp, set(names) if names is not None else None, preview)
        if selected:
            approved_asat, total, active = selected
            captured[reason] = {'captured': total, 'source_asat': approved_asat, 'eligible': len(active)}
            rows.extend({'kind': SOURCES[reason][0], 'item_id': names[key], 'reason': reason,
                         'approved_on': APPROVED_ON, 'source_asat': approved_asat} for key in sorted(active))
    return rows, captured


def summary(completions, captured, stocktake, manual):
    """Physical observations retain their own outcome and take priority over administrative completion."""
    latest = {}
    def observe(kind, key, when, actual, expected):
        identity = kind, str(key).casefold()
        if str(when) >= latest.get(identity, ('', None))[0]:
            latest[identity] = str(when), actual != expected if actual is not None and expected is not None else None

    for row in stocktake.get('rows', ()):
        for event in row.get('checks', ()):
            if event.get('round') == 1:
                observe(row['kind'], row['key'], event.get('sighted'), event.get('quantity'), row.get('expected'))
    rounds = stocktake.get('rounds') or []
    close = rounds[1] if len(rounds) > 1 else {}
    carry = bool(rounds and rounds[0].get('carry_forward', {}).get('status') == 'accepted')
    for entry in manual:
        day = entry['counted_at'][:10]
        if entry['round'] == 'closeout' or (
            entry['round'] == 'routine' and carry and
            close.get('evidence_start', close.get('start', '')) <= day < close.get('evidence_end', close.get('end', ''))):
            observe(entry['kind'], entry['item_id'], entry['counted_at'], entry['quantity'], entry['expected_quantity'])
    result = {reason: dict(stats, approved_new=0, already_counted=0, physical_variance=0)
              for reason, stats in captured.items()}
    for item in completions:
        stats = result[item['reason']]
        observation = latest.get((item['kind'], item['item_id'].casefold()))
        if observation:
            stats['already_counted'] += 1
            stats['physical_variance'] += int(observation[1] is True)
        else:
            stats['approved_new'] += 1
    return result
