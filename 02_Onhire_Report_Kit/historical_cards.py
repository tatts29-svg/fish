"""Historical MMG counter activity and current rates on comparable 05:00 AEST days."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal

DAY = timedelta(days=1)
START = timedelta(hours=5)
HALF_HOUR = timedelta(minutes=30)
SECOND = timedelta(seconds=1)

# The original MMG reference files predate dated manifests. These aggregate
# counters were reconciled, hour by hour, against the three source workbooks.
# Publish their provenance only when ALL 72 hourly source averages match.
VERIFIED_COUNTS = {
    'issue': (75,48,45,54,19,55,360,169,173,100,96,77,99,66,56,73,43,94,347,210,143,79,102,121),
    'return': (102,98,40,112,447,266,19,37,45,58,38,40,65,80,47,55,299,369,97,47,53,25,25,43),
    'sale': (34,23,44,42,26,39,321,140,102,62,46,90,83,54,46,58,31,124,291,119,68,33,49,58),
}
# Each legacy range sample must match its actual dated daily totals; the
# month label alone cannot identify a source window.
VERIFIED_DAILY = {
    'tools': {
        'Oct 2025': ('2025-10-15', [48,153,106]),
        'Feb 2026': ('2026-02-25', [53,109,134,137,139,110,4]),
        'Jul 2026': ('2026-07-09', [22,165,220,211,178,192,203,164,115,141,100]),
    },
    'cons': {
        'Jun 2023': ('2023-06-28', [21,165,99,207,256,197]),
        'Oct 2025': ('2025-10-15', [84,239,149]),
        'Feb 2026': ('2026-02-25', [72,112,100,122,163,126,6]),
        'Jul 2026': ('2026-07-09', [70,229,248,269,194,226,247,194,190,100,121,11]),
    },
}


def date_at(when):
    return (when - START).date()


def start_at(day):
    return datetime.combine(day, time(5))


def whole_dates(low, through):
    """First and last whole reporting dates inside inclusive, second-precision export bounds."""
    first = date_at(low)
    if start_at(first) < low:
        first += DAY
    return first, date_at(through + SECOND) - DAY


def period(label, first, last):
    return {'shutdown': label, 'whole_days': (last - first).days + 1,
            'first_operating_day': first.isoformat(), 'last_operating_day': last.isoformat()}


def clock_manifest(periods, counts):
    return {'clock_periods': periods, 'clock_denominator_days': sum(p['whole_days'] for p in periods),
            'clock_shuts': len(periods), 'historical_counts': {
                'issues': counts['issue'], 'returns': counts['return'], 'consumable_issues': counts['sale'],
                'total': sum(counts.values())}}


def clock_scope(ops):
    if ops.get('clock_scope'):
        return ops['clock_scope']
    periods = []
    for label, (raw, daily) in VERIFIED_DAILY['tools'].items():
        first = date.fromisoformat(raw)
        periods.append(period(label, first, first + (len(daily) - 1) * DAY))
    days = sum(p['whole_days'] for p in periods)
    values = {key: [round(n / days, 2) for n in counts] for key, counts in VERIFIED_COUNTS.items()}
    if ops.get('hours') == values:
        return clock_manifest(periods, {key: sum(v) for key, v in VERIFIED_COUNTS.items()})
    return {'clock_periods': [], 'clock_shuts': None, 'clock_denominator_days': None, 'historical_counts': {}}


def range_sources(rows, kind):
    sources = []
    for row in rows:
        source = {'shutdown': row['label'], 'whole_days': row['days'], 'per_day': row['per_day']}
        first, last = row.get('first_operating_day'), row.get('last_operating_day')
        if not first or not last:
            raw, daily = VERIFIED_DAILY[kind].get(source['shutdown'], (None, []))
            if raw and row.get('daily') == daily and source['whole_days'] == len(daily):
                first = raw
                last = (date.fromisoformat(raw) + (len(daily) - 1) * DAY).isoformat()
        if first and last:
            source.update(first_operating_day=first, last_operating_day=last)
        sources.append(source)
    return sources


def band(values):
    if not values:
        return []
    return [{'name': 'Quietest shut', 'n': round(min(values))},
            {'name': 'Typical shut', 'n': round(sum(values) / len(values))},
            {'name': 'Busiest shut', 'n': round(max(values))}]


def full_slot(slot, field, low, high):
    # Rounded display minutes cannot prove a complete interval. Use the source
    # bounds, including a partial last slot and any gaps between covered spans.
    cursor = low
    for span in slot.get(field, []):
        left, right = datetime.fromisoformat(span['start']), datetime.fromisoformat(span['end'])
        if left > cursor:
            break
        cursor = max(cursor, right)
        if cursor >= high:
            return True
    return False


def current_rate(movements, kind, minimum, opening):
    tools = kind == 'tools'
    value = 'issued' if tools else 'consumable_units'
    total_key = 'issues' if tools else 'units'
    coverage = 'covered_intervals' if tools else 'consumable_covered_intervals'
    cutoff = movements.get('as_at' if tools else 'consumable_as_at')
    result = {'days': 0, 'min_days': minimum, 'daily': [], total_key: None, 'per_day': None,
              'first_operating_day': None, 'last_operating_day': None, 'status': 'unavailable', 'gap_days': []}
    if not cutoff:
        return result
    as_at = datetime.fromisoformat(cutoff)
    slots = defaultdict(set)
    totals = defaultdict(Decimal)
    for shift in movements.get('shifts', []):
        for slot in shift['bins']:
            start = datetime.fromisoformat(slot['start'])
            end = start + HALF_HOUR
            day = date_at(start)
            if start > as_at or (opening and day < opening):
                continue
            quantity = slot.get(value)
            if quantity is None:
                continue
            totals[day] += Decimal(str(quantity))
            if end <= as_at + SECOND and full_slot(slot, coverage, start, end):
                slots[day].add(start)

    active = [day for day, amount in totals.items() if amount > 0]
    if not active:
        result['status'] = 'awaiting_activity' if slots else 'unavailable'
        return result
    # Historical samples begin at the first positive tool issue or consumable
    # draw and end no later than the last active day. Zero days inside count.
    first = min(active)
    last = min(max(active), date_at(as_at + SECOND) - DAY)
    # Sample only complete days after the first activity. Initial and trailing
    # partial days are outside that dated sample. A hole between included dates
    # would change its denominator and prevents a like-for-like comparison.
    day = first
    included = []
    missing = []
    while day <= last:
        if len(slots[day]) == 48:
            included.append(day)
        else:
            missing.append(day)
        day += DAY
    if included:
        result['gap_days'] = [d.isoformat() for d in missing if included[0] < d < included[-1]]
        daily = [float(totals[day]) for day in included]
        result.update(days=len(included), daily=daily,
                      first_operating_day=included[0].isoformat(), last_operating_day=included[-1].isoformat())
        result[total_key] = float(sum(totals[day] for day in included))
    if result['gap_days'] or (tools and movements.get('excluded')):
        result['status'] = 'incomplete_coverage'
    elif len(included) < minimum:
        result['status'] = 'building'
    else:
        result['status'] = 'eligible'
        result['per_day'] = round(result[total_key] / len(included), 1)
    return result


def build(ops, history, movements, *, opening=None, sales_as_at=None):
    if not ops and not history:
        return None
    ops, history, movements = ops or {}, history or {}, movements or {}
    data = {k: ops[k] for k in ('hours', 'busiest', 'quietest', 'busiest_n', 'quietest_n', 'per_day', 'shift') if k in ops}
    minimum = history.get('min_days', 3)
    sources = {kind: range_sources(history.get(kind, []), kind) for kind in ('tools', 'cons')}
    # A supplied dated reference can include the ongoing job. It must stay
    # separate from historical min/mean/max even after reaching eligibility.
    if opening:
        sources = {kind: [r for r in rows if not r.get('last_operating_day') or r['last_operating_day'] < opening.isoformat()]
                   for kind, rows in sources.items()}
    data['range_sources'] = sources
    data['ranges'] = {kind: band([r['per_day'] for r in rows]) for kind, rows in sources.items()}
    data['scope'] = {**clock_scope(ops), 'min_days_per_shutdown': minimum,
                     'ranges_tools_days': sum(r['whole_days'] for r in sources['tools']),
                     'ranges_cons_days': sum(r['whole_days'] for r in sources['cons']),
                     'historical_reporting_day': '05:00–04:59 AEST',
                     'shift_boundary': '06:00–17:59 day, 18:00–05:59 night AEST',
                     'hours_method': 'Average transactions per clock hour across whole operating days.',
                     'bands_method': 'Typical is the equal-weight mean of the eligible shutdowns’ daily rates.',
                     'tools_range_unit': 'tool issues per operating day', 'cons_range_unit': 'gross consumable units per operating day'}
    data['current_comparison'] = {kind: current_rate(movements, kind, minimum, opening) for kind in ('tools', 'cons')}
    data['current_comparison'].update(through_transactions=movements.get('as_at'), through_sales=sales_as_at)
    return data


# Verified 05:00 operating-day counts from the February and July SiteIQ
# transaction ledgers. Together with the original three October days they
# reproduce all 72 published hourly values and every daily and shift average.
# Keeping integer numerators lets an archive replace October without trying
# to subtract from rounded published rates.
_RETAINED_HOURS = {
    'issue': (68,44,40,45,14,47,335,157,160,96,94,59,77,51,52,66,33,90,284,179,131,68,96,111),
    'return': (93,92,32,90,429,247,19,37,40,57,37,38,58,78,43,53,289,336,93,43,52,24,22,41),
    'sale': (31,21,44,36,21,34,277,115,93,59,41,74,62,48,37,47,23,105,245,100,63,26,46,53),
}
_RETAINED_TALLIES = {'people': 1107, 'companies': 210, 'day_people': 736, 'night_people': 595,
                     'day_units': 1697, 'night_units': 1092}


def _updated_clock(ops, october, periods):
    hours = {key: [a + b for a, b in zip(values, october['hours'][key])]
             for key, values in _RETAINED_HOURS.items()}
    tallies = {key: value + october['tallies'][key] for key, value in _RETAINED_TALLIES.items()}
    scope = clock_manifest(periods, {key: sum(values) for key, values in hours.items()})
    days = scope['clock_denominator_days']
    rates = lambda totals: {k: round(n / days, 1) for k, n in totals.items()}
    shifts = {}
    for shift, indices in (('day', range(6, 18)), ('night', (*range(6), *range(18, 24)))):
        counts = {kind: sum(hours[source][h] for h in indices)
                  for kind, source in (('issues', 'issue'), ('returns', 'return'), ('sales', 'sale'))}
        counts.update(tx=sum(counts.values()), units=tallies[shift + '_units'], people=tallies[shift + '_people'])
        shifts[shift] = counts
    totals = {key: shifts['day'][key] + shifts['night'][key] for key in shifts['day']}
    totals.update(people=tallies['people'], companies=tallies['companies'])
    by_hour = [sum(series[h] for series in hours.values()) for h in range(24)]
    return {**ops, 'clock_scope': scope,
            'hours': {k: [round(n / days, 2) for n in values] for k, values in hours.items()},
            'busiest': by_hour.index(max(by_hour)), 'quietest': by_hour.index(min(by_hour)),
            'busiest_n': round(max(by_hour) / days, 1), 'quietest_n': round(min(by_hour) / days, 1),
            'per_day': rates(totals), 'shift': {key: rates(values) for key, values in shifts.items()}}


def reconciled_inputs(ops, history, archive):
    """Replace only the identified short October reference with its measured archive."""
    october = next((entry.get('counter_period') for entry in archive or ()
                    if entry.get('label') == 'Oct 2025' and
                    str(entry.get('schedule', '')).strip().casefold() == 'september shutdown 2025' and
                    entry.get('start') == '2025-10-15T05:00:00' and
                    entry.get('end') == '2025-10-22T04:59:59'), None)
    if not october or (october['first'], october['last']) != ('2025-10-15', '2025-10-21'):
        return ops, history
    if ops:
        legacy_scope = clock_scope({'hours': ops.get('hours')})
        if legacy_scope['clock_shuts'] == 3 and ops.get('clock_scope', legacy_scope) == legacy_scope:
            periods = [period('Oct 2025', date.fromisoformat(october['first']), date.fromisoformat(october['last'])),
                       *legacy_scope['clock_periods'][1:]]
            ops = _updated_clock(ops, october, periods)
    if history:
        history = dict(history)
        for kind in ('tools', 'cons'):
            rows = []
            for row in history.get(kind, []):
                old = VERIFIED_DAILY[kind]['Oct 2025'][1]
                if (row.get('label') == 'Oct 2025' and row.get('days') == len(old) and row.get('daily') == old and
                        row.get('per_day') == round(sum(old) / len(old), 1) and
                        row.get('first_operating_day', '2025-10-15') == '2025-10-15' and
                        row.get('last_operating_day', '2025-10-17') == '2025-10-17'):
                    daily = october[kind]
                    row = {**row, 'days': len(daily), 'daily': daily, 'per_day': round(sum(daily) / len(daily), 1),
                           'first_operating_day': october['first'], 'last_operating_day': october['last']}
                rows.append(row)
            if kind in history:
                history[kind] = rows
    return ops, history
