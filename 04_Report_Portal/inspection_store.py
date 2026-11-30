"""Append-only MMG equipment inspection records on the persistent report volume."""
import datetime as dt
import json
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

import inspection_workbook_evidence
import inspection_radio_labels
from stocktake_store import QUEENSLAND
from tag_colours import TAG_PERIODS

CATEGORIES = {"electrical", "height", "lifting", "radio", "radio_battery", "battery"}
RESULTS = {"pass", "fail", "withdrawn"}
EDIT_ROLES = {"store", "manager"}
FIELDS = {
    "asset": {"category", "description", "physical_ref", "serial", "owner", "location", "subtype", "source_ref"},
    "serial": {"asset_id", "serial", "previous_serial"},
    "inspection": {"asset_id", "inspected_on", "inspector", "result", "due_on", "tag", "notes", "physical_ref", "serial"},
}


class RegisterError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _connect(data_dir):
    db = sqlite3.connect(Path(data_dir) / "inspections.sqlite3", timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS inspection_assets (
            id TEXT PRIMARY KEY, snapshot TEXT NOT NULL,
            physical_ref TEXT NOT NULL DEFAULT '', serial TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS inspection_events (
            request_id TEXT PRIMARY KEY, asset_id TEXT NOT NULL REFERENCES inspection_assets(id),
            kind TEXT NOT NULL, inspected_on TEXT NOT NULL, recorded_at TEXT NOT NULL, payload TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS inspections_by_asset ON inspection_events(asset_id,kind,inspected_on);
    """)
    return db


def _catalogue(data_dir):
    import inspection_catalog
    workbook = inspection_workbook_evidence.source()
    try:
        live = inspection_catalog.catalogue(data_dir)
    except inspection_catalog.CatalogueError as exc:
        if (Path(data_dir) / "report.html").exists() or not workbook["assets"]:
            raise RegisterError(str(exc), 503) from exc
        live = {"as_at": "", "assets": [], "stock_lines": [],
                "catalogue_notice": "Showing the November equipment register. The current stock inventory is temporarily unavailable."}
    return inspection_workbook_evidence.attach(live, workbook)


def _now():
    return dt.datetime.now(QUEENSLAND)


def _key(value):
    return " ".join((value or "").split()).casefold()


def _date(value, field):
    try:
        parsed = dt.date.fromisoformat(value)
    except (ValueError, TypeError):
        raise RegisterError("Enter a valid " + field + " date.") from None
    if parsed.isoformat() != value:
        raise RegisterError("Use YYYY-MM-DD for the " + field + " date.")
    return parsed


def _input(kind, body):
    if not isinstance(body, dict) or set(body) - FIELDS[kind] - {"request_id"}:
        raise RegisterError("The register could not read the submitted fields.")
    try:
        request_id = str(uuid.UUID(body["request_id"]))
    except (KeyError, ValueError, TypeError, AttributeError):
        raise RegisterError("Start this entry again to get a valid submission ID.") from None
    values = {}
    for field in FIELDS[kind]:
        value = body.get(field, "")
        limit = 2400 if field == "notes" else 300
        if not isinstance(value, str) or len(value) > limit or "\x00" in value:
            raise RegisterError("Check the " + field.replace("_", " ") + " field.")
        values[field] = value.strip()
    if kind == "asset":
        # Let older forms reach the retry check and resolve recognised equipment by description.
        if values["category"] not in CATEGORIES | {"other"} or not values["description"] or not values["physical_ref"]:
            raise RegisterError("Choose a category and enter the equipment description and its individual marking.")
        if values["source_ref"] and _key(values["source_ref"]) == _key(values["physical_ref"]):
            raise RegisterError("Enter the marking unique to this physical item separately from its product reference.")
    elif kind == "serial":
        if not values["asset_id"] or not values["serial"] or "previous_serial" not in body:
            raise RegisterError("Choose an asset and enter the serial number shown on the equipment.")
        if any(ord(char) < 32 for char in values["serial"]):
            raise RegisterError("Enter the serial number on a single line.")
    else:
        if not values["asset_id"] or values["result"] not in RESULTS or not values["inspector"]:
            raise RegisterError("Choose the asset, result and inspecting person.")
        inspected = _date(values["inspected_on"], "inspection")
        if inspected > _now().date():
            raise RegisterError("An inspection date must be today or earlier in AEST.")
        if values["due_on"] and _date(values["due_on"], "next inspection") < inspected:
            raise RegisterError("The next inspection date must be on or after the inspection date.")
    return request_id, values


def _state(latest, today):
    if not latest:
        return "unrecorded"
    if latest["result"] == "fail":
        return "failed"
    if latest["result"] == "withdrawn":
        return "withdrawn"
    if latest["due_on"]:
        remaining = (dt.date.fromisoformat(latest["due_on"]) - today).days
        if remaining < 0:
            return "overdue"
        if remaining == 0:
            return "due"
        if remaining <= 30:
            return "due_soon"
    return "passed"


def _coates(asset):
    return _key(asset.get("owner")).split()[:1] == ["coates"]


def _coates_asset_number(asset):
    if asset["id"].startswith("rental:") and _coates(asset):
        return asset.get("source_ref") or ""
    return ""


def _assets(db, catalogue):
    import inspection_catalog
    assets = {a["id"]: dict(a, in_inventory=a.get("in_inventory", True)) for a in catalogue["assets"]}
    for stored in db.execute("""SELECT a.*, e.recorded_at AS enrolled_at FROM inspection_assets a
                                LEFT JOIN inspection_events e ON e.request_id=substr(a.id,6)
                                    AND e.asset_id=a.id AND e.kind='asset'"""):
        asset = assets.get(stored["id"])
        if asset is None:
            asset = dict(json.loads(stored["snapshot"]), in_inventory=False)
            if stored["enrolled_at"] and catalogue.get("coates_declarations"):
                asset.update(inspection_catalog.register_fields(asset))
                if asset["category"] == "electrical" and not asset.get("scope"):
                    classification = inspection_catalog.classify(asset["description"])
                    if classification and classification["category"] == "electrical":
                        asset["scope"] = classification["scope"]
                asset["coates_declaration"] = inspection_workbook_evidence.coates_declaration(
                    asset, catalogue["coates_declarations"], stored["enrolled_at"].startswith("2026-11"))
            assets[asset["id"]] = asset
        for field in ("physical_ref", "serial"):
            if stored[field]:
                asset[field] = stored[field]
    for asset in assets.values():
        asset.setdefault("source", "rental")
        asset["owner"] = inspection_catalog.register_owner(asset.get("owner", ""), asset["description"])
        if (not asset["in_inventory"] or "serial_applicable" not in asset or
                not asset.get("registers") or "other" in asset["registers"]):
            asset.update(inspection_catalog.register_fields(asset))
        asset.setdefault("workbook_evidence", {})
        asset.setdefault("owner_testing", None)
        asset.setdefault("coates_declaration", None)
        number = _coates_asset_number(asset)
        if number:
            # A saved legacy scan or a staff entry cannot displace Coates' asset number.
            asset["physical_ref"] = number
        for field in ("serial", "physical_ref", "subtype", "source_ref", "location", "owner"):
            asset.setdefault(field, "")
    photo_evidence = inspection_radio_labels.attach(assets)
    return assets, photo_evidence


def _event(row, asset):
    event = {**json.loads(row["payload"]), "request_id": row["request_id"], "recorded_at": row["recorded_at"]}
    number = _coates_asset_number(asset)
    if number and event["physical_ref"] and _key(event["physical_ref"]) != _key(number):
        event["originally_entered_mark"] = event["physical_ref"]
        event["physical_ref"] = number
    return event


def _details(asset, latest, count, today):
    record = dict(asset, latest=latest, inspection_count=count, status=_state(latest, today))
    if not asset["serial_applicable"]:
        # The original workbook and event history remain available as source evidence.
        # A previously entered serial is never a current identifier for a battery pack.
        record["serial"] = ""
        record["workbook_evidence"] = {k: v for k, v in asset["workbook_evidence"].items() if k != "serial"}
        if latest:
            record["latest"] = dict(latest, serial="")
    return record


def view(data_dir, asset_id=None):
    import inspection_catalog
    with closing(_connect(data_dir)) as db:
        db.execute("BEGIN")
        try:
            catalogue = _catalogue(data_dir)
        except RegisterError:
            if not db.execute("SELECT 1 FROM inspection_assets LIMIT 1").fetchone():
                raise
            catalogue = {"as_at": "", "assets": [], "stock_lines": [],
                         "catalogue_notice": "Showing saved register records. The current stock inventory is temporarily unavailable."}
        assets, photo_evidence = _assets(db, catalogue)
        today = _now().date()
        if asset_id is not None:
            if asset_id not in assets or (not assets[asset_id]["registers"] and not db.execute(
                    "SELECT 1 FROM inspection_assets WHERE id=?", (asset_id,)).fetchone()):
                raise RegisterError("This asset could not be found in the inspection register.", 404)
            rows = db.execute("""SELECT * FROM inspection_events WHERE asset_id=? AND kind='inspection'
                                 ORDER BY inspected_on DESC, rowid DESC""", (asset_id,))
            history = [_event(row, assets[asset_id]) for row in rows]
            changes = db.execute("""SELECT payload, recorded_at FROM inspection_events WHERE asset_id=? AND kind='serial'
                                    ORDER BY rowid DESC""", (asset_id,))
            serial_changes = [dict(json.loads(row["payload"]), recorded_at=row["recorded_at"]) for row in changes]
            result = {"serial_changes": serial_changes, "asset": _details(assets[asset_id], history[0] if history else None, len(history), today),
                      "history": history}
            if catalogue.get("catalogue_notice"):
                result["catalogue_notice"] = catalogue["catalogue_notice"]
            return result

        current = db.execute("""SELECT * FROM (
            SELECT e.*, count(*) OVER (PARTITION BY asset_id) AS n,
                   row_number() OVER (PARTITION BY asset_id ORDER BY inspected_on DESC,rowid DESC) AS position
            FROM inspection_events e WHERE kind='inspection'
        ) WHERE position=1""")
        latest = {r["asset_id"]: (_event(r, assets[r["asset_id"]]), r["n"]) for r in current
                  if assets[r["asset_id"]]["registers"]}
        result = [_details(asset, *latest.get(asset["id"], (None, 0)), today) for asset in assets.values()
                  if asset["registers"]]
        result.sort(key=lambda a: (_key(a["category"]), _key(a["description"]), _key(a["physical_ref"]), a["id"]))
        stock = []
        for row in catalogue.get("stock_lines", ()):
            groups = inspection_catalog.stock_memberships(row)
            if groups:
                stock.append(dict(row, category=groups[0], registers=groups))
        periods = [{"months": months, "name": name, "hex": colour, "span": span}
                   for months, name, colour, span in TAG_PERIODS]
        return {**catalogue, **photo_evidence, "assets": result, "stock_lines": stock, "tag_periods": periods,
                "site_date": today.isoformat()}


def _validate_mark(assets, stock, asset_id, mark):
    if not mark:
        return
    key = _key(mark)
    if any(key in {_key(r.get("source_ref")), _key(r.get("barcode"))} for r in stock):
        raise RegisterError("That number identifies a stock product. Enter the individual marking on the equipment.")
    for identity, row in assets.items():
        if key == _key(row.get("barcode")) and key not in {_key(row.get("physical_ref")), _key(row.get("source_ref"))}:
            raise RegisterError("That is a scan barcode. Enter the individual asset number or engraving.")
        if identity != asset_id and key in {_key(row.get("physical_ref")), _key(row.get("source_ref"))}:
            raise RegisterError("An asset already uses that reference. Open its register record.", 409)


def submit(data_dir, kind, body):
    request_id, fields = _input(kind, body)
    encoded = json.dumps(fields, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    with closing(_connect(data_dir)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute("SELECT * FROM inspection_events WHERE request_id=?", (request_id,)).fetchone()
        if prior:
            prior_kind = "serial" if prior["kind"] == "serial_confirmed" else prior["kind"]
            if prior_kind != kind or prior["payload"] != encoded:
                raise RegisterError("This submission ID was already used for a different entry.", 409)
            return {"asset_id": prior["asset_id"]}

        catalogue = _catalogue(data_dir)
        if catalogue.get("catalogue_notice"):
            raise RegisterError(catalogue["catalogue_notice"], 503)
        assets, _ = _assets(db, catalogue)
        asset_id = "site:" + request_id if kind == "asset" else fields["asset_id"]
        if kind != "asset" and (asset_id not in assets or not assets[asset_id]["registers"]):
            raise RegisterError("This asset could not be found. Refresh the register.", 404)
        asset = dict(fields, id=asset_id, source="site") if kind == "asset" else assets[asset_id]
        if kind == "asset":
            import inspection_catalog
            asset["owner"] = inspection_catalog.register_owner(asset["owner"], asset["description"])
            asset.update(inspection_catalog.register_fields(asset))
            if not asset["registers"]:
                raise RegisterError("Choose equipment covered by a site register. For electrical equipment, include its mains input.")
            if asset["owner"] == "MMG" and _now().date().isoformat().startswith("2026-11"):
                asset["owner_testing"] = inspection_workbook_evidence.OWNER_TESTING
        if fields.get("serial") and not asset["serial_applicable"]:
            raise RegisterError("This battery pack is tracked by its asset number. Leave the serial number blank.")
        if kind == "serial":
            current_serial = asset.get("serial", "")
            if current_serial == fields["serial"]:
                # Keep a retry receipt without logging an edit that never happened.
                kind = "serial_confirmed"
            elif current_serial != fields["previous_serial"]:
                raise RegisterError("The serial number has been updated. Reopen the asset to see its current number.", 409)
        mark = fields.get("physical_ref", "")
        number = _coates_asset_number(asset)
        if mark and number and _key(mark) != _key(number):
            raise RegisterError("The Coates asset number for this item is " + number + ". Keep the scan barcode separate.")
        if mark and _coates(asset) and _key(mark).startswith(("coa~", "coa-")) and not number:
            raise RegisterError("Enter the Coates asset number printed on the equipment. COA scan codes are secondary barcodes.")
        _validate_mark(assets, catalogue.get("stock_lines", []), asset_id, mark)

        # Keep the last registered description even if a later stock upload drops the asset.
        snapshot = {k: v for k, v in asset.items() if k not in ("in_inventory", "radio_photo")}
        # Re-evaluate a photographed identity after every inventory refresh and manual edit.
        for field in ("serial", "physical_ref"):
            if snapshot.pop(field + "_source", None) == "Radio label photo":
                snapshot[field] = ""
        db.execute("""INSERT INTO inspection_assets(id,snapshot) VALUES(?,?)
                      ON CONFLICT(id) DO UPDATE SET snapshot=excluded.snapshot""",
                   (asset_id, json.dumps(snapshot, ensure_ascii=False)))
        recorded_at = _now()
        inspected_on = recorded_at.date().isoformat() if kind == "serial" else fields.get("inspected_on", "")
        db.execute("""INSERT INTO inspection_events(request_id,asset_id,kind,inspected_on,recorded_at,payload)
                      VALUES(?,?,?,?,?,?)""", (request_id, asset_id, kind, inspected_on, recorded_at.isoformat(), encoded))
        if kind == "serial" or (kind == "inspection" and (fields["physical_ref"] or fields["serial"])):
            # A historical inspection entered today must not supersede a newer marking.
            rows = db.execute("""SELECT payload FROM inspection_events WHERE asset_id=? AND kind IN ('serial','inspection')
                                 ORDER BY inspected_on DESC, rowid DESC""", (asset_id,))
            mark = serial = ""
            for row in rows:
                past = json.loads(row["payload"])
                mark = mark or past.get("physical_ref", "")
                serial = serial or past["serial"]
                if mark and serial:
                    break
            db.execute("UPDATE inspection_assets SET physical_ref=?, serial=? WHERE id=?",
                       (mark, serial, asset_id))
        return {"asset_id": asset_id}
