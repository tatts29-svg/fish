"""Coates inspection tag colours for the MMG Dugald River site."""
from datetime import date


# The site uses December–February as a single period across the year boundary.
TAG_PERIODS = (
    ((12, 1, 2), "Red", "#E5322D", "Dec to Feb"),
    ((3, 4, 5), "Green", "#2FA84F", "Mar to May"),
    ((6, 7, 8), "Blue", "#2F6FE0", "Jun to Aug"),
    ((9, 10, 11), "Yellow", "#F5C518", "Sep to Nov"),
)


def period_for_month(month):
    for months, name, hex_colour, span in TAG_PERIODS:
        if month in months:
            return {"name": name, "hex": hex_colour, "span": span}
    return None


def declaration_tag(month_text):
    """Use the month recorded on the owner's declaration, including in older reports."""
    if not isinstance(month_text, str) or len(month_text) != 7:
        return None
    try:
        inspected = date.fromisoformat(month_text + "-01")
    except ValueError:
        return None
    return period_for_month(inspected.month)
