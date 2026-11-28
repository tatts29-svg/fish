"""Private historical movement evidence for previously verified Dugald River schedules."""
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from consumable_usage import number, quantity
from qr_facts import event_key, text
from upload_policy import MMG_PROJECT, MMG_SCHEDULE
from utilisation import stamp

FILTERS = ("INVOICED_CUSTOMER", "CONTRACTOR", "HIRER", "TOOL_STORE")
SHEETS = ("TRANSACTION_CHARGES", "TRANSACTION_WITHOUT_CHARGES", "CUSTOMER_CONTRACTOR_EQUIP")
MISSING = {"", "-", "n/a", "unknown", "unassigned", "not recorded"}


def _timestamp(day, clock):
    value = stamp(day, clock)
    if value:
        precision = "minutes" if str(clock).count(":") == 1 else "seconds"
        return value.date().isoformat(), value.time().isoformat(timespec=precision)
    if not clock and day:
        value = stamp(day, "00:00")
        if value:
            return value.date().isoformat(), ""
    return "", ""


def _inside(date, clock, first, last):
    if not date:
        return False
    lo = datetime.fromisoformat(date + "T" + (clock or "00:00:00"))
    extra = 86399 if not clock else (59 if len(clock) == 5 else 0)
    return first <= lo and lo + timedelta(seconds=extra) <= last


def project_transactions(book, schedule, pulled, company_name):
    """Call only after the importer has independently verified the schedule/site."""
    if not schedule or schedule == MMG_SCHEDULE or "REFERENCE_INFO" not in book:
        return None
    rows = iter(book["REFERENCE_INFO"].values)
    headings = [text(v).upper() for v in next(rows, ())]
    refs = [dict(zip(headings, row)) for row in rows if any(row)]
    if not refs or not set(FILTERS).issubset(headings):
        return None
    if any(text(r.get("PROJECT SCHEDULE")) != schedule or any(text(r.get(k)) for k in FILTERS) for r in refs):
        return None
    periods = {text(r.get("REPORT_PERIOD")) for r in refs}
    if len(periods) != 1:
        return None
    try:
        first, last = (datetime.strptime(t, "%d/%m/%Y %H:%M:%S") for t in periods.pop().split(" - "))
    except ValueError:
        return None
    if last <= first or pulled < first:
        return None
    last = min(last, pulled)
    events, disputed = {}, set()
    for name in SHEETS:
        if name not in book:
            continue
        sheet = book[name]
        if hasattr(sheet, "reset_dimensions"):
            sheet.reset_dimensions()
        rows = iter(sheet.values)
        cols = next(rows, ())
        for values in rows:
            row = dict(zip(cols, values))
            kind = text(row.get("PRODUCT_CATEGORY")).casefold()
            tx, item = text(row.get("TRANSACTION_ID")), text(row.get("SKU/ITEM_NUMBER"))
            if kind not in ("rental", "consumable") or not tx or not item:
                continue
            key = event_key(tx, item)
            raw, who = text(row.get("EMPLOYER_NAME")), text(row.get("HIRER_NAME"))
            company = text(company_name(raw)) if raw.casefold() not in MISSING else ""
            qty = quantity(row.get("QUANTITY"))
            if company.casefold() in MISSING or who.casefold() in MISSING or not qty:
                disputed.add(key)
                continue
            subject = dict(company=company, employer=raw, hirer=who, hirer_id=text(row.get("HIRER_ID")))
            start, clock = _timestamp(row.get("TRAN_START_DATE"), row.get("TRAN_START_TIME"))
            desc = text(row.get("SKU/ITEM DESCRIPTION")) or item
            if kind == "consumable":
                if not _inside(start, clock, first, last):
                    disputed.add(key)
                    continue
                fact = dict(subject, name=desc, quantity=number(qty), date=start, time=clock,
                            returned=0, return_date="", return_time="")
            else:
                end, endclock = _timestamp(row.get("TRAN_END_DATE"), row.get("TRAN_END_TIME"))
                if not start or (end and (end < start or (end == start and clock and endclock and endclock < clock))):
                    disputed.add(key)
                    continue
                if not (_inside(start, clock, first, last) or _inside(end, endclock, first, last)):
                    continue
                due, _ = _timestamp(row.get("EXPECTED_RETURN_DATE") or row.get("DUE_DATE"), None)
                fact = dict(subject, item=item, name=desc, start=start, start_time=clock, end=end, end_time=endclock,
                            due=due, event_key=key)
            value = (kind, fact)
            if key in events and events[key] != value:
                disputed.add(key)
            events[key] = value
    clean = [events[k] for k in sorted(events.keys() - disputed)]
    if not clean:
        return None
    earliest, latest = (v.isoformat(timespec="seconds") for v in (first, last))
    movements = [r for kind, r in clean if kind == "rental"]
    draws = [r for kind, r in clean if kind == "consumable"]
    source = pulled.isoformat(timespec="minutes")
    return dict(schema=1, project=MMG_PROJECT, schedule=schedule, transaction_only=True, asat="", sales_asat="",
                transactions_asat=source, consumable_issues_asat=source, period_start=earliest, period_end=latest,
                transaction_periods=[dict(start=earliest, end=latest)], hires=[], draws=draws, movements=movements,
                workers=_workers([*draws, *movements]))


def _workers(rows):
    identities = {(r["hirer"], r["employer"], r.get("hirer_id", "")) for r in rows if r.get("hirer") and r.get("employer")}
    return [dict(hirer=who, employer=raw, hirer_id=pid) for who, raw, pid in sorted(identities)]


def save(data_dir, snapshot):
    if not snapshot:
        return False
    key = hashlib.sha256(snapshot["schedule"].encode()).hexdigest()
    folder = Path(data_dir) / "qr_history"
    folder.mkdir(mode=0o700, exist_ok=True)
    path = folder / (key + ".json")
    if path.is_file():
        old = json.loads(path.read_text(encoding="utf-8"))
        if old.get("project") != snapshot["project"] or old.get("schedule") != snapshot["schedule"] or old.get("schema") != 1:
            raise ValueError("The saved private shutdown history could not be verified.")
        if (old.get("transactions_asat", "") > snapshot["transactions_asat"] or
                old.get("period_start") and old["period_start"] < snapshot["period_start"] or
                old.get("period_end") and old["period_end"] > snapshot["period_end"]):
            return False
        if not old.get("transaction_only"):
            # Preserve any installed stock snapshot and its evidence for sales/credits.
            snapshot = {**old, **{key: snapshot[key] for key in ("transactions_asat","period_start","period_end","transaction_periods","movements")}}
            snapshot["workers"] = _workers([*snapshot["hires"], *snapshot["draws"], *snapshot["movements"]])
        if snapshot == old:
            return False
        if old.get("transactions_asat") == snapshot["transactions_asat"] and old.get("period_start") == snapshot["period_start"] and old.get("period_end") == snapshot["period_end"]:
            raise ValueError("The private transaction history disagrees with the previously recorded pull.")
    with NamedTemporaryFile(mode="w", dir=folder, encoding="utf-8", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(snapshot, handle, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return True
