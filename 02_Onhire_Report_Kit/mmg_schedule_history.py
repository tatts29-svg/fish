"""MMG Dugald River schedules shown in the supplied SiteIQ schedule listings."""
from consumable_usage import shut_key
from shut_costs import MMG_SCHEDULE


# Each SiteIQ ID represents one schedule across the two overlapping screenshots.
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
    254: ("Feb-Mar 2026", "MMG Shutdown 2026 February-March", "Ended"),
    268: ("Jul 2026", "MMG Shutdown July 2026", "Ended"),
    287: ("Nov-Dec 2026", MMG_SCHEDULE, "Active"),
}


def schedule_register():
    return [{"id": siteiq_id, "label": label, "schedule": schedule, "year": int(label[-4:]),
             "period_id": shut_key(label), "status": status}
            for siteiq_id, (label, schedule, status) in _SCHEDULES.items()]
