"""Current MMG stock register by product category, exact rental variant and consumable SKU."""
from collections import defaultdict
from decimal import Decimal
import re

import catalogue
import consumable_annual
from consumable_usage import number
from onhire_record import display_name_order
from variant_history import snapshot_key

OTHER_TOOL = "Other tooling"
OTHER_CONS = "Other consumables"
QUANTITIES = ("available", "issued", "credited", "net")
STOCK_COUNTS = ("fleet", "on", "available", "other", "used")

# Narrow, identifiable families in the Dugald store. All other descriptions go
# through the shared catalogue classifier, retaining an explicit fallback.
TOOL_FAMILIES = (
    ("Ventilation and extraction", r"\bEXHAUST FAN\b|^DUCTING\b|^VACUUM (?:WET|DRY)|\bFAN\b.*\bJOBSITE\b"),
    ("Measuring and marking", r"^LEVEL\b"),
    ("Site cleanup", r"^BROOM\b|^SHOVEL\b"),
    ("Tool storage", r"^TOOL BAG\b"),
)
CONS_FAMILIES = (
    ("Isolation, tags and barricades", r"^(?:BARRIER|LOCKOUT|PADLOCK|TAG)\b|^TAPE[, -]+BARRICADE\b"),
    ("Eye and face protection", r"^(?:SPECTACLES|GOGGLES|VISOR)\b"),
    ("Respiratory protection", r"^RESPIRATOR\b|^FILTER[, -]+(?:PARTICULATE|CARTRIDGE)\b"),
    ("Tool bits and accessories", r"^(?:NUTSETTER|BIT[, -]+NUTSETTER|TAPE[, -]+MEASURE)\b"),
    ("Site supplies", r"^(?:BUCKET|NOTEBOOK|BRUSH[, -]+DUSTING|CABLE TIE)\b"),
)


def tooling_category(description):
    raw = " ".join(str(description or "").upper().split())
    for label, pattern in TOOL_FAMILIES:
        if re.search(pattern, raw):
            return label
    label = catalogue.tool_category(raw)
    return OTHER_TOOL if label == catalogue.TOOL_OTHER else label


def consumable_category(description, recorded=""):
    raw = catalogue.cons_clean(description).upper()
    for label, pattern in CONS_FAMILIES:
        if re.search(pattern, raw):
            return label
    label = recorded or catalogue.cons_category(raw)
    return OTHER_CONS if label == catalogue.CONS_OTHER else label


def one(values, fallback):
    return next(iter(values)) if len(values) == 1 else fallback


def identify_variants(variants, rental, picture_for):
    """Read classification and verified pack pictures from the exact assets of each group."""
    categories, pictures = defaultdict(set), defaultdict(set)
    for row in rental:
        key = snapshot_key(row)
        categories[key].add(tooling_category(row.get("ITEM_DESCRIPTION")))
        photo = picture_for(row)
        if photo is not None:
            pictures[key].add(photo)
    for group in variants:
        key = group["history_key"]
        group["category"] = one(categories[key], OTHER_TOOL)
        group["pic"] = one(pictures[key], None)
        if len(pictures[key]) > 1:
            group["picture_conflict"] = True


def _tool_rollup(variants, summaries, used_known):
    def blank():
        return dict(fleet=0, on=0, available=0, other=0, used=0 if used_known else None, variants=0, coded_variants=0)

    def add(target, values, coded):
        for key in STOCK_COUNTS:
            if values.get(key) is None:
                target[key] = None
            elif target[key] is not None:
                target[key] += values[key]
        target["variants"] += 1
        target["coded_variants"] += bool(coded)

    result, owners = blank(), {}
    for group in variants:
        counts = summaries[group["history_key"]]
        add(result, counts["total"], group.get("variant"))
        for owner, scoped in counts["owners"].items():
            if owner not in owners:
                owners[owner] = blank()
            add(owners[owner], scoped, group.get("variant"))
    result["owners"] = {owner:owners[owner] for owner in sorted(owners,key=display_name_order)}
    return result


def apply_pictures(data):
    """A curated description photo is usable only when exclusive to this variant group."""
    groups = data["utilisation"]["variants"]
    descriptions = {row["i"]:row["dk"] for row in data.get("assets", [])}
    groups_by_description = defaultdict(set)
    for group in groups:
        for asset in group["assets"]:
            if descriptions.get(asset["id"]):
                groups_by_description[descriptions[asset["id"]]].add(group["history_key"])
    tools = data.get("tools",{})
    for group in groups:
        if group.get("pic") is not None or group.get("picture_conflict"):
            continue
        names = {descriptions.get(a["id"]) for a in group["assets"]}
        photos = {tools.get(name,{}).get("pic") for name in names
                  if name and groups_by_description[name] == {group["history_key"]}}
        group["pic"] = one(photos - {None}, None)


def _recorded_peaks(group, periods):
    """Highest observed concurrency for this variant and its individual fleet owners."""
    result = {"owners": {}}

    def consider(target, key, peak, basis, scope):
        if type(peak) is int and peak >= 0 and (key not in target or peak > target[key]["count"]):
            target[key] = {"count": peak, "basis": basis, "scope": scope}

    key = group["history_key"]
    owners = {asset["owner"] for asset in group["assets"] if asset.get("owner")}
    for period in periods:
        # Read only attributed observations. Absence of a variant in an archived
        # ledger does not establish a zero across past shutdowns.
        scope = period.get("label") or "Previous shutdown"
        reading = period.get("variants", {}).get(key, {})
        consider(result, "all", reading.get("peak"), "Timed rental records", scope)
        owner_readings = period.get("variant_owners", {}).get(key, {})
        for owner in owners:
            reading = owner_readings.get(owner.casefold(), {})
            consider(result["owners"], owner, reading.get("peak"), "Timed rental records", scope)

    # The description-level register carries a peak only when the description
    # identifies one variant. It does not attribute that peak to a fleet owner.
    consider(result, "all", group.get("prior_peak"), "Matched tool description", "Previous shutdowns")
    return result


def apply_demand_peaks(util):
    periods = [period for period in util.get("average_on_hire", {}).get("previous", [])
               if period.get("quality") == "recorded" and not period.get("excluded_rows")]
    for group in util["variants"]:
        group["demand_peak"] = _recorded_peaks(group, periods)


def tooling(data):
    util = data["utilisation"]
    insights = util["insights"]
    variants = util["variants"]
    cats = defaultdict(list)
    # Previously generated packs can be rendered again. Resolve legacy report
    # categories via exact asset-to-description links; an ambiguous image stays blank.
    asset_desc = {row["i"]:row["dk"] for row in data.get("assets", [])}
    apply_demand_peaks(util)
    for group in variants:
        if "category" not in group:
            names = {asset_desc.get(a["id"], "") for a in group["assets"]}
            group["category"] = one({tooling_category(name) for name in names}, OTHER_TOOL)
        cats[group["category"]].append(group)
    args = (insights["variants"], insights["total"]["used"] is not None)
    return {"as_at":util["asat"], "total":_tool_rollup(variants,*args),
            "categories":[{"name":cat, **_tool_rollup(cats[cat],*args)} for cat in sorted(cats,key=display_name_order)]}


def _quantities(products):
    unknown, amounts = {}, {}
    for key in QUANTITIES:
        known = [Decimal(str(p[key])) for p in products if p[key] is not None]
        unknown[key] = len(products) - len(known)
        amounts[key] = number(sum(known, Decimal(0))) if known or not products else None
    return {**amounts, "unknown":unknown}


def _cons_rollup(products):
    units = defaultdict(list)
    for p in products:
        units[p["unit"]].append(p)
    quantities = _quantities(products)
    mixed = len(units) > 1 or None in units
    if mixed:
        for k in QUANTITIES:
            quantities[k] = None
    return {**quantities, "mixed_units":mixed, "by_unit":[dict(unit=unit, **_quantities(rows)) for unit, rows in units.items()],
            "skus":sum(bool(p["sku"]) for p in products), "products":len(products),
            "uncoded":sum(not p["sku"] for p in products), "lines":sum(len(p["lines"]) for p in products)}


def consumables(lines, usage):
    # Shelf line descriptions may repeat between sizes or SKUs. Keep the exact
    # SiteIQ identity and each source location; source names are presentation only.
    stock = defaultdict(list)
    for i, line in enumerate(lines):
        sku = line.get("sku") or ""
        stock[(sku, None if sku else i)].append(i)
    history = {row["sku"]:(i,row) for i,row in enumerate(usage["rows"])}
    keys = list(stock) + [(sku,None) for sku in history if (sku,None) not in stock]
    products = []
    for key in keys:
        sku, _ = key
        indexes = stock.get(key, [])
        shelf = [lines[i] for i in indexes]
        index, used = history.get(sku,(None,{}))
        labels = {r.get("category") or consumable_category(r.get("name"),r.get("type")) for r in shelf}
        if not labels:
            labels.add(consumable_category(used.get("name")))
        name = (shelf[0].get("name") if shelf else catalogue.house_cons(used.get("name"))) or sku or "Description unrecorded"
        available = used.get("available_for_mmg")
        units = {str(r.get("uom") or "").strip().casefold() for r in shelf} - {""}
        unit = used.get("unit", one(units,"" if not units else None))
        products.append(dict(sku=sku,name=name,category=one(labels,OTHER_CONS),unit=unit,available=available,
                             issued=used.get("issued"),credited=used.get("credited"),net=used.get("net"),
                             lines=indexes,usage_index=index))
    products.sort(key=lambda p: (display_name_order(p["name"]), p["sku"]))
    cats = defaultdict(list)
    for product in products:
        cats[product["category"]].append(product)
    return {"as_at":usage["as_at"], "products":products,"total":_cons_rollup(products),
            "annual": consumable_annual.build(usage, products, consumable_category),
            "categories":[{"name":cat, **_cons_rollup(cats[cat])} for cat in sorted(cats,key=display_name_order)]}


def build(data):
    return {"tooling": tooling(data), "consumables":consumables(data["clines"],data["consumable_usage"])}
