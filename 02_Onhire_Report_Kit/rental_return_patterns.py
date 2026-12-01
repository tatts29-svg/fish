"""Aggregate paired rental issue and return observations in Queensland site time."""
from collections import defaultdict
from datetime import datetime, timedelta


def _bounds(value):
    """Return the full interval represented by a date, minute or second stamp."""
    if not isinstance(value, str) or len(value) not in (10, 16, 19):
        return None
    try:
        first = datetime.fromisoformat(value)
    except ValueError:
        return None
    seconds = {10: 86399, 16: 59, 19: 0}[len(value)]
    return first, first + timedelta(seconds=seconds)


def _periods(facts):
    pull = _bounds(facts.get("transactions_asat"))
    if not pull:
        return []
    ranges = []
    windows = facts.get("transaction_periods", [{"start": facts.get("period_start"), "end": facts.get("period_end")}])
    for window in windows:
        start, end = _bounds(window.get("start")), _bounds(window.get("end"))
        if start and end and start[0] <= min(end[1], pull[1]):
            ranges.append((start[0], min(end[1], pull[1])))
    merged = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1] + timedelta(seconds=1):
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _stamp(row, key):
    day = row.get(key) or ""
    clock = row.get(key + "_time")
    return _bounds(day + ("T" + clock if clock else ""))


def _shift(moment):
    # Shifting the clock six hours makes the night shift stay on its starting date.
    site = moment - timedelta(hours=6)
    return site.date(), site.hour // 12


def valid_due_date(value, issue_day):
    if not isinstance(value, str) or len(value) != 10:
        return False
    bounds = _bounds(value)
    return bool(bounds and value == bounds[0].date().isoformat() and value >= issue_day)


def _counts():
    return {"calendar_day": {"same": 0, "eligible": 0}, "shift": {"same": 0, "eligible": 0}}


def summarise(facts, movements, *, with_due=False):
    windows = _periods(facts)
    daily = defaultdict(_counts)
    result = _counts()
    if with_due:
        result["by_due"] = {"same": 0, "eligible": 0}
    for row in movements:
        issued, returned = _stamp(row, "start"), _stamp(row, "end")
        if not issued or not returned or returned[1] < issued[0]:
            continue
        if not any(first <= issued[0] and issued[1] <= last and first <= returned[0] and returned[1] <= last
                   for first, last in windows):
            continue
        day = issued[0].date()
        outcomes = {"calendar_day": day == returned[0].date()}
        if row.get("start_time") and row.get("end_time"):
            outcomes["shift"] = _shift(issued[0]) == _shift(returned[0])
        if with_due and valid_due_date(row.get("due"), day.isoformat()):
            result["by_due"]["eligible"] += 1
            result["by_due"]["same"] += int(returned[0].date().isoformat() <= row["due"])
        for key, same in outcomes.items():
            for group in (result[key], daily[day][key]):
                group["same"] += int(same)
                group["eligible"] += 1
    days = [{"date": day.isoformat(), **daily[day]} for day in sorted(daily)]
    return dict(result, as_at=facts.get("transactions_asat") or None, by_issue_date=days,
                first_issue_date=days[0]["date"] if days else None, last_issue_date=days[-1]["date"] if days else None)


def holder_movements(facts, person_name):
    """Group current movements only where the displayed holder has one source identity."""
    def subject(row):
        raw = " ".join((row.get("hirer") or "").casefold().split()).replace(" - ", " ")
        return raw, " ".join((row.get("employer") or "").casefold().split())

    def display(row):
        return row.get("company"), person_name(row.get("hirer"))

    active = {display(row) for row in facts["hires"] if row.get("hirer") and row.get("company")}
    subjects, ids, moves = defaultdict(set), defaultdict(set), defaultdict(list)
    raw_hires, id_subjects = defaultdict(set), defaultdict(set)
    for field in ("hires", "draws", "movements", "workers"):
        for row in facts.get(field, []):
            pair = subject(row)
            native = row.get("hirer_id")
            if native:
                ids[pair].add(native)
                id_subjects[native].add(pair)
            if field == "workers":
                continue
            label = display(row)
            if label not in active:
                continue
            subjects[label].add(pair)
            if field == "hires":
                raw_hires[label].add((row.get("hirer"), row.get("employer")))
            if field == "movements":
                moves[label].append(row)
    groups = {}
    for company, holder in sorted(active):
        pairs = subjects[company, holder]
        if len(pairs) != 1:
            continue
        pair = next(iter(pairs))
        if (not all(pair) or len(ids[pair]) > 1 or any(len(id_subjects[i]) > 1 for i in ids[pair])
                or not any(c.isalpha() for c in pair[0])
                or pair[0] in {"unknown", "unassigned", "n/a", "store account"}
                or pair[0].endswith(("free issue", "tool store consumables issue"))):
            continue
        label = company, holder
        groups[label] = (raw_hires[label], moves[label])
    return groups


def holder_summaries(facts, person_name):
    """Published staff rows contain only aggregate results for present, unambiguous holders."""
    published = []
    for (company, holder), (_, movements) in holder_movements(facts, person_name).items():
        result = summarise(facts, movements)
        if result["calendar_day"]["eligible"]:
            del result["by_issue_date"]
            published.append(dict(company=company, holder=holder, **result))
    return published


def period_summary(facts, movements):
    """Counts for one independently sourced shutdown, with no worker identifiers."""
    result = summarise(facts, movements, with_due=True)
    return dict(schedule=facts["schedule"], **{field: result[field] for field in (
        "first_issue_date", "last_issue_date", "shift", "calendar_day", "by_due")})


def staff_report(facts, person_name, histories=None):
    groups = holder_movements(facts, person_name)
    active = defaultdict(set)
    for row in facts["hires"]:
        if row.get("company"):
            active[row["company"]].add(person_name(row.get("hirer")) if row.get("hirer") else "")
    by_company = defaultdict(list)
    for row in facts["movements"]:
        by_company[row.get("company")].append(row)
    past_companies, past_holders = histories(facts, groups) if histories else ({}, {})
    companies = []
    for company in sorted(active):
        holders = []
        for holder in sorted(active[company] - {""}):
            key = company, holder
            present = period_summary(facts, groups[key][1]) if key in groups else None
            holders.append(dict(holder=holder, current=present, previous=past_holders.get(key, [])))
        companies.append(dict(company=company, current=period_summary(facts, by_company[company]),
                              previous=past_companies.get(company, []), holders=holders))
    return dict(as_at=facts.get("transactions_asat") or None, minimum=5, companies=companies)
