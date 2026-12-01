"""MMG Dugald River schedules and anonymous tooling references from the original reports."""
from consumable_usage import shut_key
from shut_costs import MMG_SCHEDULE


# Eleven IDs appear in the two SiteIQ listings. The October 2025 pro forma
# supplies ID 225 for the schedule already present in the transaction archive.
# A schedule's status describes its lifecycle, independently of export coverage.
_SCHEDULES = {
    35: ("Nov 2021", "OUTM2103 NOVEMBER 2021 SHUTDOWN", "Ended"),
    37: ("Apr 2022", "OUTM2103 APRIL 2022 SHUTDOWN", "Ended"),
    39: ("Oct 2022", "OUTM2103 - OCTOBER 2022 SHUTDOWN", "Completed"),
    78: ("Jun-Jul 2023", "OUTM2303 - JUNE SHUTDOWN 2023", "Ended"),
    101: ("Nov 2023", "OUTM2303 - NOVEMBER SHUTDOWN 2023", "Ended"),
    146: ("Apr 2024", "APRIL - SHUTDOWN 2024", "Ended"),
    196: ("Dec 2024", "OUTM2402 December Shutdown 2024", "Ended"),
    216: ("May 2025", "May Shutdown 2025", "Ended"),
    225: ("Oct 2025", "September Shutdown 2025", None),
    254: ("Feb-Mar 2026", "MMG Shutdown 2026 February-March", "Ended"),
    268: ("Jul 2026", "MMG Shutdown July 2026", "Ended"),
    287: ("Nov-Dec 2026", MMG_SCHEDULE, "Active"),
}


# REFERENCE_INFO provides PROFORMA_NUMBER and local BILLING_PERIOD. Counts
# use distinct non-blank SKU_NUMBER and PRODUCT_VARIANT on Rental rows in
# FIXED_CHARGES. Repeat shifts and byte-identical workbooks add no extra items.
_BILLING = {
    35: ("24-35-ZINI8488/1", "2021-11-08T06:00", "2021-11-18T06:59", 383, 298),
    37: ("24-37-ZINI8488/1", "2022-04-08T06:00", "2022-04-28T06:59", 393, 304),
    39: ("24-39-ZINI8488/1", "2022-10-10T05:00", "2022-10-20T05:59", 374, 296),
    78: ("24-78-ZINI8488/2", "2023-06-27T05:00", "2023-07-07T04:59", 434, 303),
    101: ("24-101-ZINI8488/1", "2023-10-31T06:00", "2023-11-08T05:59", 387, 285),
    146: ("24-146-ZINI8488/3", "2024-04-09T06:00", "2024-04-16T05:59", 344, 242),
    196: ("24-196-ZINI8488/1", "2024-12-10T06:00", "2024-12-16T05:59", 492, 409),
    216: ("24-216-ZINI8488/2", "2025-04-27T05:00", "2025-05-07T04:59", 498, 415),
    225: ("24-225-ZINI8488/3", "2025-10-14T05:00", "2025-10-24T04:59", 516, 420),
    254: ("24-254-ZINI8488/2", "2026-02-23T05:00", "2026-03-05T04:59", 507, 421),
    268: ("24-268-ZINI8488/1", "2026-07-06T05:00", "2026-07-21T04:59", 476, 436),
}


def schedule_register():
    rows = []
    for siteiq_id, (label, schedule, status) in _SCHEDULES.items():
        row = {"id": siteiq_id, "label": label, "schedule": schedule, "year": int(label[-4:]),
               "period_id": shut_key(label), "status": status}
        if siteiq_id in _BILLING:
            reference, start, end, items, variants = _BILLING[siteiq_id]
            row["billing"] = {"reference": reference, "start": start, "end": end,
                              "item_codes": items, "variants": variants}
        if siteiq_id == 39:
            row["stock_observation"] = {"source": "MMG Online Report – October 2022, On-Hire Data",
                                        "on": 68, "variants": 48, "as_at": None}
        rows.append(row)
    return rows
