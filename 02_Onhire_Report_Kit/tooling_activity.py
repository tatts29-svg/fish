"""Owner-specific rental stock counts and time-weighted operating-day observations."""
from collections import defaultdict
from datetime import datetime, time, timedelta


def stock_counts(assets, usage_known):
    return {'fleet': len(assets), 'on': sum(a['on'] for a in assets),
            'available': sum(a['status'].casefold() == 'available for hire' for a in assets),
            'other': sum(a['status'].casefold() not in ('on hire', 'available for hire') for a in assets),
            'used': sum(a['used'] is True for a in assets) if usage_known else None}


def stock_summary(assets, usage_known):
    owners = defaultdict(list)
    for asset in assets:
        owners[asset['owner'] or 'Owner unrecorded'].append(asset)
    return {'total': stock_counts(assets, usage_known),
            'owners': {owner: stock_counts(rows, usage_known) for owner, rows in owners.items()}}


def assign(series, scope, measure):
    variant, owner = scope
    if variant and owner:
        series['variant_owners'].setdefault(variant, {})[owner] = measure
    elif variant:
        series['variants'][variant] = measure
    elif owner:
        series['owners'][owner] = measure
    else:
        series['total'] = measure


def daily_observations(start, end, durations, issues, interval_measure, zero_supported):
    # Aggregate on the server; staff charts contain no item IDs or hirer details.
    # Durations have already been clipped to source bounds. An issue belongs
    # only to its actual start day; its hire can occupy several reporting days.
    days = []
    day = (start - timedelta(hours=6)).date()
    while datetime.combine(day, time(6)) < end:
        boundary = datetime.combine(day, time(6))
        low, high = max(start, boundary), min(end, boundary + timedelta(days=1))
        seconds = (high-low).total_seconds()
        row = {'day': day.isoformat(), 'start': low.isoformat(), 'end': high.isoformat(),
               'hours': round(seconds / 3600, 5), 'total': None, 'owners': {}, 'variants': {}, 'variant_owners': {}}
        for scope in durations.keys() | issues.keys():
            by_asset = {}
            for item, spans in durations.get(scope, {}).items():
                clipped = [(max(low, a), min(high, b)) for a, b in spans if a < high and b > low]
                if clipped:
                    by_asset[item] = clipped
            issue_count = sum(count for at, count in issues.get(scope, {}).items() if low <= at < high)
            if by_asset or issue_count:
                variant, owner = scope
                scope_type = ('variant_owners' if owner else 'variants') if variant else ('owners' if owner else 'total')
                if by_asset or zero_supported[scope_type]:
                    metrics = interval_measure(by_asset, seconds, detailed=True)
                else:
                    # An issue with no measurable interval has a valid start
                    # clock; an unknown duration must not become a zero-hour hire.
                    metrics = {'average': None, 'peak': None, 'asset_hours': None, 'used': None}
                metrics['issues'] = issue_count
                assign(row, scope, metrics)
        if row['total'] is None and zero_supported['total']:
            row['total'] = {'average': 0, 'peak': 0, 'asset_hours': 0, 'issues': 0, 'used': 0}
        days.append(row)
        day += timedelta(days=1)
    return days


def build(variants, as_at, usage_known, current):
    assets = [a for g in variants for a in g['assets']]
    summary = stock_summary(assets, usage_known)
    interval = {k: current[k] for k in ('start', 'end', 'quality', 'reason', 'excluded_rows')}
    interval.update(current.pop('activity', {'days': [], 'zero_supported': {}}))
    return {'as_at': as_at.isoformat(), **summary, 'interval': interval,
            'variants': {g['history_key']: stock_summary(g['assets'], usage_known) for g in variants}}
