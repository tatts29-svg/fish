"""Validate or import a completed MMG Equipment Inspection Register workbook.

Run with the workbook path to validate locally. Add --portal URL --user NAME to
check the signed-in register. Only --apply writes entries. Passwords are read
from the terminal or MMG_INSPECTION_PASSWORD. An interrupted run can be repeated.
"""
import argparse
import base64
from collections import defaultdict
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
import getpass
import http.client
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlencode, urlsplit
import uuid
from zipfile import BadZipFile

from openpyxl import load_workbook

SHEETS = {"Electrical": "electrical", "Height safety": "height", "Lifting": "lifting"}
# Earlier editions may include the retired category or omit one of the tracking sheets.
OPTIONAL_SHEETS = {"Radios": "radio", "Radio batteries": "radio_battery", "Battery gear": "battery", "Other equipment": "other"}
MARK = "Physical asset ID / engraving"
ITEM = "SiteIQ item number"
PRODUCT = "Product / stock code"
SERIAL = "Serial number"
BASELINE = "Serial number at download"
SERIAL_ALLOWED = "Serial number applies"
CORE = ("Inspection date", "Result", "Inspector")
DETAILS = ("Location checked", "Test type / readings", "Inspection findings", "Lifting / inspection details",
           "Manufacturer / model", "Date manufactured", "Date first used", "WLL from stock (t)", "Length from stock (m)")
INTENT = (*CORE, "Next due", "Test tag / certificate no.", "Action / notes",
          "Test type / readings", "Inspection findings", "Lifting / inspection details")
IDSPACE = uuid.UUID("e4fda682-cf88-46d7-aeb9-8f00722a2455")


def key(value):
    return " ".join(value.split()).casefold()


def asset_mark(owner, item, mark):
    """Earlier workbooks printed the Coates scan sticker in the asset number column."""
    if key(owner) == "coates" and key(mark).startswith(("coa~", "coa-")):
        if not item:
            raise ValueError("enter the Coates asset number shown on the equipment")
        return item
    return mark


def identifier(*parts):
    return str(uuid.uuid5(IDSPACE, json.dumps(parts, ensure_ascii=False)))


def cell_text(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    return "" if value is None else str(value).strip()


def iso_date(value):
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d %b %Y"):
        try:
            return datetime.strptime(value, pattern).date().isoformat()
        except ValueError:
            continue
    raise ValueError("enter a date as an Excel date, YYYY-MM-DD or DD/MM/YYYY")


def read_rows(file):
    source = open(file, "rb") if isinstance(file, (str, bytes, os.PathLike)) else nullcontext(file)
    with source as stream:
        return _read_stream(stream)


def _read_stream(stream):
    book = load_workbook(stream, read_only=True, data_only=False)
    prepared = []
    recorded = set()
    label = "Workbook"
    rows = None
    try:
        for sheet, category in {**SHEETS, **OPTIONAL_SHEETS}.items():
            label = sheet
            if sheet not in book:
                if sheet in OPTIONAL_SHEETS:
                    continue
                raise ValueError("missing register sheet")
            rows = book[sheet].iter_rows(min_row=4, values_only=True)
            headers = list(next(rows, ()))
            legacy_radio_sheet = category == "radio" and "Radio batteries" not in book
            legacy_electrical_sheet = category == "electrical" and SERIAL_ALLOWED not in headers
            required = {*CORE, "Next due", MARK, ITEM, PRODUCT, "Equipment description", "Owner",
                        "Test tag / certificate no.", "Action / notes"}
            if category != "radio_battery":
                required.add(SERIAL)
            if not required.issubset(headers) or len(set(headers)) != len(headers):
                raise ValueError("register headers differ from the MMG workbook")
            for line, values in enumerate(rows, 5):
                label = f"{sheet} row {line}"
                row = {h: cell_text(v) for h, v in zip(headers, values)}
                # Earlier exports may carry a serial column for individual battery packs.
                if (category == "radio_battery" or key(row.get(SERIAL_ALLOWED, "")) == "false"
                        or row.get("Equipment group") in ("Power-tool batteries", "Radio batteries")):
                    row[SERIAL] = ""
                    row.pop(BASELINE, None)
                inspection = any(row.get(h) for h in INTENT)
                serial_changed = BASELINE in row and row[BASELINE] != row[SERIAL]
                if not inspection and not serial_changed:
                    continue
                if any(v.startswith("=") for v in row.values()):
                    raise ValueError("enter literal values for this inspection")
                if serial_changed and not row[SERIAL]:
                    raise ValueError("enter the new serial number or restore the serial number at download")
                if not inspection:
                    if not (row[ITEM] or row[MARK]):
                        raise ValueError("a serial number needs an existing individual asset")
                    if any(len(row[h]) > 300 or "\x00" in row[h] for h in (SERIAL, BASELINE)):
                        raise ValueError("serial number exceeds the register's field limits")
                    asset = {"category": category, "physical_ref": asset_mark(row["Owner"], row[ITEM], row[MARK])}
                    if category == "other":
                        asset["description"] = row["Equipment description"]
                    if legacy_radio_sheet:
                        asset["legacy_radio_sheet"] = True
                    if legacy_electrical_sheet:
                        asset["legacy_electrical_description"] = row["Equipment description"]
                    prepared.append((label, row[ITEM], asset, {"serial": row[SERIAL], "previous_serial": row[BASELINE]}))
                    continue
                if any(not row[k] for k in CORE):
                    raise ValueError("inspection date, result and inspector are required")
                inspected = iso_date(row["Inspection date"])
                due = iso_date(row["Next due"]) if row["Next due"] else ""
                today = datetime.now(timezone(timedelta(hours=10))).date().isoformat()
                if inspected > today or (due and due < inspected):
                    raise ValueError("check the inspection date and next due date")
                result = row["Result"].lower()
                if result not in {"pass", "fail", "withdrawn"}:
                    raise ValueError("result must be Pass, Fail or Withdrawn")
                row[MARK] = asset_mark(row["Owner"], row[ITEM], row[MARK])
                if not (row[ITEM] or row[MARK]):
                    raise ValueError("enter a SiteIQ item number or an individual physical marking")
                if key(row["Owner"]) in {"mmg", "mmg australia limited"} and key(row[MARK]).startswith("zini"):
                    raise ValueError("enter the MMG engraving in the physical marking column")
                if row[MARK] and key(row[MARK]) == key(row[PRODUCT]):
                    raise ValueError("enter the individual marking separately from the product code")
                notes = [row["Action / notes"]] if row["Action / notes"] else []
                notes.extend(f"{h}: {row[h]}" for h in DETAILS if row.get(h))
                body = dict(inspected_on=inspected, due_on=due, inspector=row["Inspector"], result=result,
                            tag=row["Test tag / certificate no."], physical_ref=row[MARK], serial=row["Serial number"],
                            notes="\n".join(notes))
                if BASELINE in row:
                    body["previous_serial"] = row[BASELINE]
                asset = dict(category=category, description=row["Equipment description"], physical_ref=row[MARK],
                             serial=row["Serial number"], owner=row["Owner"],
                             location=row.get("Location checked") or row.get("Storage location in export", ""),
                             subtype=row.get("Register category") or row.get("Equipment group", ""), source_ref=row[PRODUCT])
                for field,value in {**asset, **body}.items():
                    if "\x00" in value or len(value) > (2400 if field == "notes" else 300):
                        raise ValueError(f"{field} exceeds the register's field limits")
                if legacy_radio_sheet:
                    asset["legacy_radio_sheet"] = True
                if legacy_electrical_sheet:
                    asset["legacy_electrical_description"] = row["Equipment description"]
                entry = (key(row[ITEM] or row[MARK]), inspected, key(body["inspector"]), key(body["tag"]))
                if entry in recorded:
                    raise ValueError("duplicate inspection for the same asset, date, inspector and tag")
                recorded.add(entry)
                prepared.append((label, row[ITEM], asset, body))
    except ValueError as exc:
        raise ValueError(f"{label}: {exc}") from exc
    finally:
        if rows is not None:
            rows.close()
        book.close()
    return prepared


def plan(rows, register, history):
    numbers, marks = defaultdict(set), defaultdict(set)
    assets = {a["id"]: a for a in register["assets"]}
    for asset in assets.values():
        if asset.get("source_ref") and not asset["id"].startswith("site:"):
            numbers[key(asset["source_ref"])].add(asset["id"])
        if asset.get("physical_ref"):
            marks[key(asset["physical_ref"])].add(asset["id"])
    product_ids = {key(s[f]) for s in register.get("stock_lines", ()) for f in ("source_ref","barcode") if s.get(f)}
    additions, events, seen, histories = {}, [], set(), {}
    serial_intents = {}
    for label, item, asset, body in rows:
        asset = dict(asset)
        legacy_radio_sheet = asset.pop("legacy_radio_sheet", False)
        legacy_electrical = asset.pop("legacy_electrical_description", "")
        mark = key(asset["physical_ref"])
        if mark in product_ids:
            raise ValueError(f"{label}: this marking belongs to a stock product")
        matches = numbers[key(item)] if item else (marks[mark] | numbers[mark])
        if asset["category"] == "other" and not matches:
            raise ValueError(f"{label}: this asset is outside the current equipment registers. "
                             "Enter eligible equipment on its named register sheet.")
        if len(matches) > 1 or (item and not matches):
            raise ValueError(f"{label}: could not uniquely match the rental item in this register")
        if matches:
            aid = next(iter(matches))
            register_asset = assets[aid]
            memberships = {register_asset['category'], *register_asset.get('registers', ())}
            if asset["category"] == "other":
                if (register_asset["category"] == "other"
                        or key(asset["description"]) != key(register_asset.get("description") or "")):
                    raise ValueError(f"{label}: the asset does not match the current equipment register")
                asset["category"] = register_asset["category"]
            if legacy_radio_sheet and 'radio_battery' in memberships:
                memberships.add('radio')
            if (item and legacy_electrical and key(legacy_electrical) == key(register_asset.get('description') or '')
                    and memberships.intersection({'battery', 'radio', 'radio_battery'})):
                memberships.add('electrical')
            if asset["category"] not in memberships or (mark and (marks[mark] | numbers[mark]) - {aid}):
                raise ValueError(f"{label}: the marking or category points to a different asset")
            if aid in additions and (key(additions[aid]["description"]) != key(asset["description"]) or
                                     key(additions[aid]["source_ref"]) != key(asset["source_ref"])):
                raise ValueError(f"{label}: this marking is used on another entry with different equipment details")
            if register_asset.get("serial_applicable") is False or 'radio_battery' in memberships:
                if "inspected_on" not in body:
                    continue
                body = {k: v for k, v in body.items() if k != "previous_serial"}
                body["serial"] = ""
            current_serial = register_asset.get("serial") or ""
            if "previous_serial" in body:
                if current_serial not in (body["previous_serial"], body["serial"]):
                    raise ValueError(f"{label}: the serial number has changed in the portal; download a fresh register")
                if serial_intents.setdefault(aid, body["serial"]) != body["serial"]:
                    raise ValueError(f"{label}: different serial numbers were entered for one asset across register sheets")
                if "inspected_on" not in body:
                    if current_serial != body["serial"]:
                        action = ("serial", aid)
                        if action not in seen:
                            events.append((label, dict(body, asset_id=aid, request_id=str(uuid.uuid4()))))
                            seen.add(action)
                    continue
            native_owner = assets[aid].get("owner") or asset["owner"]
            current = assets[aid].get("physical_ref") or ""
            if item:
                current = asset_mark(native_owner, item, current)
                body = dict(body, physical_ref=asset_mark(native_owner, item, body["physical_ref"]))
                mark = key(body["physical_ref"])
                if key(native_owner) == "coates" and mark and mark != key(item):
                    raise ValueError(f"{label}: check the Coates asset number against the SiteIQ item")
            current = key(current)
            # The rental item can be the default display reference until a distinct marking is recorded.
            if mark and current and current not in (mark, key(item)):
                raise ValueError(f"{label}: the register already has a different physical marking")
        else:
            if "inspected_on" not in body:
                raise ValueError(f"{label}: could not match the serial number to an existing individual asset")
            if not mark or not asset["description"]:
                raise ValueError(f"{label}: new equipment needs a physical marking and description")
            request = identifier("asset", mark)
            aid = "site:" + request
            additions[aid] = dict(asset, request_id=request)
            assets[aid] = asset
        body = {k: v for k, v in body.items() if k != "previous_serial"}
        if mark:
            marks[mark].add(aid)
        fingerprint = (aid, body["inspected_on"], key(body["inspector"]), key(body["tag"]))
        if fingerprint in seen:
            raise ValueError(f"{label}: duplicate inspection for the same asset, date, inspector and tag")
        seen.add(fingerprint)
        if aid not in histories:
            histories[aid] = [] if aid in additions else history(aid)
        existing = [e for e in histories[aid] if (e["inspected_on"],key(e["inspector"]),key(e.get("tag",""))) == fingerprint[1:]]
        if existing:
            if assets[aid].get("serial_applicable") is False or asset["category"] == "radio_battery":
                existing = [dict(e, serial="") for e in existing]
            if item:
                owner = assets[aid].get("owner") or asset["owner"]
                existing = [dict(e, physical_ref=asset_mark(owner, item, e.get("physical_ref") or "")) for e in existing]
            if any(all(e.get(k,"") == v for k,v in body.items()) for e in existing):
                continue
            raise ValueError(f"{label}: a different inspection already exists for this asset, date, inspector and tag")
        events.append((label, dict(body, asset_id=aid, request_id=identifier("inspection", *fingerprint))))
    return additions, events


def portal_api(url, user):
    u = urlsplit(url)
    if u.scheme != "https" or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ("","/"):
        raise ValueError("use the HTTPS origin of the MMG portal")
    password = os.environ.get("MMG_INSPECTION_PASSWORD") or getpass.getpass("MMG portal password: ")
    auth = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
    def call(path, body=None):
        conn = http.client.HTTPSConnection(u.hostname, u.port, timeout=30)
        try:
            conn.request("GET" if body is None else "POST", "/inspections/" + path,
                         None if body is None else json.dumps(body).encode(),
                         {"Authorization":"Basic "+auth, "X-Portal":"1", "Content-Type":"application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError(f"portal returned HTTP {response.status} for {path.split('?')[0]}")
            return json.load(response)
        finally:
            conn.close()
    return call


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("workbook", type=Path)
    p.add_argument("--portal", help="MMG HTTPS origin for a live matching check")
    p.add_argument("--user", help="authorised MMG username")
    p.add_argument("--apply", action="store_true", help="post valid inspections after matching all rows")
    args = p.parse_args()
    if bool(args.portal) != bool(args.user) or (args.apply and not args.portal):
        p.error("--portal and --user must be supplied together, and are required for --apply")
    rows = read_rows(args.workbook)
    if not args.portal or not rows:
        print(f"{len(rows)} register updates. No writes performed.")
        return
    call = portal_api(args.portal, args.user)
    register = call("register")
    if args.apply and not register.get("can_edit"):
        raise ValueError("a store or manager account is required for this import")
    assets, events = plan(rows, register, lambda aid: call("history?"+urlencode({"asset_id":aid}))["history"])
    serials = sum("inspected_on" not in body for _, body in events)
    print(f"{len(events)-serials} inspections to record, {serials} serial updates, {len(assets)} assets to enrol.")
    if args.apply:
        for expected, body in assets.items():
            if call("assets",body).get("asset_id") != expected:
                raise ValueError("asset identity changed during enrolment; run the matching check again")
        for label, body in sorted(events, key=lambda event: "inspected_on" in event[1]):
            try:
                call("records" if "inspected_on" in body else "serial", body)
            except (ValueError, OSError) as exc:
                raise ValueError(f"{label}: {exc}. You can repeat the import after checking the register.") from exc
        print(f"Recorded {len(events)-serials} inspections and {serials} serial updates.")
    else:
        print("Dry run. No writes performed.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, BadZipFile) as exc:
        sys.exit(str(exc))
