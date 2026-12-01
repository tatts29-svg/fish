"""Shutdown store-use evidence shared by the live QR reports and the signed-in register."""
from collections import defaultdict
from datetime import datetime, timedelta

from onhire_record import AEST, unconfirmed_name


def _instant(day, time):
    return day + ('T' + time if time else '') if day else ''


def _in_window(stamp, start, end):
    if not stamp or not start or not end:
        return False
    if len(stamp) == 10:
        return start <= stamp + 'T00:00:00' and stamp + 'T23:59:59' <= end
    if len(stamp) == 16:
        return start <= stamp + ':00' and stamp + ':59' <= end
    return start <= stamp <= end


def _periods(data):
    if 'transaction_periods' in data:
        return data['transaction_periods']
    if data.get('period_start') and data.get('period_end'):
        return [{'start': data['period_start'], 'end': data['period_end']}]
    return []


def _movement_times(row):
    start = _instant(row['start'], row['start_time'])
    end = _instant(row['end'], row['end_time'])
    if not start or (end and (row['end'] < row['start'] or (
            row['end'] == row['start'] and row['start_time'] and row['end_time'] and end < start))):
        return '', ''
    return start, end


def _by_pull(stamp, pull):
    return not stamp or not pull or stamp[:len(pull)] <= pull


def _normal_holder(r):
    # Only the spaced SiteIQ given-name separator may disappear. A hyphen
    # inside a surname or the raw employer is significant.
    raw = ' '.join((r.get('hirer') or '').casefold().split()).replace(' - ', ' ')
    return (raw, ' '.join((r.get('employer') or '').casefold().split()))


def _record_profiles(records, workers=()):
    # Only present the name explicitly recorded on a current hire. Other
    # scoped facts can disambiguate its profile, never supply a missing name.
    ids_for = defaultdict(set)
    pairs_for_id = defaultdict(set)
    for rows in (records['hires'], records['draws'], records['movements'], workers):
        for row in rows:
            pair = _normal_holder(row)
            if row.get('hirer_id') and all(pair):
                profile = str(row['hirer_id'])
                ids_for[pair].add(profile)
                pairs_for_id[profile].add(pair)
    return ids_for, pairs_for_id


def _named_profile(row, profiles):
    pair = _normal_holder(row)
    name = pair[0]
    if unconfirmed_name(name) or not any(c.isalpha() for c in name) or name == 'store account' or name.endswith(
                ('free issue', 'tool store consumables issue')):
        return None
    ids_for, pairs_for_id = profiles
    ids = {str(row['hirer_id'])} if row.get('hirer_id') else ids_for[pair]
    if len(ids) > 1 or any(len({person for person, _ in pairs_for_id[i]}) > 1 for i in ids):
        return None
    return ('profile', next(iter(ids))) if ids else ('name', *pair)


def observations(data, records, profile, *, dated_sources=False, elapsed_dates=False):
    """Select scoped movements, rental issues and consumable issues/credits through their source pulls."""
    def by_pull(stamp, pull):
        if elapsed_dates and stamp and len(stamp) == 10:
            return bool(pull and stamp < pull[:10])
        return _by_pull(stamp, pull)

    def loan(row):
        return row['item'], profile(row) or _normal_holder(row)

    periods = _periods(data)
    events = []
    open_issues = defaultdict(list)
    for row in records['movements']:
        start, end = _movement_times(row)
        for stamp in (start, end):
            # A dated return on a loan selected by its issue date can fall
            # beyond the export's issue window. It still proves store use if
            # it is explicitly recorded by the transaction pull.
            in_scope = any(_in_window(stamp, p['start'], p['end']) for p in periods)
            if not in_scope and dated_sources and stamp and stamp == end:
                in_scope = any(_in_window(start, p['start'], p['end']) for p in periods)
            if (stamp and (not dated_sources or data.get('transactions_asat')) and
                    by_pull(stamp, data.get('transactions_asat')) and in_scope):
                events.append((profile(row), stamp))
                if stamp == start and not end:
                    open_issues[loan(row)].append(len(events) - 1)

    for row in records['hires']:
        stamp = _instant(row.get('date'), row.get('time'))
        if (dated_sources and not data.get('asat')) or not by_pull(stamp, data.get('asat')):
            continue
        # The inventory snapshot independently proves this issue. Keep it
        # once, including when its transaction lies after a 05:00 export cut.
        matches = []
        for idx in open_issues[loan(row)]:
            observed = events[idx][1]
            precision = min(len(stamp), len(observed), 16)
            if observed[:precision] == stamp[:precision]:
                matches.append(idx)
        if matches:
            if len(matches) == 1 and len(stamp) > len(events[matches[0]][1]):
                events[matches[0]] = profile(row), stamp
            continue
        events.append((profile(row), stamp))

    for row in records['draws']:
        for quantity, date, time in (('quantity','date','time'), ('returned','return_date','return_time')):
            stamp = _instant(row.get(date), row.get(time))
            pull = data.get('sales_asat')
            if dated_sources and not pull and quantity == 'quantity':
                pull = data.get('consumable_issues_asat')
            if row.get(quantity, 0) > 0 and (not dated_sources or pull) and by_pull(stamp, pull):
                events.append((profile(row), stamp))
    return events


def by_subject(facts, records, key_for_row):
    """Count observed 06:00–06:00 operating days and retain the latest AEST minute per subject.

    Date-only entries cannot distinguish the two operating days on a calendar date.
    An absent subject has no positively attributed timed evidence in this selection.
    """
    days = defaultdict(set)
    last = {}
    opening = facts.get("shift_opening_date")
    for subject, stamp in observations(facts, records, key_for_row, dated_sources=True):
        if subject is None or not stamp or len(stamp) <= 10:
            continue
        try:
            local = datetime.fromisoformat(stamp)
        except ValueError:
            continue
        if local.tzinfo is not None:
            local = local.astimezone(AEST).replace(tzinfo=None)
        if opening and local.date().isoformat() < str(opening)[:10]:
            continue
        days[subject].add((local - timedelta(hours=6)).date())
        if subject not in last or local > last[subject]:
            last[subject] = local
    result = {}
    for subject, seen in days.items():
        gaps = len(seen) - 1
        mean_gap = round((max(seen) - min(seen)).days / gaps, 1) if gaps else None
        result[subject] = {"active_days": len(seen), "last_at": last[subject].isoformat(timespec="minutes"),
                           "mean_gap_days": mean_gap}
    return result


def by_worker(facts, person_name):
    """Safe display keys for the staff list; distinct native identities cannot share a row."""
    profiles = _record_profiles(facts, facts.get("workers", ()))
    labels = defaultdict(set)
    for source in ("workers", "hires", "movements", "draws"):
        for row in facts.get(source, ()):
            label = row.get("company"), person_name(row.get("hirer"))
            labels[label].add(_normal_holder(row))

    def identified(row):
        label = row.get("company"), person_name(row.get("hirer"))
        if not all(label) or len(labels[label]) != 1:
            return None
        pair = _normal_holder(row)
        if not all(pair) or len(profiles[0][pair]) > 1 or _named_profile(row, profiles) is None:
            return None
        if any(len(profiles[1][native]) > 1 for native in profiles[0][pair]):
            return None
        return label

    return by_subject(facts, facts, identified)
