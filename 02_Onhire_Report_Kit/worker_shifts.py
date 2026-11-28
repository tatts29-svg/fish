"""Date-scoped worker roster or recent tool-issue shifts in Queensland local time."""
from collections import defaultdict
from datetime import timedelta

from onhire_record import unconfirmed_name
from rental_return_patterns import _bounds, _periods, holder_movements


def unconfirmed():
    return dict(source="unconfirmed", shift=None, shift_date=None, issued_at=None,
                day_shifts=0, night_shifts=0, sample=0)


def pickup_shift_at(stamp):
    # The tool counter's pickup window begins half an hour before duty handover.
    shifted = stamp - timedelta(hours=5, minutes=30)
    return shifted.date().isoformat(), "day" if shifted.hour < 12 else "night"


def last_issue_evidence(facts, hires, movements):
    """Inputs must already belong to one unambiguous worker at this job."""
    result = unconfirmed()
    cutoff = _bounds(facts.get("rental_pulled_at") or facts.get("asat"))
    if not cutoff:
        return result
    opening = _bounds(facts.get("shift_opening_date"))
    periods = _periods(facts)
    shifts = {}
    for rows, transaction in ((hires, False), (movements, True)):
        for row in rows:
            if transaction:
                day, clock = row.get("start"), row.get("start_time")
            else:
                day, clock = row.get("date"), row.get("issue_clock") or row.get("time")
            if not day or not clock:
                continue
            iso = f"{day}T{clock}"
            stamp = _bounds(iso)
            if not stamp or stamp[0] > cutoff[1] or (opening and stamp[0] < opening[0]):
                continue
            if transaction and not any(start <= stamp[0] <= end for start, end in periods):
                continue
            key = pickup_shift_at(stamp[0])
            # Repeat visits, multiple assets and the same issue appearing in
            # both sources support a single operating shift.
            if key not in shifts or iso > shifts[key]:
                shifts[key] = iso
    if not shifts:
        return result
    recent = sorted(shifts, key=shifts.get)[-6:]
    latest = recent[-1]
    total = len(recent)
    days = sum(shift == "day" for _, shift in recent)
    supporting = days if latest[1] == "day" else total-days
    source = "pattern" if total >= 3 and supporting * 4 >= total * 3 else "last_issue"
    return dict(source=source, shift=latest[1], shift_date=latest[0], issued_at=shifts[latest],
                day_shifts=days, night_shifts=total-days, sample=total)


def annotate(facts, person_name, roster=None):
    """Persist only display-safe evidence on current held assets for their scoped reports."""
    groups = holder_movements(facts, person_name)
    held = defaultdict(list)
    for row in facts["hires"]:
        held[row["company"], person_name(row["hirer"])].append(row)
    assignments = roster(facts, groups) if roster else {}
    for key, rows in held.items():
        value = unconfirmed()
        if key in groups and not any(unconfirmed_name(label) for label in key):
            value = last_issue_evidence(facts, rows, groups[key][1])
            if key in assignments:
                shift_date, shift = assignments[key]
                value.update(source="roster", shift=shift, shift_date=shift_date)
        for row in rows:
            row["shift_evidence"] = value
