"""Shared display rules for current on-hire records at a dated rental stock pull."""
import datetime as dt
import re
import unicodedata

AEST = dt.timezone(dt.timedelta(hours=10))
AGE_FIELDS = ("on_hire_days", "hire_age_label", "hire_age_band", "held_over_24h")


def _site_clock(value):
    return value if value.tzinfo is not None else value.replace(tzinfo=AEST)


def age_fields(issue_date, issue_time, rental_as_at, *, rounded_issue=False):
    """Accept native Excel-derived values or their ISO forms from a private snapshot."""
    days = None
    held_over_24h = False
    if issue_date and issue_time and rental_as_at:
        try:
            date = dt.date.fromisoformat(issue_date) if isinstance(issue_date, str) else issue_date
            clock = dt.time.fromisoformat(issue_time) if isinstance(issue_time, str) else issue_time
            if isinstance(rental_as_at, str):
                # fromisoformat accepts a date alone as midnight. That would invent a pull time.
                if len(rental_as_at) <= 10:
                    raise ValueError("Missing rental stock clock")
                rental_as_at = dt.datetime.fromisoformat(rental_as_at)
            if isinstance(rental_as_at, dt.datetime):
                elapsed = _site_clock(rental_as_at) - _site_clock(dt.datetime.combine(date, clock))
                if elapsed >= dt.timedelta(0):
                    days = elapsed.days
                    # Older QR snapshots kept only the issue minute. Compare at
                    # that precision so unknown issue seconds cannot trigger a flag.
                    if rounded_issue and isinstance(issue_time, str) and re.fullmatch(r'\d{2}:\d{2}', issue_time):
                        elapsed -= dt.timedelta(seconds=rental_as_at.second, microseconds=rental_as_at.microsecond)
                    held_over_24h = elapsed > dt.timedelta(days=1)
        except (ValueError, TypeError, OverflowError):
            pass
    if days is None:
        label, band = "Age unavailable", None
    elif days == 0:
        label, band = "Under 1 day", "recent"
    else:
        label = "1 day" if days == 1 else f"{days} days"
        band = "extended" if days < 3 else "long"
    return dict(on_hire_days=days, hire_age_label=label, hire_age_band=band, held_over_24h=held_over_24h)


UNCONFIRMED = {"", "-", "—", "n/a", "unknown", "unassigned", "unconfirmed", "not recorded",
                "unrecorded", "holder unconfirmed", "holder unrecorded", "company unrecorded",
                "company unconfirmed", "not specified"}


def unconfirmed_name(name):
    return " ".join((name or "").strip().removeprefix("(").removesuffix(")").casefold().split()) in UNCONFIRMED


def display_name_order(name):
    folded = " ".join((name or "").casefold().split())
    base = "".join(c for c in unicodedata.normalize("NFKD", folded) if not unicodedata.combining(c))
    # Text and number slots alternate. Natural order matches Crew 2, Crew 10 in the portal.
    parts = re.split(r"([0-9]+)", base)
    for i in range(1, len(parts), 2):
        digits = parts[i].lstrip("0") or "0"
        parts[i] = (len(digits), digits)
    return unconfirmed_name(name), parts, folded, name or ""
