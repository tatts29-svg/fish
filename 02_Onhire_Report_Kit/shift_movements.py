"""Store-wide rental movements and consumable issues for day and night shifts, in Queensland local time."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from consumable_usage import number
from qr_facts import event_key, rental_transactions, text
from utilisation import stamp


HALF_HOUR = timedelta(minutes=30)
SHIFT = timedelta(hours=12)
SECOND = timedelta(seconds=1)
REQUIRED = {'TRANSACTION_ID', 'SKU/ITEM_NUMBER', 'PRODUCT_CATEGORY', 'QUANTITY',
            'TRAN_START_DATE', 'TRAN_START_TIME', 'TRAN_END_DATE', 'TRAN_END_TIME'}


def iso(value):
    return value.isoformat(timespec='seconds') if value else ''


def intervals(windows):
    """Combine touching or overlapping half-open intervals."""
    combined = []
    for a, b in sorted(windows, key=lambda pair: (pair[0], pair[1])):
        if b <= a:
            continue
        if combined and combined[-1][1] >= a:
            combined[-1] = (combined[-1][0], max(combined[-1][1], b))
        else:
            combined.append((a, b))
    return combined


def uncovered(windows, low, high):
    """Keep the parts of observed intervals outside a replacement or disputed period."""
    return intervals(part for a, b in windows for part in [(a, min(b, low)), (max(a, high), b)])


def uncertain_window(day, when):
    if when:
        start = when.replace(minute=30 * (when.minute // 30), second=0, microsecond=0)
        return iso(start), iso(start + HALF_HOUR)
    midnight = stamp(day, time())
    return (iso(midnight), iso(midnight + timedelta(days=1))) if midnight else ('', '')


def read_consumables(rows, pulled):
    # A receipt can appear on multiple tabs. Count its Consumable category once
    # and sum one quantity per SKU. Exact duplicates add neither units nor issues.
    observed = defaultdict(set)
    seen, voided = set(), set()
    disputed = defaultdict(set)
    unknowns = set()
    unkeyed = 0
    for row in rows:
        day = row.get('TRAN_START_DATE')
        when = stamp(day, row.get('TRAN_START_TIME'))
        if when and when > pulled:
            continue
        transaction = text(row.get('TRANSACTION_ID'))
        receipt = event_key(transaction, 'Consumable') if transaction else ''
        status = text(row.get('TRANSACTION_STATUS')).casefold()
        if status in {'void', 'voided', 'cancelled', 'canceled', 'deleted', 'reversed'}:
            if receipt:
                voided.add(receipt)
            continue
        if text(row.get('TRANSACTION_TYPE')).casefold() in {'return', 'credit', 'refund', 'reversal'}:
            continue
        try:
            quantity = Decimal(text(row.get('QUANTITY')))
        except InvalidOperation:
            quantity = Decimal('NaN')
        if quantity.is_finite() and quantity <= 0:
            continue
        sku = text(row.get('SKU/ITEM_NUMBER'))
        if not receipt or not sku:
            unkeyed += 1
            unknowns.add(uncertain_window(day, when))
            continue
        key = (receipt, event_key('SKU', sku))
        seen.add(key)
        if not when or not quantity.is_finite():
            disputed[key].add(uncertain_window(day, when))
        else:
            observed[key].add((when, quantity))
    facts = defaultdict(dict)
    for key, values in observed.items():
        receipt, line = key
        if receipt in voided:
            continue
        if key in disputed or len(values) != 1:
            disputed[key].update(uncertain_window(when.date(), when) for when, _ in values)
        else:
            when, quantity = next(iter(values))
            facts[receipt][line] = [iso(when), number(quantity)]
    unresolved = [affected for (receipt, _), affected in disputed.items() if receipt not in voided]
    for affected in unresolved:
        unknowns.update(affected)
    return facts, seen, voided, unkeyed + len(unresolved), unknowns


def read_movements(rows, pulled):
    # SiteIQ's no-charge and customer-equipment tabs can repeat the same hire.
    facts = {}
    disputed = set()
    skipped = 0
    consumables = []
    for row in rows:
        category = text(row.get('PRODUCT_CATEGORY')).casefold()
        if category == 'consumable':
            consumables.append(row)
        if category != 'rental':
            continue
        transaction, asset = text(row.get('TRANSACTION_ID')), text(row.get('SKU/ITEM_NUMBER'))
        if not transaction or not asset:
            skipped += 1
            continue
        key = event_key(transaction, asset)
        try:
            quantity = Decimal(text(row.get('QUANTITY')))
        except InvalidOperation:
            quantity = Decimal('NaN')
        if not quantity.is_finite() or quantity <= 0 or quantity != quantity.to_integral_value():
            disputed.add(key)
            continue
        issued = stamp(row.get('TRAN_START_DATE'), row.get('TRAN_START_TIME'))
        returned = stamp(row.get('TRAN_END_DATE'), row.get('TRAN_END_TIME'))
        if issued and returned and returned < issued:
            disputed.add(key)
            continue
        if not issued and not returned:
            disputed.add(key)
            continue
        # An incomplete clock cannot support that endpoint. The opposite,
        # independently timestamped movement is still useful.
        fact = [iso(issued), iso(returned), int(quantity)]
        if key in facts and facts[key] != fact:
            disputed.add(key)
        facts[key] = fact
    for key in disputed:
        facts.pop(key, None)
    return facts, disputed, skipped + len(disputed), read_consumables(consumables, pulled)


def snapshot(path, reference, schedule, prior=None):
    history = prior if (prior and prior.get('version') == 1 and prior.get('schedule') == schedule) else {}
    previous = history.get('rentals', {})
    windows = history.get('windows', [])
    pulled = reference.get('requested')
    period = reference.get('period')
    reason = ''
    if not path or not pulled or not period or reference.get('schedule') != schedule:
        reason = 'A dated Transactions export for this MMG shutdown is unavailable.'
    elif reference.get('scoped'):
        reason = 'The latest Transactions export has a customer, contractor, hirer or store filter.'
    elif history and iso(pulled) < history['as_at']:
        reason = 'The latest supplied Transactions file predates the saved movement coverage.'
    else:
        low, high = iso(period[0]), iso(min(period[1], pulled) + SECOND)
        if high <= low:
            reason = 'The Transactions export window has no elapsed time.'
        else:
            try:
                source_tabs = set()
                rows = rental_transactions(path, required=REQUIRED, source_tabs=source_tabs)
                facts, disputed, excluded, consumables = read_movements(rows, pulled)
            except ValueError as exc:
                reason = str(exc)
            else:
                # Replace data inside the refreshed reporting window. Keep
                # unrelated earlier windows. A corrected key supersedes its old
                # endpoints, even when the corrected movement changes shift.
                merged = {}
                for key, (issued, returned, count) in previous.items():
                    if key in facts or key in disputed:
                        continue
                    # This export selects by hire start. An older hire may
                    # return within the refreshed period without being selected.
                    if not (issued and low <= issued < high):
                        merged[key] = [issued, returned, count]
                for key, (issued, returned, count) in facts.items():
                    # The range selects hires. A hire may have a real timed
                    # return outside that range by the pull. Keep the point
                    # without turning neighbouring unobserved bins into zeros.
                    kept = [s if s and s <= iso(pulled) else '' for s in (issued, returned)]
                    if any(kept):
                        merged[key] = [*kept, count]
                draws, seen, voided, unresolved, gaps = consumables
                # The customer-only tab overlaps these ledgers but cannot certify
                # the full charged and no-charge population by itself.
                complete = {'TRANSACTION_CHARGES', 'TRANSACTION_WITHOUT_CHARGES'} <= source_tabs
                # Refresh only SKU lines selected by issue date. Several lines
                # on the same receipt can be scanned at different clocks, and
                # a later narrow extract can only replace its own interval.
                kept_draws = defaultdict(dict)
                for receipt, lines in history.get('consumable_lines', {}).items():
                    if receipt in voided:
                        continue
                    for line, fact in lines.items():
                        if (receipt, line) not in seen and (not complete or not low <= fact[0] < high):
                            kept_draws[receipt][line] = fact
                for receipt, lines in draws.items():
                    kept_draws[receipt].update(lines)
                # Pre-upgrade rental archives establish no consumables coverage.
                # Unresolved receipts leave the affected half hour unmeasured.
                # With a date only, withhold that date; with neither, the pull.
                latest_window = [(low, high)] if complete else []
                for a, b in gaps:
                    latest_window = uncovered(latest_window, a or low, b or high)
                draw_windows = uncovered(history.get('consumable_windows', []), low, high)
                draw_windows.extend(latest_window)
                return {'version': 1, 'schedule': schedule, 'as_at': iso(pulled),
                        'windows': intervals([*windows, (low, high)]), 'rentals': merged,
                        'excluded': excluded, 'consumable_lines': dict(kept_draws),
                        'consumable_as_at': iso(pulled), 'consumable_windows': intervals(draw_windows),
                        'consumable_excluded': unresolved, 'consumable_partial_source': not complete}, ''
    return history, reason


def _coverage(start, end, windows):
    spans = [(max(a, start), min(b, end)) for a, b in windows if a < end and b > start]
    return {'covered_start': iso(spans[0][0]) if spans else '', 'covered_end': iso(spans[-1][1]) if spans else '',
            'covered_minutes': round(sum((b-a).total_seconds() for a, b in spans)/60, 3),
            'covered_intervals': [{'start': iso(a), 'end': iso(b)} for a, b in spans]}


def report(history, arrival, departure, as_of, reason=''):
    result = {'as_at': history.get('as_at', ''), 'report_at': iso(as_of), 'start':'', 'end':'', 'reason': reason,
              'excluded': history.get('excluded', 0), 'shifts': [],
              'consumable_as_at': history.get('consumable_as_at', ''),
              'consumable_excluded': history.get('consumable_excluded', 0),
              'consumable_partial_source': history.get('consumable_partial_source', False)}
    if not history or not arrival or not as_of:
        return result
    first_date = date.fromisoformat(arrival)
    last_date = min(date.fromisoformat(departure) if departure else as_of.date(),
                    (as_of - timedelta(hours=6)).date())
    lo = datetime.combine(first_date, time())
    hi = min(as_of + SECOND, datetime.combine(last_date + timedelta(days=1), time(6)))
    windows = intervals((max(lo, datetime.fromisoformat(a)), min(hi, datetime.fromisoformat(b)))
                        for a, b in history['windows'])
    if not windows:
        result['reason'] = reason or 'No rental movement coverage overlaps the shutdown dates.'
        return result
    result.update(start=iso(windows[0][0]), end=iso(windows[-1][1]))
    draw_windows = intervals((max(lo, datetime.fromisoformat(a)), min(hi, datetime.fromisoformat(b)))
                             for a, b in history.get('consumable_windows', []))
    fields = ('issued', 'returned', 'consumable_issues', 'consumable_units')
    at_shift = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))

    def add_movement(raw, field, count):
        if not raw:
            return
        when = datetime.fromisoformat(raw)
        if lo <= when < hi:
            key = ((when - timedelta(hours=6)).date(), 'Day' if 6 <= when.hour < 18 else 'Night')
            at_shift[key][when][field] += count

    for issued, returned, count in history['rentals'].values():
        add_movement(issued, 'issued', count)
        add_movement(returned, 'returned', count)
    for lines in history.get('consumable_lines', {}).values():
        if lines:
            first_issue = min(at for at, _ in lines.values())
            add_movement(first_issue, 'consumable_issues', 1)
            for issued, count in lines.values():
                add_movement(issued, 'consumable_units', Decimal(str(count)))
    # Include an arrival-morning movement on the preceding night shift if the
    # source covers it, keeping midnight on the shift that actually started it.
    day = min([first_date, (windows[0][0]-timedelta(hours=6)).date(),
               *(shift_date for shift_date, _ in at_shift)])
    while day <= last_date:
        for shift, hour in [('Day', 6), ('Night', 18)]:
            start = datetime.combine(day, time(hour))
            end = start + SHIFT
            if end <= lo:
                continue
            coverage = _coverage(start, end, windows)
            draw_coverage = _coverage(start, end, draw_windows)
            events = sorted(at_shift[day, shift].items())
            bins = []
            for idx in range(24):
                clock = start + HALF_HOUR * idx
                part = _coverage(clock, clock + HALF_HOUR, windows)
                draw_part = _coverage(clock, clock + HALF_HOUR, draw_windows)
                empty = 0 if part['covered_start'] else None
                draw_empty = 0 if draw_part['covered_start'] else None
                bins.append({'start': iso(clock), 'end': iso(clock + HALF_HOUR), **part,
                             'issued': empty, 'returned': empty,
                             'consumable_issues': draw_empty, 'consumable_units': draw_empty,
                             'consumable_covered_intervals': draw_part['covered_intervals'],
                             'consumable_covered_minutes': draw_part['covered_minutes']})
            recorded = []
            endpoints = {field: [] for field in fields}
            for at, counts in events:
                bucket = bins[(at - start) // HALF_HOUR]
                for field, count in counts.items():
                    bucket[field] = (bucket[field] or 0) + count
                    endpoints[field].append(at)
                known_draw = any(a <= at < b for a, b in draw_windows)
                observation = {'at': iso(at), 'issued': counts['issued'], 'returned': counts['returned']}
                for field in ('consumable_issues', 'consumable_units'):
                    observation[field] = number(Decimal(counts[field])) if known_draw or counts[field] else None
                recorded.append(observation)
            entry = {'day': day.isoformat(), 'shift': shift, 'start': iso(start), 'end': iso(end),
                     **coverage, 'first': iso(events[0][0]) if events else '',
                     'last': iso(events[-1][0]) if events else '', 'bins': bins, 'events': recorded,
                     'consumable_covered_intervals': draw_coverage['covered_intervals'],
                     'consumable_covered_minutes': draw_coverage['covered_minutes']}
            for field, times in endpoints.items():
                observed = draw_coverage if field.startswith('consumable_') else coverage
                total = sum((b[field] or 0) for b in bins)
                entry[field] = number(Decimal(total)) if observed['covered_start'] or times else None
                entry['first_' + field] = iso(times[0]) if times else ''
                entry['last_' + field] = iso(times[-1]) if times else ''
            for bucket in bins:
                if bucket['consumable_units'] is not None:
                    bucket['consumable_units'] = number(Decimal(bucket['consumable_units']))
            result['shifts'].append(entry)
        day += timedelta(days=1)
    return result
