"""Join the November 2026 MMG register to inventory by literal asset identity."""
import base64
import hashlib
import json
import os
import zlib
from functools import lru_cache
from pathlib import Path

from mmg_asset_barcodes import is_mmg

WORKBOOK_STOCK_AS_AT = "2026-11-29T07:51:00"
OWNER_TESTING = {"company": "MMG", "month": "2026-11", "colour": "Yellow"}


def _read(raw):
    data = json.loads(raw)
    if not (isinstance(data, dict) and isinstance(data.get("assets"), dict)
            and isinstance(data.get("stock_lines"), dict) and isinstance(data.get("mmg_asset_ids"), list)
            and isinstance(data.get("coates_asset_ids", []), list)
            and isinstance(data.get("coates_declarations", {}), dict)):
        raise ValueError("Unexpected equipment register format.")
    data["mmg_asset_ids"] = frozenset(data["mmg_asset_ids"])
    data["coates_asset_ids"] = frozenset(data.get("coates_asset_ids", []))
    for category, declaration in data.get("coates_declarations", {}).items():
        if (category not in {"electrical", "height", "lifting"} or not isinstance(declaration, dict)
                or declaration.get("category") != category or declaration.get("month") != "2026-11"
                or declaration.get("company") != "Coates" or not declaration.get("inspector")
                or not declaration.get("label") or (category == "electrical" and not declaration.get("test_no"))):
            raise ValueError("Unexpected owner declaration in equipment register.")
    return data


@lru_cache(maxsize=1)
def _unpack(bundle):
    digest, payload = bundle.split(".", 1)
    raw = zlib.decompress(base64.b64decode(payload, validate=True))
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Equipment register checksum mismatch.")
    return _read(raw)


@lru_cache(maxsize=1)
def _file_source(path, version):
    return _read(path.read_bytes())


def source():
    """Load equipment details from the service's private configuration or a local import."""
    try:
        path = os.environ.get("MMG_REGISTER_WORKBOOK_FILE")
        if path:
            path = Path(path)
            stat = path.stat()
            return _file_source(path, (stat.st_ino, stat.st_size, stat.st_mtime_ns))
        bundle = os.environ.get("MMG_NOVEMBER_REGISTER_DATA")
        if bundle:
            return _unpack(bundle)
    except (OSError, ValueError, zlib.error) as exc:
        raise OSError("The private equipment register could not be read.") from exc
    return {"assets": {}, "stock_lines": {}, "mmg_asset_ids": frozenset()}


def coates_declaration(asset, declarations, in_november):
    """The owner's confirmation is distinct from an individual inspection event."""
    if not in_november or str(asset.get("owner") or "").strip().casefold() != "coates":
        return None
    category = asset.get("category")
    if category == "electrical" and asset.get("scope") != "Mains":
        evidence = asset.get("workbook_evidence") or {}
        if not (evidence.get("inspection_company") == "Coates" and evidence.get("electrical_test_no")):
            return None
    return declarations.get(category)


def attach(catalogue, workbook):
    # At a subsequent stock pull quantities describe the live store. November measurements
    # and inspection facts follow their asset even after it leaves the fleet.
    assets = {}
    declarations = workbook.get("coates_declarations", {})
    coates_ids = workbook.get("coates_asset_ids", ())
    is_november_pull = str(catalogue.get("as_at", "")).startswith("2026-11")
    for identity, record in workbook["assets"].items():
        assets[identity] = dict(record, id=identity, source="Equipment register", in_inventory=False)
    for row in catalogue["assets"]:
        identity = row["id"]
        prior = assets.get(identity, {})
        asset = {**prior, **row, "in_inventory": True}
        for field in ("physical_ref", "barcode"):
            if not asset.get(field) and prior.get(field):
                asset[field] = prior[field]
        assets[identity] = asset
    for identity, asset in assets.items():
        evidence = asset.setdefault("workbook_evidence", {})
        if evidence.get("serial") and not asset.get("serial"):
            asset["serial"] = evidence["serial"]
        in_november = asset["in_inventory"] and is_november_pull
        asset["coates_declaration"] = coates_declaration(asset, declarations, identity in coates_ids or in_november)
        recorded = identity in workbook["mmg_asset_ids"] or in_november
        asset["owner_testing"] = OWNER_TESTING if recorded and is_mmg(asset["owner"]) else None

    stock = {key: dict(record, in_inventory=False, workbook_stock_as_at=WORKBOOK_STOCK_AS_AT,
                       workbook_available=record.get("available"), workbook_issued=record.get("issued"),
                       workbook_returned=record.get("returned"), available=None, issued=None, returned=None)
             for key, record in workbook["stock_lines"].items()}
    for row in catalogue["stock_lines"]:
        key = row["source_ref"]
        stock[key] = {**stock.get(key, {}), **row, "in_inventory": True}
    for key, row in stock.items():
        recorded = key in workbook["stock_lines"] or (
            row["in_inventory"] and str(catalogue.get("sales_as_at", "")).startswith("2026-11"))
        tagged_equipment = row.get("category") in ("height", "lifting")
        row["owner_testing"] = OWNER_TESTING if recorded and tagged_equipment and is_mmg(row.get("owner")) else None
    return dict(catalogue, assets=list(assets.values()), stock_lines=list(stock.values()),
                coates_declarations=declarations)
