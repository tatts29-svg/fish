"""Private shutdown evidence projected into counts for the authenticated staff report."""
import csv
from collections import defaultdict
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

from qr_identity import IdentityIndex, _badges, _key as identity_key
from qr_reports import (_archives, _directory, _facts, _identity, _json, _named_profile, _pairs,
                        _record_profiles, linked_history)
from rental_return_patterns import period_summary
from upload_policy import MMG_PROJECT, MMG_SCHEDULE


def primary_number(data_dir, person, eligible_pairs):
    """The printed badge of one verified subject, preserving leading zeroes and punctuation."""
    from worker_register import holder_claims

    roster = _json(Path(data_dir) / 'qr-identities.json')
    if roster.get('schedule') != MMG_SCHEDULE:
        return None
    keys = {identity_key(pair) for pair in _pairs(person) | set(eligible_pairs)}
    if keys & {identity_key(pair) for pair in roster.get('disabled_pairs', [])}:
        return None
    try:
        claims = holder_claims(data_dir, keys)
    except (OSError, ValueError):
        # The optional badge label must not prevent a worker reading their gear list.
        return None
    ids = {native for native, _, _ in claims if native}
    if person.get('hirer_id'):
        ids.add(person['hirer_id'])
    if len(ids) > 1 or (len(claims) > 1 and any(not native for native, _, _ in claims)):
        return None
    printed = {number for _, number, assigned in claims if assigned and number}
    if len(printed) > 1:
        return None
    number = next(iter(printed), person.get('barcode'))
    if not isinstance(number, str) or not number.strip() or not number.isprintable():
        return None
    # A superseded number in an older register must never override a correction
    # or claim another worker's badge. Only the currently bound subject may use it.
    identity = _identity(data_dir, number)
    return number if identity and identity[0] == person else None


def worker_numbers(data_dir, *, company=None, worker=None, include_activity=False):
    """Assigned numbers for verified holders, optionally including this shutdown’s recorded activity."""
    from build_onhire_workbook import person_name

    current = _facts(data_dir)
    try:
        roster = _json(Path(data_dir) / 'qr-identities.json')
    except FileNotFoundError:
        return {}
    people = roster.get('people')
    if (roster.get('schedule') != current['schedule'] or not isinstance(people, list)
            or any(not isinstance(p, dict) for p in people)):
        return {}
    holdings = defaultdict(set)
    unresolved = set()
    profiles = _record_profiles(current)
    sources = ('hires', 'movements', 'draws') if include_activity else ('hires',)
    for source in sources:
        for row in current[source]:
            key = row['company'], person_name(row['hirer'])
            if (company is None or key[0] == company) and (worker is None or key[1] == worker):
                holdings[key].add((row['hirer'], row['employer']))
                if _named_profile(row, profiles) is None:
                    unresolved.add(key)
    if not holdings:
        return {}
    index = IdentityIndex(current, people)
    pair_owners = defaultdict(set)
    for i, person in enumerate(people):
        for pair in index.match(person) or ():
            pair_owners[pair].add(i)
    result = {}
    for key, pairs in holdings.items():
        owners = {i for pair in pairs for i in pair_owners[pair]}
        if key in unresolved or len(owners) != 1 or any(not pair_owners[pair] for pair in pairs):
            continue
        person = people[owners.pop()]
        number = primary_number(data_dir, person, pairs)
        if number is not None:
            result[key] = number
    return result


def _employers_by_name(facts):
    from build_onhire_workbook import person_name

    # The historical People tab groups by name alone. A display-name collision
    # can be shown under a particular company in On hire, but not on that merged record.
    employers = defaultdict(set)
    for row in facts.get('workers', ()):
        employers[person_name(row['hirer']).casefold()].add(identity_key((row['hirer'], row['employer']))[1])
    return employers


def staff_number_rows(data_dir, *, include_activity):
    numbers = worker_numbers(data_dir, include_activity=include_activity)
    employers = _employers_by_name(_facts(data_dir))
    return [dict(company=company, worker=worker, number=number,
                 person_record=len(employers[worker.casefold()]) == 1)
            for (company, worker), number in numbers.items()]


def staff_store_use_rows(data_dir, *, include_activity):
    """Only counts for subjects in this role's current register."""
    from build_onhire_workbook import person_name
    from store_frequency import by_worker

    facts = _facts(data_dir)
    employers = _employers_by_name(facts)
    profiles = _record_profiles(facts)
    sources = ('hires', 'movements', 'draws') if include_activity else ('hires',)
    allowed = {(row['company'], person_name(row['hirer']))
               for source in sources for row in facts[source] if _named_profile(row, profiles) is not None}
    frequencies = by_worker(facts, person_name)
    rows = []
    for company, worker in sorted(allowed):
        record = frequencies.get((company, worker), {})
        rows.append(dict(company=company, worker=worker, active_days=record.get('active_days'),
                         mean_gap_days=record.get('mean_gap_days'), person_record=len(employers[worker.casefold()]) == 1))
    return rows


def staff_overview_activity(data_dir, *, include_activity):
    """Cache the role-scoped aggregates only for the matching published facts."""
    stat = (Path(data_dir) / 'qr-report-data.json').stat()
    return _overview_for_publication(data_dir, (stat.st_ino, stat.st_mtime_ns, stat.st_size), include_activity)


@lru_cache(maxsize=4)
def _overview_for_publication(data_dir, revision, include_activity):
    from build_onhire_workbook import person_name
    import mmg_overview_evidence

    return mmg_overview_evidence.build(_facts(data_dir), person_name, all_workers=include_activity)


def historical_projection(data_dir, current, holders):
    companies, workers = defaultdict(list), defaultdict(list)
    if current.get("project") != MMG_PROJECT or current.get("schedule") != MMG_SCHEDULE:
        return companies, workers
    archives = _archives(data_dir, current)
    if not archives:
        return companies, workers

    # Use the same raw-employer scope as the company QR report. Display names
    # alone do not establish a company's identity between two shutdowns.
    directory = _directory(current, archives)
    active = {row['company'] for row in current['hires']}
    employer_names = defaultdict(set)
    for name, raw_values in directory.values():
        for raw in raw_values:
            employer_names[raw].add(name)
    employers = {raw: next(iter(names)) for raw, names in employer_names.items() if len(names) == 1}
    for archive in archives:
        subject_rows = defaultdict(list)
        for row in archive['movements']:
            name = employers.get(row['employer'].strip().casefold())
            if name in active:
                subject_rows[name].append(row)
        for name, rows in subject_rows.items():
            period = period_summary(archive, rows)
            if period['calendar_day']['eligible']:
                companies[name].append(period)

    try:
        roster = _json(Path(data_dir) / 'qr-identities.json')
    except FileNotFoundError:
        return companies, workers
    if (not isinstance(roster, dict) or roster.get('schedule') != MMG_SCHEDULE
            or not isinstance(roster.get('people'), list) or any(not isinstance(p, dict) for p in roster['people'])):
        return companies, workers
    people = roster['people']
    if not any(person.get('person_id') and person.get('history') for person in people):
        return companies, workers
    index = IdentityIndex(current, people)
    by_schedule = {archive['schedule']: archive for archive in archives}
    claimants = defaultdict(list)
    for person in people:
        matches = index.match(person)
        if not matches:
            continue
        # Require every stock spelling behind the active label to be covered
        # by this verified identity. A movement-only namesake cannot claim it.
        for key, (pairs, _) in holders.items():
            if pairs and pairs <= matches:
                claimants[key].append(person)
    for (company, holder), owners in claimants.items():
        if len(owners) != 1:
            continue
        for archive, records in linked_history(by_schedule, owners[0], people):
            rows = [row for row in records['movements']
                    if employers.get(row['employer'].strip().casefold()) == company]
            period = period_summary(archive, rows)
            if period['calendar_day']['eligible']:
                workers[company, holder].append(period)
    return companies, workers


def dated_worker_shifts(data_dir, job_folder, current, holders):
    """A reviewed worker_shift_roster.csv in the job kit associates a dated shift with a badge."""
    if current.get("project") != MMG_PROJECT or current.get("schedule") != MMG_SCHEDULE:
        return {}
    stamp = current.get("rental_pulled_at") or current.get("asat", "")
    try:
        # The actual roster uses the 06:00 duty handover. A pre-dawn pickup has a
        # separate site convention; it cannot change a confirmed roster.
        if not isinstance(stamp, str) or "T" not in stamp:
            return {}
        roster_day = (datetime.fromisoformat(stamp) - timedelta(hours=6)).date().isoformat()
        with (Path(job_folder) / "worker_shift_roster.csv").open(encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            columns = {"project", "schedule", "shift_date", "employer", "external_id", "shift"}
            if not reader.fieldnames or not columns <= set(reader.fieldnames):
                return {}
            scheduled = defaultdict(set)
            for entry in reader:
                if entry["project"] != current["project"] or entry["schedule"] != current["schedule"]:
                    continue
                if entry["shift_date"] == roster_day and entry["external_id"] and entry["employer"]:
                    shift = (entry["shift"] or "").strip().lower()
                    scheduled[entry["external_id"].strip(), entry["employer"].strip().casefold()].add(shift)
    except (FileNotFoundError, UnicodeError, ValueError, csv.Error):
        return {}
    if not scheduled:
        return {}
    try:
        roster = _json(Path(data_dir) / "qr-identities.json")
    except (FileNotFoundError, ValueError, UnicodeError):
        return {}
    if (not isinstance(roster, dict) or roster.get("schedule") != current["schedule"] or
            not isinstance(roster.get("people"), list) or any(not isinstance(p, dict) for p in roster["people"])):
        return {}
    people = roster["people"]
    index = IdentityIndex(current, people)
    blocked = set(roster.get("blocked_barcodes", []))
    by_badge = defaultdict(list)
    for person in people:
        for badge in _badges(person):
            if badge and badge not in blocked:
                by_badge[badge].append(person)
    shifts = defaultdict(set)
    for (badge, employer), values in scheduled.items():
        candidates = by_badge[badge]
        if len(candidates) != 1:
            continue
        person = candidates[0]
        employer_pairs = index.match(person)
        if not employer_pairs:
            continue
        for key, (hire_pairs, _) in holders.items():
            if hire_pairs and hire_pairs <= employer_pairs and all(raw.strip().casefold() == employer for _, raw in hire_pairs):
                shifts[key].update(values)
    return {key: (roster_day, next(iter(values))) for key, values in shifts.items()
            if len(values) == 1 and values <= {"day", "night"}}
