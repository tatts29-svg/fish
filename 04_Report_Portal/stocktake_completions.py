"""MMG closeout completion rules evaluated against the current stock exports."""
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
    if eligible is None:
        return None
    prior = (conn.execute('SELECT last_source_asat,active_keys FROM closeout_approvals WHERE schedule=? AND reason=?',
                          (MMG_SCHEDULE, reason)).fetchone() if conn is not None else None)
    if prior and stamp < prior['last_source_asat']:
        return None
    if not preview:
        keys = json.dumps(sorted(eligible))
        if prior is None:
            conn.execute('INSERT INTO closeout_approvals VALUES (?, ?, ?, ?, ?, ?, ?)',
                         (MMG_SCHEDULE, reason, APPROVED_ON, stamp, keys, stamp, keys))
        elif (stamp, keys) != (prior['last_source_asat'], prior['active_keys']):
            # Keep the first approval for audit. Eligibility follows the current
            # verified workbook, including newly eligible and requalifying items.
            conn.execute('UPDATE closeout_approvals SET last_source_asat=?, active_keys=? WHERE schedule=? AND reason=?',
                         (stamp, keys, MMG_SCHEDULE, reason))
    return stamp, len(eligible), eligible


def eligible_sources(rows, stamps, job):
    """Match each published inventory to its own verified stock export."""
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
                    (reason != 'zero_available' or (type(row.get('expected')) is int and row['expected'] == 0))}
        sources[reason] = stamp, eligible
    return sources


def reconcile(conn, sources, preview):
    rows, captured = [], {}
    for reason, (stamp, names) in sources.items():
        selected = _approval(conn, reason, stamp, set(names) if names is not None else None, preview)
        if selected:
            approved_asat, total, active = selected
            captured[reason] = {'captured': total, 'source_asat': approved_asat, 'eligible': len(active)}
            kind = 'tool' if reason == 'returned_on_30_nov' else SOURCES[reason][0]
            rows.extend({'kind': kind, 'item_id': names[key], 'reason': reason,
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
    completed = set()
    for item in completions:
        stats = result[item['reason']]
        key = item['kind'], item['item_id'].casefold()
        observation = latest.get(key)
        if observation:
            stats['already_counted'] += 1
            stats['physical_variance'] += int(observation[1] is True)
        elif key in completed:
            stats['already_completed_by_other_rule'] = stats.get('already_completed_by_other_rule', 0) + 1
        else:
            stats['approved_new'] += 1
        completed.add(key)
    return result


@lru_cache(maxsize=2)
def _transaction_returns(qr_path, qr_revision, workbook, workbook_revision, source_stamp):
    """Read reconciled return receipts, bootstrapping pre-upgrade reports from the matching export."""
    from qr_facts import rental_transactions
    from stocktake_return_evidence import DAY, archive, local_stamp, record
    from upload_policy import MMG_PROJECT
    from variant_history import requested_time

    def verified_items(receipts):
        items = set()
        for item, start, end in receipts.values():
            at = local_stamp(end)
            if (not item or at is None or at.date() != DAY or at > local_stamp(source_stamp)
                    or start and (local_stamp(start) is None or start[:10] > end[:10]
                                  or len(start) > 10 and len(end) > 10 and start > end)):
                raise ValueError('Invalid rental return receipt')
            items.add(item.strip().casefold())
        return items

    facts = {}
    if qr_revision:
        try:
            facts = json.loads(qr_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            facts = {}
        if (not isinstance(facts, dict) or facts.get('project') != MMG_PROJECT or facts.get('schedule') != MMG_SCHEDULE or
                (facts.get('transactions_asat') or '')[:16] != source_stamp[:16]):
            facts = {}
    receipts = facts.get('stocktake_return_receipts')
    if isinstance(receipts, dict) and local_stamp(receipts.get('as_at')) == local_stamp(source_stamp):
        try:
            return verified_items(receipts['receipts'])
        except (KeyError, ValueError, TypeError, AttributeError):
            pass
    # Handle pre-upgrade packages with positive, timed rental evidence. The
    # dashboard publisher matched this QR file to the report's project and pull.
    facts.pop('stocktake_return_receipts', None)
    observed, conflicts = {}, set()
    reference = {'requested': local_stamp(source_stamp)}
    matching = False
    if workbook_revision:
        check_workbook(workbook)
        book = load_workbook(workbook, read_only=True, data_only=True, keep_links=False)
        try:
            ws = book['REFERENCE_INFO']
            ws.reset_dimensions()
            headers = {str(v or '').strip().casefold() for v in next(ws.values)}
            # Normal SiteIQ Transactions exports can omit PROJECT. In that
            # case bind their exact schedule + pull to the matching published
            # QR project's identity before using any asset IDs.
            matching = (('project' in headers or bool(facts)) and
                        requested_time(book).isoformat(timespec='minutes') == source_stamp[:16])
        finally:
            book.close()
        if matching:
            for row in rental_transactions(workbook, required={'TRANSACTION_ID', 'SKU/ITEM_NUMBER', 'PRODUCT_CATEGORY',
                                                               'QUANTITY', 'TRAN_START_DATE', 'TRAN_END_DATE'}):
                record(observed, conflicts, row)
    prior = facts.get('shift_movement_archive') or {}
    if not matching and not (prior.get('schedule') == MMG_SCHEDULE and local_stamp(prior.get('as_at')) == local_stamp(source_stamp)):
        return None
    return verified_items(archive(observed, conflicts, reference, facts)['receipts'])


def _revision(path):
    try:
        s = path.stat()
        return (s.st_ino, s.st_mtime_ns, s.st_size)
    except FileNotFoundError:
        return None


def returned_tools(stocktake, tx_stamp, job, report):
    from stocktake_return_evidence import DAY, local_stamp

    ids, asats = set(), []
    st_asat = local_stamp(stocktake.get('asat'))
    if st_asat and st_asat.date() >= DAY:
        asats.append(st_asat)
        for event in stocktake.get('sightings', ()):
            if event.get('kind') == 'tool' and str(event.get('action', '')).strip().casefold() == 'return':
                at = local_stamp(event.get('sighted'))
                if at and at.date() == DAY and at <= st_asat:
                    ids.add(str(event['key']).strip().casefold())
    tx = local_stamp(tx_stamp)
    if tx and tx.date() >= DAY:
        qr_path = report.with_name('qr-report-data.json')
        workbook = job / 'kit/Data_SiteIQ/TRANSACTIONS.xlsx'
        try:
            revisions = _revision(qr_path), _revision(workbook)
            tx_ids = _transaction_returns(qr_path, revisions[0], workbook, revisions[1], tx.isoformat())
            if tx_ids is not None and revisions == (_revision(qr_path), _revision(workbook)):
                ids.update(tx_ids)
                asats.append(tx)
        except (OSError, ValueError, TypeError, KeyError, BadZipFile, IndexError, StopIteration):
            pass  # The independent stocktake return sightings are still available.
    if not asats:
        return None
    return max(asats).isoformat(timespec='minutes'), {
        row['key'].strip().casefold(): row['key'] for row in stocktake['rows']
        if row['kind'] == 'tool' and row['key'].strip().casefold() in ids}
