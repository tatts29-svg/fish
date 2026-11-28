"""Private shutdown evidence projected into counts for the authenticated staff report."""
import csv
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from qr_identity import IdentityIndex, _badges
from qr_reports import _archives, _directory, _json, linked_history
from rental_return_patterns import period_summary
from upload_policy import MMG_PROJECT, MMG_SCHEDULE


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
