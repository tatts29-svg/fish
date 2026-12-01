"""MMG consumables. SiteIQ sales, explicit credits, stock and qualified prior shutdowns."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re

import openpyxl

JOB = "MMG Dugald River"
SOURCE = "SiteIQ SALES_STOCK"
AEST = timezone(timedelta(hours=10))


def text(value):
    return str(value).strip() if value is not None else ""


def quantity(value):
    if isinstance(value, bool):
        return None
    try:
        raw = text(value)
        if "," in raw and not re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", raw):
            return None
        result = Decimal(raw.replace(",", ""))
    except InvalidOperation:
        return None
    return result if result.is_finite() and result >= 0 else None


def number(value):
    if value is None:
        return None
    return int(value) if value == value.to_integral_value() else float(value)


def total(values):
    return sum(values, Decimal(0)) if values and None not in values else None


def line(sku, rows):
    units = {text(row.get("UOM") or row.get("UNIT_OF_MEASURE")).casefold() for row in rows} - {""}
    barcodes = {text(row.get("SKU_BARCODE")) for row in rows} - {""}
    quantities = defaultdict(list)
    bins = defaultdict(set)
    stock = []
    for row in rows:
        sold, credit = quantity(row.get("SALES_QUANTITY")), quantity(row.get("RETURN_QUANTITY"))
        has_activity = any(text(row.get(k)) for k in ("COMPANY_NAME", "HIRER", "SALES_DATE", "RETURN_REASON"))
        if has_activity or sold or credit:
            quantities["issued"].append(sold)
            quantities["credited"].append(credit)
        else:
            stock.append(row)
            place = tuple(text(row.get(k)).casefold() for k in ("TOOLSTORE", "STORAGE_UNIT"))
            bins[place].add(quantity(row.get("AVAILABLE_QUANTITY")))
    def movement(measure, field):
        if quantities[measure]:
            return total(quantities[measure])
        return Decimal(0) if stock and all(quantity(row.get(field)) == 0 for row in stock) else None
    issued = movement("issued", "SALES_QUANTITY")
    credited = movement("credited", "RETURN_QUANTITY")
    # A store-wide balance can overlap its named bins. An unexplained change for
    # the same bin in one snapshot is also ambiguous.
    stock_total = None
    if bins and all(len(values) == 1 for values in bins.values()):
        stores = defaultdict(set)
        for store, location in bins:
            stores[store].add(location)
        ambiguous = (len(stores) > 1 and "" in stores) or any("" in locs and len(locs) > 1 for locs in stores.values())
        if not ambiguous:
            stock_total = total([next(iter(values)) for values in bins.values()])
    if len(units) > 1:
        issued = credited = stock_total = None
    title = next((text(r.get("SKU_DESCRIPTION")) for r in stock + rows if text(r.get("SKU_DESCRIPTION"))), sku)
    unit = next(iter(units), "") if len(units) < 2 else None
    return {"sku": sku, "name": title, "unit": unit, "product_barcode": next(iter(barcodes)) if len(barcodes) == 1 else "",
            "available_for_mmg": number(stock_total), "issued": number(issued), "credited": number(credited),
            "net": number(issued - credited) if issued is not None and credited is not None else None,
            "history": [], "average_issued": None, "average_shuts": 0, "average_net": None, "net_shuts": 0}


def summarise_rows(sales_rows):
    """Collapse one complete SALES_STOCK snapshot to SKU-level non-personal figures."""
    groups = defaultdict(list)
    for row in sales_rows:
        sku = text(row.get("SKU_NUMBER"))
        if sku:
            groups[sku].append(row)
    return sorted((line(sku, group) for sku, group in groups.items()), key=lambda r: (r["name"].casefold(), r["sku"]))


def local_time(value):
    when = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    return when.astimezone(AEST).replace(tzinfo=None) if when.tzinfo else when


def product_description(name):
    """Remove MMG catalogue tags while keeping dimensions, quantities and model numbers."""
    name = " ".join(text(name).casefold().split())
    name = re.sub(r"^mmg[\s,.]+", "", name)
    name = re.sub(r"(?:[\s,.]+2mmg20\d{2}|20\d{2}mmg|mmg20\d{2}|[\s,.]+mmg)$", "", name)
    name = re.sub(r"\bclr\b", "clear", name.strip().rstrip(","))
    return re.sub(r"\s*([,/])\s*", r"\1", name)


def material_number(barcode):
    """A job/year prefix may change. Require the full eight-digit material number."""
    match = re.fullmatch(r"(?:20\d{2}MMG|MMG)?(1\d{7})(?:MMG)?", text(barcode).upper())
    return match[1] if match else ""


# Reviewed alternate wordings on the original full Sales Stock exports. This
# table is keyed by the complete MMG material number; words alone cannot use it.
_MATERIAL_NAMES = {
    "10097512": ("filter,particulate,p2,2pk,2125,3m", "filter,respirator,disc,pk/2"),
    "10097463": ("goggles,u/sonic,clear,9302.345,uvex", "goggles,indust,se9302-345"),
    "10460266": ("sweatband,hardhat,replacement,3m,ta094 v", "sweatband,hardhat,replacement,3m,ta094"),
}
for _size, _material in ((6, "10097478"), (7, "10097476"), (8, "10097477"), (9, "10097479"), (12, "10097482")):
    _MATERIAL_NAMES[_material] = (f"gumboots,pvc style 024,sz {_size},blundstone", f"gumboots,pvc,sz {_size}")


def specification(name):
    """Allow equivalent wording while retaining model, size, colour, pack and material."""
    words = {"hndl":"handle", "ss":"stainless steel", "rows":"row", "sz":"size"}
    name = re.sub(r"\b(hndl|ss|rows|sz)\b", lambda m: words[m[0]], product_description(name))
    name = re.sub(r"(?<=\d)\s+(?=(?:mm|cm|ml|kg|tpi)\b)", "", name)
    fields = tuple(field.strip() for field in name.split(",") if field.strip())
    # Do not interchange dimensions that are distinguished by their position.
    ordered_sizes = tuple(field for field in fields if any(ch.isdigit() for ch in field))
    return (fields[0], tuple(sorted(fields[1:])), ordered_sizes) if fields else None


def description_matches(current, archived, existing_codes):
    """Grant at most one current SKU each historical source line, preferring exact evidence."""
    current_codes = {item["sku"] for item in current}
    old = [r for r in archived if r["name"] and r["name"] != r["sku"]]
    new_bars = Counter(material_number(r.get("product_barcode")) for r in current)
    old_bars = Counter(material_number(r.get("product_barcode")) for r in archived)
    matches, used = {}, set()

    def verified_material(row):
        material = material_number(row.get("product_barcode"))
        if material and old_bars[material] == new_bars[material] == 1:
            if product_description(row["name"]) in _MATERIAL_NAMES.get(material, ()):
                return material
        return None

    # A fall-back index must include occupied and duplicate rows on both sides:
    # another catalogue item with the same signature makes that evidence ambiguous.
    keys = [(lambda row: product_description(row["name"]), "description"),
            (lambda row: specification(row["name"]), "equivalent"),
            (verified_material, "barcode")]
    for key, method in keys:
        historic = defaultdict(list)
        for row in old:
            historic[key(row)].append(row)
        counts = Counter(key(item) for item in current)
        for item in current:
            sku = item["sku"]
            if sku in matches or sku in existing_codes:
                continue
            signature = key(item)
            candidates = historic.get(signature, ())
            if not signature or counts[signature] != 1 or len(candidates) != 1:
                continue
            other = candidates[0]
            if other["sku"] in used or other["sku"] in current_codes or item["unit"] is None or other["unit"] != item["unit"]:
                continue
            before = material_number(other.get("product_barcode"))
            after = material_number(item.get("product_barcode"))
            if before and after and before != after:
                continue
            strong_bar = before and before == after and old_bars[before] == new_bars[after] == 1
            matches[sku] = {"match_method":"barcode" if strong_bar else method,
                            "source_sku":other["sku"], "source_name":other["name"]}
            used.add(other["sku"])
    return matches


def shut_key(value):
    key = re.sub(r"[^a-z0-9]+", "-", text(value).casefold()).strip("-")
    return re.sub(r"\bjul\b", "july", key) if re.fullmatch(r"jul-\d{4}", key) else key


def dated_day(header, year):
    try:
        return datetime.strptime(f"{header} {year}", "%a %d %b %Y").date().isoformat()
    except ValueError:
        return ""


TRANSACTION_SOURCE = "SiteIQ TRANSACTIONS · recorded consumable issues"
TRANSACTION_SHEETS = ("TRANSACTION_CHARGES", "TRANSACTION_WITHOUT_CHARGES", "CUSTOMER_CONTRACTOR_EQUIP")
# The source labels differ between SiteIQ's schedule and the job's Min Max workbook.
USAGE_PERIOD_LABELS = {"may shutdown 2025": "May 2025",
                       "mmg shutdown 2026 february-march": "Feb-Mar 2026",
                       "mmg shutdown july 2026": "July 2026",
                       "outm2303 - june shutdown 2023": "Jun-Jul 2023"}


def transaction_observations(book, label, schedule, start, end, pulled):
    """Return only anonymous, identifiable positive issues from one verified MMG export.

    A movement can appear in both zero-charge and customer-equipment sheets.
    A contradictory or unidentifiable consumable line cannot establish SKU
    quantities for that window. The separate rental analysis can still proceed.
    """
    from utilisation import stamp
    references = iter(book["REFERENCE_INFO"].values)
    header, ref = next(references, ()), next(references, ())
    meta = dict(zip(header, ref))
    if text(meta.get("PROJECT SCHEDULE")) != schedule:
        return None
    bounds = text(meta.get("REPORT_PERIOD")).split(" - ")
    if len(bounds) != 2:
        return None
    try:
        lo, hi = [datetime.strptime(v.strip(), "%d/%m/%Y %H:%M:%S") for v in bounds]
    except ValueError:
        return None
    first, last = max(start, lo), min(end, hi, pulled)
    if first >= last:
        return None
    movements = {}
    descriptions = {}
    units = defaultdict(set)
    for sheet in TRANSACTION_SHEETS:
        if sheet not in book:
            continue
        rows = iter(book[sheet].values)
        fields = next(rows, ())
        for values in rows:
            row = dict(zip(fields, values))
            if text(row.get("PRODUCT_CATEGORY")).casefold() != "consumable":
                continue
            when = stamp(row.get("TRAN_START_DATE"), row.get("TRAN_START_TIME"))
            if when is not None and not first <= when <= last:
                continue
            tx = text(row.get("TRANSACTION_ID"))
            sku = text(row.get("SKU/ITEM_NUMBER"))
            qty = quantity(row.get("QUANTITY"))
            if not tx or not sku or when is None or qty is None:
                return None
            item = (sku, qty, when)
            if tx in movements and movements[tx] != item:
                return None
            movements[tx] = item
            description = text(row.get("SKU/ITEM DESCRIPTION"))
            if description:
                descriptions.setdefault(sku, description)
            unit = text(row.get("UOM") or row.get("UNIT_OF_MEASURE")).casefold()
            if unit:
                units[sku].add(unit)
    issued = defaultdict(Decimal)
    events = defaultdict(int)
    shift_days = set()
    for sku, qty, when in movements.values():
        if qty > 0:
            issued[sku] += qty
            events[sku] += 1
            shift_days.add((when - timedelta(hours=5)).date())
    if not issued or any(len(group) > 1 for group in units.values()):
        return None
    label = USAGE_PERIOD_LABELS.get(schedule.casefold(), label)
    return {"id": shut_key(label), "label": label, "source": TRANSACTION_SOURCE, "status": "partial",
            "start": (first - timedelta(hours=5)).date().isoformat(),
            "end": (last - timedelta(hours=5)).date().isoformat(), "as_at": pulled.isoformat(),
            "first_observed": min(shift_days).isoformat(), "last_observed": max(shift_days).isoformat(),
            "days_observed": len(shift_days), "issue_entries": sum(events.values()),
            "rows": [{"sku": sku, "name": descriptions.get(sku, sku), "unit": next(iter(units[sku]), ""),
                      "issued": number(issued[sku]), "issue_entries": events[sku]} for sku in sorted(issued)]}


def add_source(periods, key, meta, values):
    if key in periods:
        prior, prior_values = periods[key]
        older = prior.pop("_additional_values", [])
        prior.pop("additional_sources", None)
        meta["_additional_values"] = [(prior, prior_values), *older]
        meta["additional_sources"] = [period for period, _ in meta["_additional_values"]]
    periods[key] = (meta, values)


def include_transaction_history(periods, interval_history, cutoff):
    for entry in interval_history:
        snapshot = entry.get("consumable_observations")
        if not snapshot or snapshot.get("source") != TRANSACTION_SOURCE or snapshot.get("status") != "partial":
            continue
        if not snapshot.get("end") or date.fromisoformat(snapshot["end"]) >= cutoff:
            continue
        values = {row["sku"]: (row["unit"], quantity(row["issued"])) for row in snapshot["rows"]}
        meta = {k: v for k, v in snapshot.items() if k != "rows"}
        meta["_products"] = [{k: row.get(k) for k in ("sku", "name", "unit", "issued", "issue_entries")}
                             for row in snapshot["rows"]]
        add_source(periods, snapshot["id"], meta, values)


def observed_history(path, cutoff):
    """The workbook represents draws for observed shifts, with zero-filled rows for today's catalogue."""
    if not path or not Path(path).is_file():
        return {}
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    periods = {}
    try:
        if "Min Max" not in book or not text(book["Min Max"]["A1"].value).upper().startswith("MMG CONSUMABLES"):
            return periods
        for title in book.sheetnames:
            if not title.endswith(" Daily"):
                continue
            label = title[:-6]
            year = re.search(r"\b(20\d\d)\b", label)
            if not year:
                continue
            rows = book[title].iter_rows(min_row=5, values_only=True)
            header = list(next(rows, ()))
            if header[:2] != ["SKU", "Line"] or "Total" not in header:
                continue
            end = header.index("Total")
            dates = [dated_day(cell, year[1]) for cell in header[2:end]]
            if not dates or not all(dates) or max(dates) >= cutoff.isoformat():
                continue
            period = {"id": shut_key(label), "label": label, "status": "partial", "source": f"MMG Min Max · {title}",
                      "days_observed": len(set(dates)), "first_observed": min(dates), "last_observed": max(dates),
                      "start": "", "end": "", "as_at": ""}
            values, printed_totals = {}, []
            for row in rows:
                sku = text(row[0])
                if not sku:
                    if text(row[1]).casefold() == "total":
                        gross = quantity(row[end])
                        dated_total = total([quantity(cell) for cell in row[2:end]])
                        printed_totals.append(gross if gross == dated_total else None)
                    continue
                # build_minmax produces a zero even when an old stock line was
                # absent. Only a positive observed draw proves the line existed.
                q = quantity(row[end])
                if q is not None and q > 0:
                    values[sku] = ("", q)
            # Retain only the workbook's explicit, independently reconcilable
            # store total for the observed dates. This remains partial evidence.
            if len(printed_totals) == 1 and printed_totals[0] == sum(q for _, q in values.values()):
                period["observed_gross"] = number(printed_totals[0])
            periods[period["id"]] = (period, values)
        return periods
    finally:
        book.close()


def archive_history(path, current_schedule, cutoff, periods, warnings):
    if not path or not Path(path).is_file():
        return {}
    try:
        archive = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(archive, dict) or archive.get("job") != JOB or not isinstance(archive.get("shuts", []), list):
            raise ValueError
    except (OSError, ValueError):
        warnings.append("The historical usage file could not be verified for MMG Dugald River.")
        return {}
    candidates = defaultdict(list)
    for entry in archive.get("shuts", []):
        try:
            label, schedule, source = (text(entry[k]) for k in ("label", "schedule", "source"))
            canonical = USAGE_PERIOD_LABELS.get(schedule.casefold())
            key = shut_key(canonical or entry["id"])
            if not key or not schedule or not source or not label or not isinstance(entry["rows"], list):
                raise ValueError
            if entry.get("job", JOB) != JOB or schedule.casefold() == current_schedule.casefold():
                continue
            status = entry.get("status")
            pulled = local_time(entry["as_at"])
            start, end = (date.fromisoformat(entry[k]) if entry.get(k) else None for k in ("start", "end"))
            if status not in ("complete", "partial"):
                continue
            if start and end and (start > end or end >= cutoff):
                raise ValueError
            if status == "complete" and (not start or not end or pulled.date() <= end):
                raise ValueError
            if status == "partial" and pulled.date() >= cutoff and not (end and end < cutoff):
                continue
            values = {}
            catalogue = {}
            for row in entry["rows"]:
                sku = text(row["sku"])
                if not sku or sku in values:
                    raise ValueError
                unit = text(row.get("unit")).casefold() if row.get("unit") is not None else None
                issued = quantity(row.get("issued"))
                values[sku] = (unit, issued)
                if source.startswith(SOURCE):
                    credited = quantity(row.get("credited"))
                    count = quantity(row.get("issue_entries"))
                    catalogue[sku] = {"sku": sku, "name": text(row.get("name")) or sku,
                                      "product_barcode": text(row.get("product_barcode")),
                                      "unit": unit, "issued": number(issued), "credited": number(credited),
                                      "net": number(issued - credited) if issued is not None and credited is not None else None,
                                      "issue_entries": int(count) if count is not None and count == int(count) else None}
            period = {"id": key, "label": canonical or label, "status": status, "source": source,
                      "start": start.isoformat() if start else "", "end": end.isoformat() if end else "", "as_at": pulled.isoformat(),
                      "days_observed": None, "first_observed": "", "last_observed": ""}
            if catalogue:
                period["_products"] = [catalogue[sku] for sku in sorted(catalogue)]
            candidates[key].append((schedule.casefold(), period, values))
        except (KeyError, AttributeError, TypeError, ValueError):
            warnings.append("A historical shutdown record lacks consistent scope, dates or SKU evidence.")
    schedule_keys = defaultdict(set)
    for key, pulls in candidates.items():
        for schedule, _, _ in pulls:
            schedule_keys[schedule].add(key)
    for key, pulls in candidates.items():
        schedules = {schedule for schedule, _, _ in pulls}
        windows = {(p["start"], p["end"]) for _, p, _ in pulls if p["start"] and p["end"]}
        if len(schedules) != 1 or len(windows) > 1 or any(len(schedule_keys[s]) > 1 for s in schedules):
            warnings.append("Conflicting shutdown identities or dates were excluded from the previous-shutdown average.")
            continue
        # An explicitly complete closeout is stronger than a later extract
        # marked partial. Same-period snapshots always replace, never add.
        pulls = [record for record in pulls if record[1]["status"] == "complete"] or pulls
        latest = max(p["as_at"] for _, p, _ in pulls)
        matches = [(p, vals) for _, p, vals in pulls if p["as_at"] == latest]
        if any(vals != matches[0][1] or p.get("_products") != matches[0][0].get("_products") for p, vals in matches):
            warnings.append("Two historical snapshots disagree at the same time and were excluded from the average.")
            continue
        meta, values = matches[0]
        add_source(periods, key, meta, values)
    return archive.get("current_closeout") or {}


def build(rows, sales_ref, expected_schedule, current_start, minmax=None, archive=None, closeout_after=None, *, interval_history=()):
    warnings = []
    schedule = text(sales_ref.get("schedule"))
    pulled = sales_ref.get("requested")
    items = []
    if expected_schedule and schedule.casefold() == expected_schedule.casefold():
        items = summarise_rows(rows)
        if any(not text(row.get("SKU_NUMBER")) for row in rows):
            warnings.append("A sales stock row is missing its SKU number and could not be assigned.")
    else:
        warnings.append("The sales export's MMG project schedule could not be verified.")
    if not archive and minmax:
        archive = Path(minmax).with_name("consumable_usage_history.json")
    periods = observed_history(minmax, current_start)
    include_transaction_history(periods, interval_history, current_start)
    approval = archive_history(archive, expected_schedule, current_start, periods, warnings)
    status = "provisional"
    if isinstance(approval, dict) and items and pulled and closeout_after and approval.get("schedule") == schedule and approval.get("confirmed_by") == "Andrew Fisher":
        try:
            closed_at = local_time(approval["sales_as_at"])
            if closed_at == local_time(pulled) and closed_at >= local_time(closeout_after):
                status = "final"
        except (KeyError, TypeError, ValueError):
            warnings.append("The closeout confirmation has no valid sales snapshot time.")
    matches_by_period = {key: description_matches(items, meta.get("_products", ()), values)
                         for key, (meta, values) in periods.items()}
    sales_by_period = {key: {row["sku"]:row for row in meta.get("_products", ())}
                       for key, (meta, _) in periods.items() if meta["source"].startswith(SOURCE)}
    for item in items:
        qualified, net_usage = [], []
        for key, (meta, values) in periods.items():
            match = matches_by_period[key].get(item["sku"], {})
            source_sku = match.get("source_sku", item["sku"])
            matched = values.get(source_sku)
            sale = sales_by_period.get(key, {}).get(source_sku, {})
            old_material = material_number(sale.get("product_barcode"))
            new_material = material_number(item.get("product_barcode"))
            compatible = matched and item["unit"] is not None and matched[0] == item["unit"]
            if old_material and new_material and old_material != new_material:
                compatible = False
            amount = matched[1] if compatible else None
            credit = quantity(sale.get("credited")) if compatible else None
            use = amount is not None and meta["status"] == "complete"
            if use:
                qualified.append(amount)
            net = amount - credit if amount is not None and credit is not None else None
            if use and net is not None:
                net_usage.append(net)
            reading = {"id":meta["id"], "issued":number(amount), "credited":number(credit), "net":number(net),
                       "qualified":use, **match}
            for older, older_values in meta.get("_additional_values", []):
                prior = older_values.get(item["sku"])
                if prior and prior[0] == item["unit"]:
                    reading.setdefault("observations", []).append({
                        "source": older["source"], "issued": number(prior[1]),
                        "first_observed": older["first_observed"], "last_observed": older["last_observed"], "as_at": older["as_at"]})
            item["history"].append(reading)
        if qualified:
            item["average_shuts"] = len(qualified)
            item["average_issued"] = number(round(sum(qualified) / len(qualified), 2))
        if net_usage:
            item["net_shuts"] = len(net_usage)
            item["average_net"] = number(round(sum(net_usage) / len(net_usage), 2))
    product_sources = []
    for meta, _ in periods.values():
        meta.pop("_additional_values", None)
        for evidence in [meta, *meta.get("additional_sources", [])]:
            product_rows = evidence.pop("_products", None)
            if product_rows:
                details = {k: evidence[k] for k in ("id", "label", "source", "status", "start", "end", "as_at")}
                kind = "transactions" if evidence["source"] == TRANSACTION_SOURCE else "sales"
                product_sources.append({**details, "kind": kind, "rows": product_rows})
    product_sources.sort(key=lambda evidence: (evidence["end"] or evidence["as_at"][:10],
                                               evidence["kind"] == "sales"), reverse=True)
    return {"project": JOB, "source": SOURCE, "as_at": pulled.isoformat() if pulled else "",
            "status": status, "comparison_measure": "issued", "history": [p for p, _ in periods.values()],
            "rows": items, "product_sources": product_sources, "warnings": list(dict.fromkeys(warnings))}
