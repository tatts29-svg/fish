"""Present a privately configured MMG invoice alongside the published shutdown plan."""
import json
from datetime import date, datetime
from decimal import Decimal
from html import escape

_STYLE = """<style>
#shutdown-invoice{margin-block:0 1rem;overflow-wrap:anywhere}
#shutdown-invoice .invoice-comparison{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1rem;margin:1rem 0;padding:.85rem 1rem;border:1px solid var(--line);border-radius:8px;background:var(--panel2)}
#shutdown-invoice .invoice-comparison dd{font-size:clamp(1.15rem,2vw,1.6rem);line-height:1.3}
#shutdown-invoice .invoice-tax{display:flex;flex-wrap:wrap;gap:.45rem 1.5rem;margin:.65rem 0}
#shutdown-invoice .invoice-tax>div{display:flex;flex-wrap:wrap;align-items:baseline;gap:.3rem}
#shutdown-invoice dt,#shutdown-invoice .invoice-refs{color:var(--mu);font-size:.9em}
#shutdown-invoice dd{margin:0;font-weight:650;font-variant-numeric:tabular-nums}
#shutdown-invoice p+p{margin-top:.45rem}
#shutdown-invoice .invoice-tax-details{margin-top:.8rem}
#shutdown-invoice .invoice-tax-details summary{cursor:pointer;color:var(--mu)}
@media screen and (max-width:650px){#shutdown-invoice .invoice-comparison{grid-template-columns:1fr;gap:.35rem}
 #shutdown-invoice .invoice-comparison>div{display:flex;justify-content:space-between;align-items:baseline;gap:.7rem}
 #shutdown-invoice .invoice-comparison>div+div{border-top:1px solid var(--line);padding-top:.35rem}
 #shutdown-invoice .invoice-comparison dd{text-align:right}}
@media print{#shutdown-invoice{break-inside:avoid}#shutdown-invoice .invoice-tax-details{display:none!important}}
</style>"""


def _money(cents):
    dollars, remainder = divmod(abs(cents), 100)
    return f"{'-' if cents < 0 else ''}${dollars:,}.{remainder:02d}"


def _day(value):
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Expected an ISO date")
    return parsed


def _time(value):
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is not None or parsed.isoformat(timespec="minutes") != value:
        raise ValueError("Expected a local ISO date and time in minutes")
    return parsed


def _date_label(value):
    return f"{value.day} {value:%b %Y}"


def _plan_span(days):
    if not isinstance(days, list) or not days:
        return ""
    try:
        dates = [_day(row["iso"]) for row in days]
    except (KeyError, TypeError, ValueError):
        return ""
    return f" Plan dates run from {_date_label(min(dates))} to {_date_label(max(dates))}."


def _plan_comparison(costs, subtotal):
    """A dated cost plan is optional evidence alongside an issued invoice."""
    total = costs.get("total")
    if type(total) not in (float, int):
        return ""
    cents = Decimal(str(total)) * 100
    if not cents.is_finite() or cents < 0 or cents != cents.to_integral_value():
        return ""
    variance = subtotal - int(cents)
    comparison = "On plan"
    if variance:
        direction = "over" if variance > 0 else "under"
        comparison = f"{_money(abs(variance))} {direction} plan"
    return (f'<div><dt>Whole-shutdown plan (ex GST)</dt><dd data-whole-plan>{_money(int(cents))}</dd></div>'
            f'<div><dt>Difference (ex GST)</dt><dd>{comparison}</dd></div>')


def card(raw, snapshot) -> str:
    """Show the issued charge for its shutdown, with a comparison if a plan exists."""
    try:
        invoice = json.loads(raw) if isinstance(raw, (bytes, str)) else raw
        schedule = invoice["schedule"]
        if not isinstance(schedule, str) or not schedule.strip() or schedule != snapshot["job"]["schedule"]:
            return ""
        subtotal, gst, gross = (invoice[k] for k in ("subtotal_cents", "gst_cents", "total_cents"))
        if any(type(v) is not int or v < 0 for v in (subtotal, gst, gross)) or subtotal + gst != gross:
            return ""
        fields = ("number", "proforma", "po", "coverage", "reconciliation")
        if any(not isinstance(invoice[k], str) or not invoice[k].strip() for k in fields):
            return ""
        info = {k: escape(invoice[k].strip()) for k in fields}
        # JSON can decode lone surrogate escapes that cannot be served as UTF-8 HTML.
        for value in info.values():
            value.encode("utf-8")
        issued = _day(invoice["issued"])
        start, end = _time(invoice["period_start"]), _time(invoice["period_end"])
        if end < start:
            return ""
    except (KeyError, TypeError, ValueError, RecursionError):
        return ""

    costs = snapshot.get("costs")
    comparison = _plan_comparison(costs, subtotal) if isinstance(costs, dict) else ""
    span = _plan_span(costs.get("days")) if comparison else ""
    return _STYLE + f"""<article class="card" id="shutdown-invoice" data-invoice-number="{info['number']}" aria-labelledby="shutdown-invoice-title">
<h3 id="shutdown-invoice-title">Tax invoice {info['number']}</h3>
<p class="invoice-refs">Issued {_date_label(issued)} · SiteIQ proforma {info['proforma']} · Purchase order {info['po']}</p>
<dl class="invoice-comparison" aria-label="Invoice and whole-shutdown plan in Australian dollars excluding GST">
<div><dt>Shutdown charge (ex GST)</dt><dd data-charge-subtotal>{_money(subtotal)}</dd></div>
{comparison}</dl>
<p>Billing period from {_date_label(start)}, {start:%H:%M} to {_date_label(end)}, {end:%H:%M} AEST.{span}</p>
<p>{info['coverage']}</p><p>{info['reconciliation']}</p>
<details class="invoice-tax-details noprint"><summary>Tax invoice details</summary>
<dl class="invoice-tax" aria-label="Invoice tax and total in Australian dollars">
<div><dt>GST</dt><dd data-charge-gst>{_money(gst)}</dd></div>
<div><dt>Invoice total (incl GST)</dt><dd data-charge-total>{_money(gross)}</dd></div></dl></details>
</article>"""
