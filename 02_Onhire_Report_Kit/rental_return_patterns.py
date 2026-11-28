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


def _counts():
    return {"calendar_day": {"same": 0, "eligible": 0}, "shift": {"same": 0, "eligible": 0}}


def summarise(facts, movements):
    windows = _periods(facts)
    daily = defaultdict(_counts)
    result = _counts()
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
        for key, same in outcomes.items():
            for group in (result[key], daily[day][key]):
                group["same"] += int(same)
                group["eligible"] += 1
    days = [{"date": day.isoformat(), **daily[day]} for day in sorted(daily)]
    return dict(result, as_at=facts.get("transactions_asat") or None, by_issue_date=days,
                first_issue_date=days[0]["date"] if days else None, last_issue_date=days[-1]["date"] if days else None)


def holder_summaries(facts, person_name):
    """Published staff rows contain only aggregate results for present, unambiguous holders."""
    def subject(row):
        raw = " ".join((row.get("hirer") or "").casefold().split()).replace(" - ", " ")
        return raw, " ".join((row.get("employer") or "").casefold().split())

    def display(row):
        return row.get("company"), person_name(row.get("hirer"))

    active = {display(row) for row in facts["hires"] if row.get("hirer") and row.get("company")}
    subjects, ids, moves = defaultdict(set), defaultdict(set), defaultdict(list)
    for field in ("hires", "draws", "movements"):
        for row in facts[field]:
            label = display(row)
            if label not in active:
                continue
            pair = subject(row)
            subjects[label].add(pair)
            if row.get("hirer_id"):
                ids[pair].add(row["hirer_id"])
            if field == "movements":
                moves[pair].append(row)
    published = []
    for company, holder in sorted(active):
        pairs = subjects[company, holder]
        if len(pairs) != 1:
            continue
        pair = next(iter(pairs))
        if (not all(pair) or len(ids[pair]) > 1 or not any(c.isalpha() for c in pair[0])
                or pair[0] in {"unknown", "unassigned", "n/a", "store account"}
                or pair[0].endswith(("free issue", "tool store consumables issue"))):
            continue
        result = summarise(facts, moves[pair])
        if result["calendar_day"]["eligible"]:
            del result["by_issue_date"]
            published.append(dict(company=company, holder=holder, **result))
    return published
