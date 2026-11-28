#!/usr/bin/env python3
"""Utilisation history across past MMG shuts, for the report page.
Author: Andrew Fisher | POWERED BY SITEIQ.

    python build_shut_history.py OUT.json \
        --sales "Jun 2023=PATH" ... --tx "Jul 2026=PATH" ... [--min-days 3]

Per shut: consumable units per day (SALES_STOCK draws) and tool issues per
day plus the most of each tool out at once (TRANSACTIONS). Only whole shift
days (05:00 to 04:59) count, and a shut is kept only when it holds at least
--min-days of them, so every figure shown is a fair daily figure. No prices.
"""
import argparse
import collections
import datetime as dt
import importlib.util
import json
import os
import sys

import openpyxl

from historical_cards import date_at, whole_dates
from historical_sources import historical_rentals, sales_days, source_bounds

HERE = os.path.dirname(os.path.abspath(__file__))


def _mod(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def tool_days(th, path):
    """Whole shift days in a TRANSACTIONS pull and the tool issues on each."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        lo, cut = source_bounds(th._ref(wb))
        if not lo or not cut:
            return []
        facts, _, excluded = historical_rentals(wb, th._sheet, cut)
    finally:
        wb.close()
    if excluded:
        return []
    per = collections.Counter()
    for issued, _, qty in facts.values():
        if issued:
            at = dt.datetime.fromisoformat(issued)
            if lo <= at <= cut:
                per[date_at(at)] += qty
    if not per:
        return []
    first_whole, last_whole = whole_dates(lo, cut)
    first = max(first_whole, min(per))
    days = [first + dt.timedelta(i) for i in range((min(max(per), last_whole) - first).days + 1)]
    return [(d, int(per.get(d, 0))) for d in days]


def build(out, sales, txs, min_days=3):
    mm, th = _mod("build_minmax"), _mod("build_tool_holding")
    cons = []
    for label, path in sales:
        days = sales_days(mm._rows, path)
        if len(days) >= min_days:
            daily = [qty for _, qty in days]
            cons.append({"label": label, "days": len(daily), "first_operating_day": days[0][0].isoformat(),
                         "last_operating_day": days[-1][0].isoformat(), "per_day": round(sum(daily) / len(daily), 1),
                         "daily": daily})
    tools = []
    for label, path in txs:
        days = tool_days(th, path)
        if len(days) < min_days:
            continue
        peaks = th.shut_peaks(path)
        tools.append({"label": label, "days": len(days), "first_operating_day": days[0][0].isoformat(),
                      "last_operating_day": days[-1][0].isoformat(), "per_day": round(sum(n for _, n in days) / len(days), 1),
                      "daily": [n for _, n in days],
                      "peaks": {k: v[0] for k, v in peaks["peaks"].items()},
                      "names": peaks["desc"]})
    data = {"cons": cons, "tools": tools, "min_days": min_days}
    with open(out, "w") as f:
        json.dump(data, f, indent=1)
    return data


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--sales", action="append", default=[])
    ap.add_argument("--tx", action="append", default=[])
    ap.add_argument("--min-days", type=int, default=3)
    a = ap.parse_args(argv)
    sp = lambda xs: [tuple(x.split("=", 1)) for x in xs]
    d = build(a.out, sp(a.sales), sp(a.tx), a.min_days)
    for c in d["cons"]:
        print("  consumables {:<14} {:>3} whole days  {:>6} units/day".format(c["label"], c["days"], c["per_day"]))
    for t in d["tools"]:
        print("  tooling     {:<14} {:>3} whole days  {:>6} issues/day  {} tools".format(t["label"], t["days"], t["per_day"], len(t["peaks"])))
    print("History   " + a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
