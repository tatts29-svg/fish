"""Per-shutdown gross consumable issues for the catalogue's annual comparison."""
from collections import defaultdict
from datetime import date

from consumable_usage import SOURCE, number, product_description, quantity, total


def _periods(usage):
    sources = defaultdict(list)
    for source in usage.get("product_sources", []):
        if source.get("kind") == "sales" and source.get("status") == "complete":
            sources[source["id"]].append(source)
    for period in usage.get("history", []):
        # A partial Min Max record sometimes has no schedule window. The
        # observed year is used only for coverage, never to qualify issues.
        start = period.get("start") or period.get("first_observed")
        if not start:
            continue
        year = date.fromisoformat(start).year
        same = [s for s in sources[period["id"]]
                if all(s.get(k) == period.get(k) for k in ("start", "end", "as_at", "source"))]
        source = same[0] if (len(same) == 1 and period.get("status") == "complete"
                             and period.get("start") and period.get("end")
                             and period.get("source", "").startswith(SOURCE)) else None
        yield ({"id": period["id"], "label": period["label"], "year": year, "complete": bool(source)},
               source.get("rows", []) if source else [])


def build(usage, products, classify):
    """Compact family and whole-stock readings. Product evidence already lives on each usage row."""
    matched = {}
    for product in products:
        index = product.get("usage_index")
        if index is None:
            continue
        current = usage["rows"][index]
        for obs in current.get("history", []):
            if obs.get("qualified"):
                matched[(obs["id"], obs.get("source_sku") or current["sku"])] = product["category"]
    # Forecasting needs the entire archived assortment, including retired stock.
    periods, by_family, all_stock = [], {}, {}
    for i, (period, rows) in enumerate(_periods(usage)):
        periods.append(period)
        amounts, families = defaultdict(list), defaultdict(lambda: defaultdict(list))
        unclassified, unit_conflicts = set(), set()
        for row in rows:
            sku, unit = row["sku"], row.get("unit")
            amount = quantity(row.get("issued"))
            category = matched.get((period["id"], sku))
            name = product_description(row.get("name"))
            if not category and name and name != product_description(sku):
                category = classify(name)
            if unit is None:
                if amount != 0:
                    unit_conflicts.add(category)
                continue
            amounts[unit].append(amount)
            if category:
                families[category][unit].append(amount)
            elif amount != 0:
                unclassified.add(unit)
        for unit, values in amounts.items():
            all_stock.setdefault(unit, {})[i] = None if unit_conflicts else number(total(values))
        for family, units in families.items():
            for unit, values in units.items():
                valid = unit not in unclassified and family not in unit_conflicts and None not in unit_conflicts
                by_family.setdefault(family, {}).setdefault(unit, {})[i] = number(total(values)) if valid else None

    # Aligned arrays preserve real zeroes while omitting repeated period metadata.
    def arrays(units):
        return {unit: [values.get(i) for i in range(len(periods))] for unit, values in units.items()}
    return {"periods": periods, "total": arrays(all_stock),
            "categories": {name: arrays(units) for name, units in by_family.items()}}
