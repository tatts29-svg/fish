"""Aggregate historical SiteIQ stock observations for the MMG staff dashboard."""
from pathlib import Path
import json

from consumable_usage import JOB

ARCHIVE = "historical_rental_stock.json"


def load_archive(path):
    with Path(path).open(encoding="utf-8") as source:
        data = json.load(source)
    if (not isinstance(data, dict) or data.get("job") != JOB or data.get("schema") != 1
            or not isinstance(data.get("periods"), list)):
        raise ValueError("The historical stock readings archive could not be verified.")
    return data


def reading(stored):
    sources = stored["sources"]
    rental, list_out = sources.get("RENTAL_STOCK"), sources.get("ON_HIRE")
    empty = rental is not None and rental["rows"] == 0
    fleet = rental if rental and not empty else None
    agreement = None
    if fleet and list_out:
        # Match the mix of assets by recorded owner and exact product variant too.
        def out_mix(source):
            return {(v["owner"], v["variant"]): v["on"] for v in source["variants"] if v["on"]}
        agreement = "matched" if out_mix(fleet) == out_mix(list_out) else "disagrees"
    chosen = fleet or list_out or {}
    owners = [{**r, "on": None if agreement == "disagrees" else r["on"]}
              for r in chosen.get("owners", [])]
    return {"as_at": stored["as_at"], "scope": stored["scope"], "kinds": sorted(sources),
            "fleet": fleet["fleet"] if fleet else None, "available": fleet["available"] if fleet else None,
            "on": None if agreement == "disagrees" else chosen.get("on"),
            "empty_rental": empty, "agreement": agreement, "owners": owners,
            "source_on": {k: source["on"] for k, source in sources.items()}}


def report_snapshot_history(path):
    result = []
    for period in load_archive(path)["periods"]:
        readings = [reading(row) for row in period["observations"]]
        if not readings:
            continue
        readings.sort(key=lambda r: r["as_at"])
        maximum = max((r for r in readings if r["on"] is not None), key=lambda r: r["on"], default=None)
        result.append({"label": period["label"], "schedule": period["schedule"],
                       "first_as_at": readings[0]["as_at"], "last_as_at": readings[-1]["as_at"],
                       "highest_observed": {k: maximum[k] for k in ("on", "as_at", "fleet")} if maximum else None,
                       "observations": readings})
    return {"periods": sorted(result, key=lambda r: r["first_as_at"]),
            "requested_months": ["2023-09"]}
