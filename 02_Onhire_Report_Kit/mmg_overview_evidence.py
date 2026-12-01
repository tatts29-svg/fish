"""Fee-free shutdown aggregates for the signed-in MMG Overview."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from onhire_record import unconfirmed_name
from rental_return_patterns import _periods, summarise
from store_frequency import by_worker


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
    return {"companies": companies, "workers": workers,
            "returns_from": windows[0][0].isoformat(timespec="seconds") if windows else "",
            "returns_through": windows[-1][1].isoformat(timespec="seconds") if windows else "",
            "worker_scope": "all_workers" if all_workers else "current_holders",
            "minimum": 5, "as_at": facts.get("transactions_asat") or None, **_tool_issues(facts)}
