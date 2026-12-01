"""Fee-free shutdown aggregates for the signed-in MMG Overview."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from onhire_record import AEST, unconfirmed_name
from rental_return_patterns import _periods, summarise
from stocktake import NOVEMBER_DEPARTURE, NOVEMBER_ROUNDS, NOVEMBER_SCHEDULE
from store_frequency import _named_profile, _normal_holder, _record_profiles, by_worker, observations


def _tool_issues(facts):
    """Rank recorded issues when the movement ledger and its item descriptions can be joined."""
    ledger = facts.get("shift_movement_archive") or {}
    if (ledger.get("schedule") != facts["schedule"] or ledger.get("version") != 1
            or not ledger.get("as_at") or not ledger.get("windows")):
        return {}
    # The shift archive reconciles overlapping transaction files by transaction and asset.
    # It has quantities but no descriptions. Private movement facts carry the approved names.
    names = {row["event_key"]: row["name"] for row in facts["movements"]
             if row.get("event_key") and row.get("name") and row["name"] != "Unnamed equipment"}
    opening = facts.get("shift_opening_date") or ""
    spans = [(max(start, opening), end) for start, end in ledger["windows"] if end > opening]
    if not spans:
        return {}
    counts = Counter()
    for key, (issued, _returned, quantity) in ledger.get("rentals", {}).items():
        if not issued or issued > ledger["as_at"] or not any(a <= issued < b for a, b in spans):
            continue
        if key not in names:
            # A narrower source with known variant names is preferable to an incomplete ranking.
            return {}
        counts[names[key]] += quantity
    end = min(datetime.fromisoformat(ledger["as_at"]),
              datetime.fromisoformat(max(b for _, b in spans)) - timedelta(seconds=1))
    return {"tools": [{"name": name, "count": counts[name]} for name in sorted(counts, key=str.casefold)],
            "tools_from": min(a for a, _ in spans), "tools_through": end.isoformat(timespec="seconds")}


def _distinct_users(facts, windows):
    """Count source-identified people, ignoring how many accounts are visible to the reader."""
    records = (facts["hires"], facts["movements"], facts["draws"])
    profiles = _record_profiles(facts, facts.get("workers", ()))
    employers = defaultdict(set)
    for rows in (*records, facts.get("workers", ())):
        for row in rows:
            name, employer = _normal_holder(row)
            if employer:
                employers[name].add(employer)

    def identity(row):
        name, employer = pair = _normal_holder(row)
        first_word = name.strip("()").partition(" ")[0]
        if (unconfirmed_name(employer) or name == employer or name.endswith(" account")
                or first_word in {"anonymous", "anonymised", "anonymized", "redacted", "unidentified"}
                or name in {"walk in", "walk-in", "counter sales", "tool store", "toolstore"}):
            return None
        profile = _named_profile(row, profiles)
        if not profile or len(profiles[0][pair]) > 1:
            return None
        # A name alone cannot distinguish people with the same name at different employers.
        if profile[0] == "name" and len(employers[name]) > 1:
            return None
        return profile

    opening = facts.get("shift_opening_date")
    closing = facts.get("shift_closing_date")
    if facts.get("schedule") == NOVEMBER_SCHEDULE:
        opening = opening or NOVEMBER_ROUNDS[0]["start"]
        closing = closing or NOVEMBER_DEPARTURE
    if not opening and windows:
        opening = windows[0][0].date().isoformat()
    if not opening:
        return None

    visitors = set()
    for profile, stamp in observations(facts, facts, identity, dated_sources=True, elapsed_dates=True):
        try:
            local = datetime.fromisoformat(stamp)
            day = (local.astimezone(AEST) if local.tzinfo else local).date().isoformat()
        except (TypeError, ValueError):
            continue
        if profile and opening <= day and (not closing or day <= closing):
            visitors.add(profile)
    if visitors:
        return len(visitors)
    # Empty stock snapshots or absent names cannot establish no store activity.
    ledger = facts.get("shift_movement_archive") or {}
    if (any(records) or ledger.get("schedule") != facts.get("schedule") or ledger.get("version") != 1
            or ledger.get("consumable_partial_source") is not False or ledger.get("excluded") != 0
            or ledger.get("consumable_excluded") != 0 or ledger.get("rentals") != {}
            or ledger.get("consumable_lines") != {} or not ledger.get("as_at")):
        return None
    end = datetime.fromisoformat(ledger["as_at"]) + timedelta(seconds=1)
    if closing:
        end = min(end, datetime.fromisoformat(closing) + timedelta(days=1))
    start = datetime.fromisoformat(opening)
    if start < end and all(any(datetime.fromisoformat(a) <= start and datetime.fromisoformat(b) >= end
                               for a, b in ledger.get(key, ())) for key in ("windows", "consumable_windows")):
        return 0
    return None


def build(facts, person_name, *, all_workers=False):
    """Use the QR reports' attribution, source cutoff and completed calendar-day return rules."""
    groups = defaultdict(list)
    opening = facts.get("shift_opening_date") or ""
    for row in facts["movements"]:
        company = row.get("company")
        if not unconfirmed_name(company) and (row.get("start") or "") >= opening:
            groups[company].append(row)

    companies = []
    for company in sorted(groups, key=str.casefold):
        counts = summarise(facts, groups[company])["calendar_day"]
        if counts["eligible"]:
            companies.append({"company": company, **counts})

    holders = {(row.get("company"), person_name(row.get("hirer"))) for row in facts["hires"]}
    workers = [{"company": company, "name": worker, "active_days": counts["active_days"]}
               for (company, worker), counts in sorted(by_worker(facts, person_name).items())
               if not unconfirmed_name(company) and (all_workers or (company, worker) in holders)]
    windows = _periods(facts)
    if opening:
        first = datetime.fromisoformat(opening)
        windows = [(max(a, first), b) for a, b in windows if b >= first]
    return {"companies": companies, "workers": workers, "distinct_store_users": _distinct_users(facts, windows),
            "returns_from": windows[0][0].isoformat(timespec="seconds") if windows else "",
            "returns_through": windows[-1][1].isoformat(timespec="seconds") if windows else "",
            "worker_scope": "all_workers" if all_workers else "current_holders",
            "minimum": 5, "as_at": facts.get("transactions_asat") or None, **_tool_issues(facts)}
