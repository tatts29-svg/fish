"""Import point-in-time readings from past Dugald River shutdowns without retaining identities."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re

from openpyxl import load_workbook

from historical_stock_readings import ARCHIVE, load_archive
from shutdown_history import JOB, SITE_NAMES, normal, write_archive
from variant_history import requested_time


SCHEDULES = {
    "outm2303 - june shutdown 2023": ("Jun-Jul 2023", "2023-06", "2023-07"),
    "outm2303 - november shutdown 2023": ("Nov 2023", "2023-11", "2023-11"),
}

# These original Rental Stock exports omit the project field. Their exact local
# timestamps, schedule and inventory were checked against the project-named On
# Hire exports and tool store. A shared schedule label alone is insufficient.
VERIFIED_RENTAL = {
    "016a52fca9561943606633483ac2a6fff9c096baa44039c8d54d78db61e5b016",
    "0737f5f8ba43564dc7656917a8a8ad3af59c8c3b2354c9de64ab7ee6a27ca0f3",
    "17ef16fbdf2b9f3e6106ee929fe7d290e39475c36a6821f1e491c28b07faaa21",
    "18ce6f8e137d27b9075e08c87eb9f8fd8437fc07ac49d5748fc687aea5fec18b",
    "3071e71d1c3675f192e62352da25841b7e3cf450e7a22292a68c6866634aca1a",
    "44153748ade5bf6d863c83fe04a89943a03217bb61410db9d54ae4ad78a6f596",
    "493480f754d9172a3fef606106f3fe48f50592f4d0c57a42f985db700088fda7",
    "581f3bc41bcd2a5191267f5b1a4dd43b83a9057353fbd5d0a59be918e4b42b99",
    "666159183c41f86d87c5e6e261033a32a36c237024eafccfa5228a816e30a6c4",
    "6c196dde9eba420959d305253f4ff654c37b88acbd440715b20ff312d0c8ce1a",
    "9228eda3feb6dbe259ddff0cd7543367c7c9e9cbe02c35920601ecfa55f11f89",
    "c981a9df6260e5c80fb56abaf6401ec9a7e0d7df0503cb84e99410549acd6a73",
    "e049c7cbdfbeecb4ee4c3c6c0bd157a670a4831cf9d4224e12e0bdd874aeff29",
    "f00bd226c796c63f703e189017e36a2d1e8efe311f081d6858bfb98182861cef",
    "17ff97e226e3d7aaf39702b1c1774d338cfab64b6e454aae331757bba0c94655",
}
OWNER_NAMES = {"coates": "Coates", "mmg australia limited": "MMG",
               "zini8488 - mmg australia limited": "MMG", "mmg": "MMG"}
STATUS_NAMES = {s.casefold(): s for s in ("Available for Hire", "On Hire", "Awaiting Arrival", "Failed Baseplan")}


def identify(book, path):
    kinds = set(book.sheetnames) - {"REFERENCE_INFO"}
    if len(kinds) != 1 or not kinds <= {"ON_HIRE", "RENTAL_STOCK"} or "REFERENCE_INFO" not in book.sheetnames:
        raise ValueError("Choose one historical Rental Stock or On Hire export with its SiteIQ reference sheet.")
    kind = kinds.pop()
    rows = iter(book["REFERENCE_INFO"].values)
    headings = [normal(v).replace("_", " ") for v in next(rows, ())]
    values = [r for r in rows if any(r)]
    allowed = {"project", "project schedule", "requested by", "requested date/time (local time)", "hirer"}
    if (len(values) != 1 or len(set(headings)) != len(headings) or set(headings) - allowed
            or not {"project schedule", "requested date/time (local time)"} <= set(headings)):
        raise ValueError("Historical stock readings require one dated SiteIQ reference and identifiable export scope.")
    ref = dict(zip(headings, values[0]))
    schedule = str(ref["project schedule"] or "").strip()
    key = normal(schedule)
    site = normal(ref.get("project"))
    spec = SCHEDULES.get(key)
    # Accept a site-named original when the September shutdown can be read from
    # the workbook itself. No observation exists until such a source arrives.
    if spec is None and site in SITE_NAMES and re.fullmatch(
            r"(?:outm[0-9]+\s*[-–]\s*)?(?:mmg(?: dugald river(?: mine)?)? )?"
            r"(?:(?:sep|sept|september) shutdown 2023|shutdown (?:sep|sept|september) 2023|(?:sep|sept|september) 2023 shutdown)", key):
        spec = ("Sep 2023", "2023-09", "2023-09")
    if spec is None:
        raise ValueError("This schedule has no verified historical Dugald River stock archive.")
    label, first_month, last_month = spec
    stamp = requested_time(book)
    if not first_month <= stamp.strftime("%Y-%m") <= last_month:
        raise ValueError("The stock export must have been taken during this historical shutdown's reporting months.")
    if site not in SITE_NAMES and (site or kind != "RENTAL_STOCK" or sha256(Path(path).read_bytes()).hexdigest() not in VERIFIED_RENTAL):
        raise ValueError("This file does not establish a verified MMG Dugald River project.")
    if (kind == "ON_HIRE" or "hirer" in ref) and normal(ref.get("hirer")) != "all":
        raise ValueError("Choose a stock export covering all hirers in the schedule.")
    return kind, label, schedule, stamp.isoformat(timespec="seconds")


def aggregate(sheet, kind):
    rows = iter(sheet.values)
    columns = [str(v or "").strip().upper() for v in next(rows, ())]
    rental = kind == "RENTAL_STOCK"
    owner_field = "OWNER" if rental else "ITEM_OWNER"
    fields = {"ITEM_NUMBER", "PRODUCT_VARIANT", owner_field}
    if rental:
        fields.add("ITEM_STATUS")
    if not fields <= set(columns) or len(columns) != len(set(columns)):
        raise ValueError("The historical stock list needs asset, product variant, owner and applicable status fields.")
    assets = {}
    count = 0
    for values in rows:
        if not any(v is not None and v != "" for v in values):
            continue
        count += 1
        row = dict(zip(columns, values))
        item = str(row["ITEM_NUMBER"] or "").strip()
        if not item:
            raise ValueError("A historical row has no item number. Its unique asset count cannot be verified.")
        owner = OWNER_NAMES.get(normal(row[owner_field]), "Other owner" if row[owner_field] else "Owner unrecorded")
        variant = " ".join(str(row.get("PRODUCT_VARIANT") or "Variant unrecorded").split())
        status = "On Hire"
        if rental:
            value = normal(row["ITEM_STATUS"])
            status = STATUS_NAMES.get(value, "Other status" if value else "Status unrecorded")
        fact = owner, variant, status
        if item in assets and assets[item] != fact:
            raise ValueError("Conflicting states for an asset in this export prevent a reliable historical count.")
        assets[item] = fact
    owners, variants, states = {}, {}, Counter()
    for owner, variant, status in assets.values():
        owners.setdefault(owner, Counter())[status] += 1
        variants.setdefault((owner, variant), Counter())[status] += 1
        states[status] += 1

    def totals(counts):
        return {"on": counts["On Hire"] if (not rental or count) else None,
                "fleet": sum(counts.values()) if rental and count else None,
                "available": counts["Available for Hire"] if rental and count else None}

    return {"rows": count, "duplicates": count - len(assets), **totals(states), "statuses": dict(sorted(states.items())),
            "owners": [{"owner": name, **totals(g)} for name, g in sorted(owners.items())],
            "variants": [{"owner": owner, "variant": variant, **totals(g)}
                         for (owner, variant), g in sorted(variants.items())]}


def import_snapshot(path, data_dir):
    """Called under the portal build lock. Replays and matching companion sources are safe."""
    book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        kind, label, schedule, as_at = identify(book, path)
        source = aggregate(book[kind], kind)
    finally:
        book.close()
    dest = Path(data_dir) / ARCHIVE
    archive = load_archive(dest) if dest.exists() else {"schema": 1, "job": JOB, "periods": []}
    period = next((p for p in archive["periods"] if normal(p["schedule"]) == normal(schedule)), None)
    if period is None:
        period = {"label": label, "schedule": schedule, "observations": []}
        archive["periods"].append(period)
    scope = "exported_schedule"
    point = next((p for p in period["observations"] if p["as_at"] == as_at and p["scope"] == scope), None)
    if point is None:
        point = {"as_at": as_at, "scope": scope, "sources": {}}
        period["observations"].append(point)
    old = point["sources"].get(kind)
    if old is not None and old != source:
        raise ValueError("Two exports of the same type and minute disagree. The saved observation was preserved.")
    if old is None:
        point["sources"][kind] = source
        period["observations"].sort(key=lambda p: p["as_at"])
        archive["periods"].sort(key=lambda p: p["observations"][0]["as_at"])
        write_archive(dest, archive)
    return {"changed": old is None, "kind": kind, "label": label, "schedule": schedule, "as_at": as_at,
            "scope": scope, "fleet": source["fleet"], "on": source["on"], "available": source["available"]}
