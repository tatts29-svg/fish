"""Private MMG report projection. Only the returned fields may leave this module."""
import datetime as dt
import hashlib
import json
import math
import os
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

# The standalone report builder and the portal use the same shift and coverage rules.
sys.path.append(os.environ.get('KIT_CODE') or str(Path(__file__).resolve().parents[1] / '02_Onhire_Report_Kit'))
from rental_return_patterns import summarise as return_patterns, valid_due_date
from mmg_asset_barcodes import is_mmg, physical_reference
from onhire_record import AGE_FIELDS, age_fields, display_name_order, unconfirmed_name

from upload_policy import MMG_PROJECT, MMG_SCHEDULE
from qr_identity import matched_pairs, _key as identity_key
from qr_store_activity import summarise as summarise_store_activity
from worker_shifts import last_issue_evidence


@lru_cache(maxsize=12)
def _load(path, revision):
    with path.open(encoding='utf-8') as f:
        return json.load(f)


def _json(path):
    stat = path.stat()
    return _load(path, (stat.st_ino, stat.st_mtime_ns, stat.st_size))


def _facts(data_dir):
    data = _json(Path(data_dir) / 'qr-report-data.json')
    if data.get('project') != MMG_PROJECT or data.get('schedule') != MMG_SCHEDULE or data.get('schema') != 1:
        raise ValueError('MMG report data is unavailable.')
    return data


SOURCES = ('hires', 'draws', 'movements')


def _archives(data_dir, current):
    """Only explicitly installed, schedule-addressed MMG Dugald River archives are eligible."""
    archives = []
    for path in (Path(data_dir) / 'qr_history').glob('*.json'):
        if len(path.stem) != 64 or any(c not in '0123456789abcdef' for c in path.stem):
            continue
        try:
            data = _json(path)
        except (FileNotFoundError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict) or any(not isinstance(data.get(k), list) for k in SOURCES):
            continue
        schedule = data.get('schedule')
        # A freshly exported historic transactions workbook has no rental-stock pull.
        # Its covered window must end before the current shutdown evidence.
        cutoff = data.get('period_end') if data.get('transaction_only') else data.get('asat')
        if (data.get('project') != MMG_PROJECT or data.get('schema') != 1 or not isinstance(schedule, str)
                or not schedule or schedule == current['schedule'] or not cutoff or cutoff > current['asat']
                or hashlib.sha256(schedule.encode()).hexdigest() != path.stem):
            continue
        archives.append(data)
    return sorted(archives, key=lambda archive: (archive.get('period_end', ''), archive['asat']), reverse=True)


def _company_employers(snapshot):
    names = defaultdict(set)
    for field in SOURCES:
        for r in snapshot[field]:
            employer = (r.get('employer') or '').strip().casefold()
            if r.get('company') and employer:
                names[r['company']].add(employer)
    return names


def _company_id(schedule, name):
    return hashlib.sha256((schedule + '\0' + name).encode()).hexdigest()[:32]


def _directory(data, archives):
    # The current job's employer spellings and approved display labels take
    # precedence. A renamed display label for the same raw entity is not a new
    # company. Never join a different legal employer on a display label alone.
    employers = _company_employers(data)
    known = set().union(*employers.values())
    for archive in archives:
        if archive.get('transaction_only'):
            continue
        for name, raw in _company_employers(archive).items():
            unknown = raw - known
            if unknown and name not in employers:
                employers[name] = unknown
                known.update(unknown)
    directory = {}
    for name in sorted(employers, key=display_name_order):
        key = _company_id(data['schedule'], name)
        if key in directory:
            raise ValueError('Company directory is unavailable.')
        directory[key] = (name, employers[name])
    return directory


def companies(data_dir):
    data = _facts(data_dir)
    directory = _directory(data, _archives(data_dir, data))
    return {'companies': [{'id': key, 'name': name} for key, (name, _) in directory.items()]}


def _asset_id(row):
    fields = {'item': row['item']}
    owner = row.get('source_owner')
    if is_mmg(owner) or (not owner and row.get('mmg_owned') is True):
        fields['mmg_owned'] = True
        mark = physical_reference(row['item'], row.get('mmg_barcode'))
        if mark:
            fields['mmg_barcode'] = mark
    return fields


def _hires(records, rental_as_at, assigned=None):
    by_type = defaultdict(list)
    for r in records:
        item = dict(_asset_id(r), date=r['date'], time=r['time'])
        item.update(age_fields(r['date'], r.get('issue_clock', r['time']), rental_as_at,
                               rounded_issue='issue_clock' not in r))
        if assigned is not None:
            item['holder'] = assigned.get(r['item'], (None, None))[0]
        by_type[r['name']].append(item)
    return [{'name': name, 'count': len(items), 'items': sorted(items, key=lambda r: r['item'])}
            for name, items in sorted(by_type.items(), key=lambda p: p[0].casefold())]


def _worker_shift(data, hires, movements, roster_rows=()):
    """Only the selected identity's scoped records may contribute to its badge."""
    observed = last_issue_evidence(data, hires, movements)
    rostered = set()
    for row in (*hires, *roster_rows):
        evidence = row.get('shift_evidence') or {}
        if evidence.get('source') == 'roster' and evidence.get('shift') in ('day', 'night') and evidence.get('shift_date'):
            rostered.add((evidence['shift'], evidence['shift_date']))
    if len(rostered) == 1:
        shift, day = rostered.pop()
        return dict(observed, source='roster', shift=shift, shift_date=day)
    return observed


def _crew_details(data, records, profiles, assigned, *, with_ratings=False):
    by_holder = defaultdict(list)
    for row in records['hires']:
        profile = assigned.get(row['item'], (None, None))[1]
        if profile is not None:
            by_holder[profile].append(row)
    movements = defaultdict(list)
    for row in records['movements']:
        profile = _named_profile(row, profiles)
        if profile in by_holder:
            movements[profile].append(row)
    details = {}
    for profile, held in by_holder.items():
        rows = movements[profile]
        details[profile] = {'shift_evidence': _worker_shift(data, held, rows)}
        if with_ratings:
            # Keep the name shown on the rental list. A score also requires a
            # single source employer, even when two employers share a display name or native ID.
            pairs = {_normal_holder(row) for row in held}
            if profile[0] == 'profile':
                pairs.update(profiles[1].get(profile[1], ()))
            if len(pairs) == 1 and all(next(iter(pairs))):
                identified_rows = [row for row in rows if _normal_holder(row) in pairs]
                details[profile]['return_rating'] = _same_shift_rating(return_patterns(data, identified_rows)['shift'])
    return details


def _return_groups(hires, assigned, details):
    """Group the company’s current stock by confirmed holder, keeping distinct profiles separate."""
    names, rows = {}, defaultdict(list)
    for tool in hires:
        for item in tool['items']:
            holder, profile = assigned.get(item['item'], (None, None))
            if profile is not None:
                names.setdefault(profile, holder)
            rows[profile].append(dict(_asset_id(item), name=tool['name'], **{k: item[k] for k in ('date', 'time', *AGE_FIELDS)}))
    labels = Counter(name.casefold() for name in names.values())
    indexes = Counter()
    groups = []
    for profile in sorted(rows, key=lambda key: (key is None, display_name_order(names.get(key)), key)):
        holder = names.get(profile)
        if holder and labels[holder.casefold()] > 1:
            indexes[holder.casefold()] += 1
            holder += f" (record {indexes[holder.casefold()]} of {labels[holder.casefold()]})"
        items = sorted(rows[profile], key=lambda a: (a['date'] or '~', a['time'] or '~', a['name'], a['item']))
        groups.append(dict(holder=holder, items=items, **details.get(profile, {'shift_evidence': None})))
    return groups


def _return_instruction(data):
    instruction = data.get('return_instruction')
    fields = ('day_shift_date', 'night_shift_date', 'night_finish_date', 'day_store_finish',
              'night_store_finish', 'timezone', 'snapshot_stage')
    if isinstance(instruction, dict) and all(isinstance(instruction.get(k), str) for k in fields):
        plan = {k: instruction[k] for k in fields}
        if instruction.get('late_return_collection_date') == plan['night_finish_date']:
            plan['late_return_collection_date'] = plan['night_finish_date']
        return plan
    return None


def _shift_comparison(current, earlier):
    """Compare this subject's completed hires across its already scoped shutdown stories."""
    samples = [chapter['return_patterns']['shift'] for chapter in earlier
               if chapter['return_patterns']['shift']['eligible']]
    if not samples:
        return None
    return {'current': current['return_patterns']['shift'],
            'earlier': {field: sum(pair[field] for pair in samples) for field in ('same', 'eligible')},
            'shutdowns': len(samples)}


def company(data_dir, company_id, *, bind_subject=None):
    data = _facts(data_dir)
    archives = _archives(data_dir, data)
    directory = _directory(data, archives)
    selected = directory.get(company_id) if isinstance(company_id, str) else None
    if not selected:
        return None
    name, employers = selected
    records = {field: [r for r in data[field] if r.get('company') == name] for field in SOURCES}
    profiles = _record_profiles(records, (r for r in data.get('workers', ()) if r.get('company') == name))
    assigned = _assigned_holders(records['hires'], profiles)
    hires = _hires(records['hires'], data.get('rental_pulled_at') or data['asat'], assigned)
    details = _crew_details(data, records, profiles, assigned, with_ratings=True)
    return_groups = _return_groups(hires, assigned, details)
    instruction = _return_instruction(data)
    checklist_groups = [dict(holder=g['holder'], items=[{k: item[k] for k in ('name', 'item', 'date', 'time')}
                                                       for item in g['items']]) for g in return_groups]
    revision = hashlib.sha256(json.dumps([name, data['asat'], checklist_groups, instruction], ensure_ascii=False,
                                         separators=(',', ':')).encode()).hexdigest()
    metrics = _metrics(data, records)
    story = [_story(data, records, metrics, current=True)]
    # A source employer shared by two display entities cannot establish historical continuity.
    unique_raw = {raw for raw in employers if sum(raw in other for _, other in directory.values()) == 1}
    for archive in archives:
        prior = {field: [r for r in archive[field] if r.get('employer', '').strip().casefold() in unique_raw]
                 for field in SOURCES}
        if any(prior.values()):
            story.append(_story(archive, prior, _metrics(archive, prior), current=False))
    result = {'kind': 'company', 'name': name, 'company': name, 'asat': data['asat'], 'hires': hires,
            'hire_count': sum(g['count'] for g in hires), 'coverage': story[0]['coverage'], 'story': story,
            'return_groups': return_groups, 'return_list_revision': revision, 'return_instruction': instruction,
            'shift_comparison': _shift_comparison(story[0], story[1:]),
            'return_rating': {k: metrics['returns'][k] for k in ('score', 'rating_eligible', 'same_shift', 'eligible', 'same_day',
                                                                  'due_dates_available', 'due_assessed', 'returned_by_due')},
            'store_activity': _store_activity(data, records, profiles), 'return_patterns': metrics['return_patterns'],
            'handover': _company_handover(data, records, metrics, assigned)}
    if bind_subject:
        result['subject_binding'] = bind_subject([company_id, sorted(employers)])
    return result


def _pairs(person):
    return {(r['hirer'], r['company']) for r in [person, *person.get('aliases', [])]
            if isinstance(r, dict) and isinstance(r.get('hirer'), str) and r['hirer']
            and isinstance(r.get('company'), str) and r['company']}


def _identity(data_dir, barcode):
    if not isinstance(barcode, str) or not 1 <= len(barcode) <= 256:
        return None
    try:
        roster = _json(Path(data_dir) / 'qr-identities.json')
    except FileNotFoundError:
        return None
    if roster.get('schedule') != MMG_SCHEDULE or not isinstance(roster.get('people'), list):
        return None
    if barcode in roster.get('blocked_barcodes', []):
        return None
    matches = []
    for person in roster['people']:
        if not isinstance(person, dict):
            return None
        aliases = person.get('barcodes', [])
        if not isinstance(aliases, list) or any(not isinstance(b, str) for b in aliases):
            return None
        if barcode == person.get('barcode') or barcode in aliases:
            matches.append(person)
    if len(matches) != 1 or matches[0].get('active') is False:
        return None
    who = matches[0]
    pairs = _pairs(who)
    if not pairs or not who.get('name') or any(_pairs(other) & pairs for other in roster['people'] if other is not who):
        return None
    return who, roster['people']


def _matches(fact, who, pairs):
    return (fact['hirer'], fact['employer']) in pairs and (
        not fact.get('hirer_id') or not who.get('hirer_id') or fact['hirer_id'] == who['hirer_id'])


def _scope(data, who, pairs=None):
    if pairs is None:
        pairs = _pairs(who)
    ids = {w['hirer_id'] for w in data.get('workers', [])
           if (w['hirer'], w['employer']) in pairs and w.get('hirer_id')}
    if len(ids) > 1 or who.get('hirer_id') and ids and who['hirer_id'] not in ids:
        return None
    return {field: [r for r in data[field] if _matches(r, who, pairs)] for field in ('hires', 'movements', 'draws')}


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


def _usage(draws, sales_asat, activity):
    quantities, returns, days = Counter(), Counter(), Counter()
    any_draw = set()
    for r in draws:
        name, qty, returned, day = r['name'], r['quantity'], r['returned'], r['date']
        quantities[name] += qty
        returns[name] += returned
        if qty and day and sales_asat and day <= sales_asat[:10]:
            activity[day]['consumable_units'] += qty
            days[day] += qty
            any_draw.add(day)
        return_date = r.get('return_date')
        if returned and return_date and sales_asat and return_date <= sales_asat[:10]:
            activity[return_date]['consumable_returns'] += returned
    def window_rate(first, last):
        dates = [d for d in any_draw if first <= d <= last]
        return round(sum(days[d] for d in dates) / len(dates), 2) if dates else None
    summary = dict(units=sum(quantities.values()), returned_units=sum(returns.values()), active_days=len(any_draw),
                   dated_units=sum(days.values()), units_per_draw_day=round(sum(days.values()) / len(any_draw), 2) if any_draw else None,
                   previous_units_per_draw_day=None, recent_units_per_draw_day=None)
    if sales_asat:
        today = dt.date.fromisoformat(sales_asat[:10])
        # Two equal three-calendar-day windows ending yesterday. A partial today cannot depress a rate.
        bounds = [(today-dt.timedelta(days=n)).isoformat() for n in (6, 4, 3, 1)]
        earlier, recent = window_rate(*bounds[:2]), window_rate(*bounds[2:])
        if earlier is not None and recent is not None:
            summary.update(previous_units_per_draw_day=earlier, recent_units_per_draw_day=recent,
                           previous_start=bounds[0], previous_end=bounds[1], recent_start=bounds[2], recent_end=bounds[3])
    lines = [{'name': n, 'quantity': quantities[n], 'returned': returns[n]}
             for n in sorted(quantities, key=lambda n: (-quantities[n], n.casefold()))]
    return lines, summary


def _periods(data):
    if 'transaction_periods' in data:
        return data['transaction_periods']
    if data.get('period_start') and data.get('period_end'):
        return [{'start': data['period_start'], 'end': data['period_end']}]
    return []


def _benchmark(data, records, own_pairs):
    method = ('Positive dated sales units per borrower in this period. High means above the 90th percentile '
              'of other recorded borrowers. At least ten comparators and two observed sale dates are required.')
    result = dict(status='insufficient', method=method, period_start='', period_end='', own_units=0,
                  reason='An adequately sized comparison for this period is unavailable.')
    if not data.get('sales_asat'):
        return result
    end = dt.date.fromisoformat(data['sales_asat'][:10]); start = end - dt.timedelta(days=6)
    result.update(period_start=start.isoformat(), period_end=end.isoformat())
    peers, days = Counter(), set()
    for r in data['draws']:
        if not r['hirer'] or not r['employer'] or not result['period_start'] <= r['date'] <= result['period_end'] or r['quantity'] <= 0:
            continue
        days.add(r['date'])
        person = r['hirer'], r['employer']
        if person not in own_pairs:
            peers[person] += r['quantity']
    own = sum(r['quantity'] for r in records['draws'] if result['period_start'] <= r['date'] <= result['period_end'])
    result['own_units'] = own
    if len(peers) >= 10 and len(days) >= 2:
        threshold = sorted(peers.values())[math.ceil(0.9 * len(peers)) - 1]
        result.update(reason='', status='high' if own > threshold else 'within_range')
    return result


def _movement_times(row):
    start = _instant(row['start'], row['start_time'])
    end = _instant(row['end'], row['end_time'])
    if not start or (end and (row['end'] < row['start'] or (
            row['end'] == row['start'] and row['start_time'] and row['end_time'] and end < start))):
        return '', ''
    return start, end


def _same_shift_rating(shift):
    eligible, same = shift['eligible'], shift['same']
    score = None
    if eligible >= 5:
        # Round 1 + 4 times the same-shift share to the nearest half star.
        score = 1 + ((16 * same + eligible) // (2 * eligible)) / 2
    return dict(score=score, rating_eligible=eligible, same_shift=same)


def _metrics(data, records):
    activity = defaultdict(lambda: dict(issued=0, returned=0, consumable_units=0, consumable_returns=0))
    issues = returned = eligible = same = 0
    due_recorded = 0
    intervals = _periods(data)
    rentals = []
    equipment = defaultdict(lambda: dict(issued=0, returned=0))
    for r in records['movements']:
        start, end = _movement_times(r)
        if not start:
            continue
        start_window = next((i for i, p in enumerate(intervals) if _in_window(start, p['start'], p['end'])), None)
        end_window = next((i for i, p in enumerate(intervals) if _in_window(end, p['start'], p['end'])), None)
        inside_start, inside_end = start_window is not None, end_window is not None
        if inside_start:
            issues += 1
            activity[r['start']]['issued'] += 1
            equipment[r['name']]['issued'] += 1
        if inside_end:
            returned += 1
            activity[r['end']]['returned'] += 1
            equipment[r['name']]['returned'] += 1
        if inside_start and inside_end and start_window == end_window:
            eligible += 1
            same += int(r['start'] == r['end'])
        if inside_start or inside_end:
            if inside_start and valid_due_date(r.get('due'), r['start']):
                due_recorded += 1
            rentals.append(dict(_asset_id(r), name=r['name'], issued_at=start, returned_at=end))
    patterns = return_patterns(data, records['movements'], with_due=True)
    due = patterns.pop('by_due')
    lines, usage = _usage(records['draws'], data.get('sales_asat') or data.get('consumable_issues_asat', ''), activity)
    if data.get('transaction_only') and not data.get('sales_asat'):
        usage['returned_units'] = None
        for line in lines:
            line['returned'] = None
        for day in activity.values():
            day['consumable_returns'] = None
    return {'activity': [dict(date=d, **activity[d]) for d in sorted(activity, reverse=True)],
            'equipment': [dict(name=n, **totals) for n, totals in sorted(equipment.items(), key=lambda row: row[0].casefold())],
            'rental_history': sorted(rentals, key=lambda r: r['issued_at'], reverse=True),
            'consumables': lines, 'consumable_summary': usage, 'return_patterns': patterns,
            'returns': dict(issues=issues, returned=returned, eligible=eligible, same_day=same,
                            **_same_shift_rating(patterns['shift']),
                            method='The score is one plus four times the share returned in the issue shift, rounded to the nearest half star. Five completed hires with recorded issue and return times are needed.',
                            due_dates_available=bool(due_recorded), due_recorded=due_recorded,
                            due_assessed=due['eligible'], returned_by_due=due['same'])}


def _coverage(data):
    result = {k: data.get(k, '') for k in ('sales_asat', 'consumable_issues_asat', 'transactions_asat', 'period_start', 'period_end')}
    return dict(result, rental_asat=data.get('rental_pulled_at') or data['asat'], transaction_periods=_periods(data))


def _by_pull(stamp, pull):
    return not stamp or not pull or stamp[:len(pull)] <= pull


def _latest_return(data, metrics):
    intervals = _periods(data)
    returns = [r for r in metrics['rental_history'] if r['returned_at'] and
               _by_pull(r['returned_at'], data.get('transactions_asat')) and any(_in_window(r['returned_at'], p['start'], p['end']) for p in intervals)]
    receipt = None
    if returns:
        day = max(r['returned_at'][:10] for r in returns)
        same_day = [r for r in returns if r['returned_at'][:10] == day]
        latest = max(r['returned_at'] for r in same_day)
        # An undated clock on the last day prevents naming the last individual
        # receipt. Keep the actual recorded resolution and label the whole day.
        if any(len(r['returned_at']) == 10 for r in same_day):
            latest, precision = day, 'date'
        elif any(r['returned_at'] == latest[:16] for r in same_day):
            latest, precision = latest[:16], 'minute'
        else:
            precision = 'second'
        batch = sorted((r for r in same_day if r['returned_at'].startswith(latest)),
                       key=lambda r: (r['name'].casefold(), r['item']))
        receipt = dict(returned_at=latest, precision=precision, count=len(batch), items=batch)
    return receipt


def _datetime(value):
    if not value or len(value) <= 10:
        return None
    try:
        instant = dt.datetime.fromisoformat(value)
    except ValueError:
        return None
    if instant.tzinfo is not None:
        instant = instant.astimezone(dt.timezone(dt.timedelta(hours=10))).replace(tzinfo=None)
    return instant


def _completed_shift(data):
    # Export end is inclusive to the second. A shift is [06:00,18:00) or
    # [18:00,06:00) in Queensland. An overnight shift can span two files.
    snapshot_times = [_datetime(data.get(k)) for k in ('asat', 'transactions_asat')]
    cutoff = min((v for v in snapshot_times if v), default=None)
    if not cutoff:
        return None
    intervals = []
    for period in _periods(data):
        start, end = _datetime(period.get('start')), _datetime(period.get('end'))
        if start and end and start <= end:
            intervals.append((start, end + dt.timedelta(seconds=1)))
    merged = []
    for start, end in sorted(intervals):
        if merged and merged[-1][1] >= start:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    for start, end in reversed(merged):
        limit = min(cutoff, end)
        boundary = limit.replace(hour=18 if limit.hour >= 18 else 6, minute=0, second=0, microsecond=0)
        if boundary > limit:
            boundary -= dt.timedelta(hours=12)
        shift_start = boundary - dt.timedelta(hours=12)
        if start <= shift_start:
            return shift_start, boundary
    return None


def _shift_counts(data, movements):
    window = _completed_shift(data)
    if not window:
        return None
    start, end = window
    hours = [dict(start=(start + dt.timedelta(hours=h)).isoformat(timespec='minutes'),
                  issued=0, returned=0) for h in range(12)]
    for key in ('issued', 'returned'):
        for movement in movements:
            issued, returned = _movement_times(movement)
            value = issued if key == 'issued' else returned
            if not value:
                continue
            if len(value) == 10:
                # This event can't be assigned to either of the shifts that
                # touched its calendar date. Preserve unknown rather than zero.
                for hour in hours:
                    if hour['start'][:10] == value:
                        hour[key] = None
            else:
                stamp = _datetime(value)
                if stamp and start <= stamp < end:
                    bucket = hours[(stamp - start) // dt.timedelta(hours=1)]
                    if bucket[key] is not None:
                        bucket[key] += 1
    shift = dict(name='Day' if start.hour == 6 else 'Night', start=start.isoformat(timespec='minutes'),
                 end=end.isoformat(timespec='minutes'), hourly=hours)
    for key, peak in [('issued','peak_issue_hours'), ('returned','peak_return_hours')]:
        values = [h[key] for h in hours]
        shift[key] = None if None in values else sum(values)
        high = max(values) if shift[key] else None
        shift[peak] = [h['start'] for h in hours if high and h[key] == high]
    return shift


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


def _assigned_holders(hires, profiles):
    assigned = {}
    for row in hires:
        profile = _named_profile(row, profiles)
        if profile is not None:
            display = ' '.join(row['hirer'].split()).replace(' - ', ' ')
            assigned[row['item']] = display, profile
    return assigned


def _store_activity(data, records, profiles=None):
    # A private worker lookup already establishes one person across confirmed
    # source aliases. A company needs separate named profiles per minute.
    def profile(row):
        return _named_profile(row, profiles) if profiles is not None else 'selected worker'
    def loan(row):
        return row['item'], profile(row) or _normal_holder(row)

    periods = _periods(data)
    events = []
    open_issues = defaultdict(list)
    for row in records['movements']:
        start, end = _movement_times(row)
        for stamp in (start, end):
            if (stamp and _by_pull(stamp, data.get('transactions_asat')) and
                    any(_in_window(stamp, p['start'], p['end']) for p in periods)):
                events.append((profile(row), stamp))
                if stamp == start and not end:
                    open_issues[loan(row)].append(len(events) - 1)

    for row in records['hires']:
        stamp = _instant(row.get('date'), row.get('time'))
        if not _by_pull(stamp, data.get('asat')):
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
            if row.get(quantity, 0) > 0 and _by_pull(stamp, data.get('sales_asat')):
                events.append((profile(row), stamp))
    covered = bool(data.get('asat') or data.get('sales_asat') or periods)
    return summarise_store_activity(events, covered, personal=profiles is None)


def _oldest_holding(hires, movements, asat):
    if not hires or not asat or any(not r.get('date') for r in hires):
        return None
    earliest = min(r['date'] for r in hires)
    candidates = [r for r in hires if r['date'] == earliest]
    if earliest > asat[:10]:
        return None
    if any(not r.get('time') for r in candidates):
        if len(candidates) != 1:
            return None
        row = candidates[0]
        return dict(_asset_id(row), name=row['name'], issued_at=earliest,
                    elapsed_minutes=None, tied_count=1)
    minute = min(r['time'][:5] for r in candidates)
    candidates = [r for r in candidates if r['time'][:5] == minute]
    stock_stamp = earliest + 'T' + minute
    stamp, snapshot = _datetime(stock_stamp), _datetime(asat)
    if not stamp or not snapshot or stamp > snapshot:
        return None
    # Validate seconds against the exact open asset, raw employer and named
    # hirer at its stock minute. Older snapshots may have minute precision only.
    by_item = defaultdict(list)
    for movement in movements:
        if movement.get('start') == earliest and not movement.get('end') and (
                movement.get('start_time') or '')[:5] == minute:
            by_item[movement['item']].append(movement)
    resolved = []
    for row in candidates:
        times = {r['start_time'] for r in by_item[row['item']] if _normal_holder(r) == _normal_holder(row)
                 and (not r.get('hirer_id') or not row.get('hirer_id') or r['hirer_id'] == row['hirer_id'])}
        precise = next(iter(times)) if len(times) == 1 else minute
        resolved.append((precise, row))
    if any(len(t) <= 5 for t, _ in resolved):
        resolved = [(minute, r) for _, r in resolved]
    first = min(t for t, _ in resolved)
    tied = [r for t, r in resolved if t == first]
    row = min(tied, key=lambda r: r['item'])
    return dict(_asset_id(row), name=row['name'], issued_at=earliest + 'T' + first,
                elapsed_minutes=int((snapshot - stamp).total_seconds() // 60), tied_count=len(tied))


def _company_handover(data, records, metrics, assigned):
    asat = data.get('asat')
    oldest = _oldest_holding(records['hires'], records['movements'], asat)
    if oldest:
        oldest['holder'] = assigned.get(oldest['item'], (None, None))[0]
    return dict(current_holders=len({key for _, key in assigned.values()}) if asat else None,
                unassigned_assets=len(records['hires']) - len(assigned) if asat else None,
                oldest=oldest, shift=_shift_counts(data, records['movements']),
                latest_return=_latest_return(data, metrics))


def _story(data, records, stats, current):
    dates = [entry['date'] for entry in stats['activity']]
    return dict(schedule=data['schedule'], current=current, first_date=min(dates, default=''),
                last_date=max(dates, default=''), activity_days=len(dates), hire_count=len(records['hires']) if data.get('asat') else None,
                coverage=_coverage(data), activity=stats['activity'], equipment=stats['equipment'],
                return_patterns=stats['return_patterns'],
                consumables=stats['consumables'], consumable_units=stats['consumable_summary']['units'],
                consumable_returns=stats['consumable_summary']['returned_units'] if data.get('sales_asat') else None,
                **{field: stats['returns'][field] for field in ('issues', 'returned', 'same_day', 'eligible')})


def linked_history(archives, who, roster):
    """Yield only archived records linked to one verified roster subject for that schedule."""
    if not who.get('person_id'):
        return
    linked = who.get('history', [])
    if not linked:
        return
    links_by_schedule = defaultdict(list)
    for link in linked:
        if isinstance(link, dict) and link.get('schedule') in archives:
            links_by_schedule[link['schedule']].append(link)
    for schedule, links in links_by_schedule.items():
        link = links[0]
        pairs = _pairs(link)
        if any(_pairs(other) != pairs or other.get('hirer_id') != link.get('hirer_id') for other in links[1:]):
            continue
        if not pairs or any(_pairs(h) & pairs for p in roster if p is not who
                            for h in p.get('history', []) if isinstance(h, dict) and h.get('schedule') == schedule):
            continue
        data = archives[schedule]
        rows = _scope(data, link)
        if not rows or not any(rows.values()):
            continue
        yield data, rows


def _history(data_dir, who, roster, current, employers=None):
    if not who.get('person_id') or not who.get('history'):
        return []
    archives = {archive['schedule']: archive for archive in _archives(data_dir, current)}
    history = []
    for data, rows in linked_history(archives, who, roster):
        if employers is not None:
            rows = {key: [r for r in values if r.get('employer') in employers] for key, values in rows.items()}
        if any(rows.values()):
            history.append(_story(data, rows, _metrics(data, rows), current=False))
    return sorted(history, key=lambda s: (s['last_date'], s['coverage']['rental_asat']), reverse=True)


def personal(data_dir, exact_barcode, *, bind_subject=None):
    identity = _identity(data_dir, exact_barcode)
    if identity is None:
        return None
    who, registry = identity
    data = _facts(data_dir)
    pairs = matched_pairs(data, who, registry)
    if pairs is None:
        return None
    records = _scope(data, who, pairs)
    if records is None:
        return None
    result = _personal_report(data_dir, data, who, registry, records, pairs)
    from qr_staff_returns import primary_number
    assigned_number = primary_number(data_dir, who, pairs)
    if assigned_number:
        result['assigned_number'] = assigned_number
    if bind_subject:
        native_ids = sorted({str(row['hirer_id']) for row in data.get('workers', [])
                             if (row['hirer'], row['employer']) in pairs and row.get('hirer_id')})
        result['subject_binding'] = bind_subject([who.get('person_id'), who.get('hirer_id'), who['hirer'],
                                                 who['company'], sorted(pairs), native_ids])
    return result


def _personal_report(data_dir, data, who, registry, records, pairs, employers=None):
    hires = _hires(records['hires'], data.get('rental_pulled_at') or data['asat'])
    metrics = _metrics(data, records)
    metrics['consumable_summary']['benchmark'] = _benchmark(data, records, pairs)
    first = _story(data, records, metrics, current=True)
    history = _history(data_dir, who, registry, data, employers)
    store = _store_activity(data, records)
    handover = dict(latest_return=_latest_return(data, metrics), last_activity_date=(store['last_at'] or '')[:10] or None)
    roster_rows = (row for row in data.get('workers', ()) if _matches(row, who, pairs) and row.get('shift_evidence'))
    shift = _worker_shift(data, records['hires'], records['movements'], roster_rows)
    return dict(kind='person', name=who['name'], company=who['company'], asat=data['asat'], hires=hires, shift_evidence=shift,
                hire_count=sum(g['count'] for g in hires), coverage=first['coverage'], return_instruction=_return_instruction(data),
                history=history, story=[first, *history], shift_comparison=_shift_comparison(first, history),
                handover=handover, store_activity=store, **metrics)

class AmbiguousOnHireHolder(ValueError):
    """The current holdings do not identify a single worker at this company."""


def _onhire_list(data, selection, records, profiles):
    """Only current holdings already visible on the signed-in site dashboard."""
    company_name = selection['company']
    company_list = selection['scope'] == 'company'
    asat = data.get('rental_pulled_at') or data['asat']
    assigned = _assigned_holders(records['hires'], profiles)
    hires = _hires(records['hires'], asat, assigned)
    details = _crew_details(data, records, profiles, assigned)
    return dict(kind='company' if company_list else 'person', name=company_name if company_list else selection['worker'],
                company=company_name, asat=asat, holdings_only=True, hire_count=len(records['hires']),
                return_groups=_return_groups(hires, assigned, details), return_instruction=_return_instruction(data))


def staff_onhire(data_dir, selection, *, holdings_only=False, print_list=False):
    """Resolve the selected holdings. Client scope also suppresses private badge numbers."""
    from build_onhire_workbook import person_name

    data = _facts(data_dir)
    name = selection['company']
    current = [row for row in data['hires'] if row['company'] == name]
    if not current or unconfirmed_name(name):
        return None
    if selection['scope'] == 'company':
        if holdings_only or print_list:
            records = {key: [r for r in data[key] if r['company'] == name] for key in SOURCES}
            return _onhire_list(data, selection, records, _record_profiles(records))
        company_id = _company_id(data['schedule'], name)
        result = company(data_dir, company_id)
        return result if result and result['hire_count'] else None

    worker = selection['worker']
    held = [r for r in current if person_name(r['hirer']) == worker]
    if not held or {r['item'] for r in held} != set(selection['items']):
        return None
    company_rows = {k: [r for r in data[k] if r['company'] == name] for k in SOURCES}
    profiles = _record_profiles(company_rows)
    if unconfirmed_name(worker):
        return None
    ambiguous = f"More than one worker record matches this name. Open the {name} company report for the current gear list."
    holders = {_named_profile(r, profiles) for r in held}
    native_ids = {str(r.get('hirer_id') or '') for r in held}
    native_id = next(iter(native_ids)) if len(native_ids) == 1 and '' not in native_ids else None
    if len(holders) != 1 or (not native_id and any(len(profiles[0][_normal_holder(r)]) > 1 for r in held)):
        raise AmbiguousOnHireHolder(ambiguous)
    holder = holders.pop()
    if holder is None:
        return None
    held_pairs = {(r['hirer'], r['employer']) for r in held}
    held_names = {_normal_holder(r) for r in held}
    try:
        roster = _json(Path(data_dir) / 'qr-identities.json')
    except FileNotFoundError:
        roster = {}
    registry = roster.get('people', []) if roster.get('schedule') == data['schedule'] else []
    candidates = [p for p in registry if any(_normal_holder({'hirer': n, 'employer': e}) in held_names
                                             for n, e in _pairs(p))]
    from worker_register import holder_claims
    keys = {identity_key(pair) for pair in held_pairs}
    disabled = {identity_key(pair) for pair in roster.get('disabled_pairs', [])} if roster.get('schedule') == data['schedule'] else set()
    claims = holder_claims(data_dir, keys)
    registered_ids = {native for native, _, _ in claims if native}
    if native_id and registered_ids and native_id not in registered_ids:
        raise AmbiguousOnHireHolder(f"The SiteIQ profile does not match the worker register. Open the {name} company report for the current gear list.")
    distinct_profiles = len(claims) > 1 and (len(registered_ids) != 1 or any(not native for native, _, _ in claims))
    requires_native = bool(claims) and not candidates and not any(assigned for _, _, assigned in claims)
    if distinct_profiles or len(candidates) > 1 or keys & disabled or requires_native:
        # Conflicting badge records can be absent from the active directory.
        # Only an explicit native ID on every held item can separate their work.
        if requires_native and not distinct_profiles and (not native_id or native_id not in registered_ids):
            raise AmbiguousOnHireHolder(f"The current gear could not be linked to a verified SiteIQ profile. Open the {name} company report for the current gear list.")
        if not native_id:
            raise AmbiguousOnHireHolder(ambiguous)
        who = dict(name=worker, company=name, hirer=held[0]['hirer'], hirer_id=native_id)
        records = {k: [r for r in rows if str(r.get('hirer_id') or '') == native_id
                       and _named_profile(r, profiles) == holder] for k, rows in company_rows.items()}
    elif candidates:
        who = candidates[0]
        if not native_id and not any(_identity(data_dir, badge) is not None for badge in (who.get('barcode'), *who.get('barcodes', []))):
            raise AmbiguousOnHireHolder(f"The worker record could not be verified. Open the {name} company report for the current gear list.")
        pairs = matched_pairs(data, who, registry)
        if not pairs or not held_pairs <= pairs:
            raise AmbiguousOnHireHolder(f"The worker record could not be verified. Open the {name} company report for the current gear list.")
        records = {k: [r for r in rows if _matches(r, who, pairs)] for k, rows in company_rows.items()}
    else:
        # A staff report can use a verified register identity before badge login is enabled.
        if not native_id and not any(assigned and (native or badge) for native, badge, assigned in claims):
            raise AmbiguousOnHireHolder(f"The worker record could not be verified. Open the {name} company report for the current gear list.")
        who = dict(name=worker, company=name, hirer=held[0]['hirer'])
        records = {k: [r for r in rows if _named_profile(r, profiles) == holder] for k, rows in company_rows.items()}
    if {r['item'] for r in records['hires']} != {r['item'] for r in held}:
        return None
    if holdings_only or print_list:
        result = _onhire_list(data, selection, records, profiles)
        if holdings_only:
            return result
    else:
        pairs = {(r['hirer'], r['employer']) for rows in records.values() for r in rows}
        employers = {e for _, e in pairs}
        result = _personal_report(data_dir, data, who, registry, records, pairs, employers)
        result.update(name=worker, company=name)
    from qr_staff_returns import worker_numbers
    number = worker_numbers(data_dir, company=name, worker=worker).get((name, worker))
    if number:
        result['assigned_number'] = number
        if print_list:
            result['include_assigned_number'] = True
    return result
