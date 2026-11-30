"""Asset-level rental return evidence for the MMG 30 November close-out."""
from datetime import date, datetime, time, timezone, timedelta
from decimal import Decimal, InvalidOperation

DAY = date(2026, 11, 30)
REASON = 'returned_on_30_nov'
QLD = timezone(timedelta(hours=10))


def local_stamp(value):
    try:
        parsed = datetime.fromisoformat(str(value))
    except (ValueError, TypeError):
        return None
    return parsed.astimezone(QLD).replace(tzinfo=None) if parsed.tzinfo else parsed


def local_day(value):
    if isinstance(value, datetime):
        stamp = local_stamp(value)
        return stamp.date()
    if isinstance(value, date):
        return value
    for fmt in ('%d/%m/%Y', '%Y-%m-%d'):
        try:
            return datetime.strptime(str(value).strip(), fmt).date()
        except ValueError:
            pass
    return None


def endpoint(day, clock):
    """Retain calendar-date precision when SiteIQ did not supply a clock."""
    from utilisation import stamp
    calendar_day = local_day(day)
    if not calendar_day:
        return ''
    if clock is None or str(clock).strip() == '':
        return calendar_day.isoformat()
    when = stamp(calendar_day, clock)
    return when.isoformat(timespec='seconds') if when else ''


def record(observed, conflicts, row):
    """Exclude invalid quantities and conflicting versions of the same hire across tabs."""
    from qr_facts import event_key, text
    if text(row.get('PRODUCT_CATEGORY')).casefold() != 'rental':
        return
    item, transaction = text(row.get('SKU/ITEM_NUMBER')), text(row.get('TRANSACTION_ID'))
    if not item or not transaction:
        return
    key = event_key(transaction, item)
    try:
        qty = Decimal(text(row.get('QUANTITY')))
    except InvalidOperation:
        qty = Decimal('NaN')
    start = endpoint(row.get('TRAN_START_DATE'), row.get('TRAN_START_TIME'))
    end = endpoint(row.get('TRAN_END_DATE'), row.get('TRAN_END_TIME'))
    invalid_order = start and end and (end[:10] < start[:10] or len(end) > 10 and len(start) > 10 and end < start)
    fact = (item, start, end, qty)
    withdrawn = {'void', 'voided', 'cancelled', 'canceled', 'deleted', 'reversed'}
    void = any(text(row.get(field)).casefold() in withdrawn for field in ('TRANSACTION_STATUS', 'STATUS'))
    if (void or not qty.is_finite() or qty <= 0 or qty != qty.to_integral_value() or invalid_order
            or (key in observed and observed[key] != fact)):
        conflicts.add(key)
    observed[key] = fact


def archive(observed, conflicts, reference, prior, *, full_export=False):
    """Keep verified receipts outside each new issue-selection window; refresh matching hires."""
    pulled = reference.get('requested')
    period = reference.get('period') or ()
    pulled = local_stamp(pulled)
    if pulled is None:
        return {}
    previous = prior.get('stocktake_return_receipts', {}) if prior else {}
    if previous.get('as_at', '') > pulled.isoformat(timespec='seconds'):
        return previous
    receipts = dict(previous.get('receipts', {}))
    if not previous and prior:
        # Old report packages link validated timed movement facts to asset IDs by event key.
        stored = prior.get('shift_movement_archive') or {}
        for row in prior.get('movements', ()):
            key = row.get('event_key')
            valid = (stored.get('rentals') or {}).get(key)
            if (valid and row.get('item') and row.get('end') == DAY.isoformat()
                    and valid[1][:10] == DAY.isoformat() and valid[2] > 0):
                receipts[key] = [row['item'], valid[0], valid[1]]
    # SiteIQ selects these rows by their hire start. The absence of an earlier hire
    # from a newer, narrower or customer-filtered export does not withdraw its return.
    if full_export and len(period) == 2 and not reference.get('scoped'):
        low, high = map(local_stamp, period)
        high = min(high, pulled)
        for key, (_, start, _) in tuple(receipts.items()):
            if not start:
                continue
            lo = datetime.combine(date.fromisoformat(start[:10]), time.min) if len(start) == 10 else local_stamp(start)
            hi = datetime.combine(date.fromisoformat(start), time.max) if len(start) == 10 else lo
            if low <= lo <= hi <= high:
                receipts.pop(key)
    for key, (item, start, end, _) in observed.items():
        receipts.pop(key, None)
        if (key not in conflicts and end[:10] == DAY.isoformat() and
                (local_stamp(end) <= pulled if len(end) > 10 else DAY <= pulled.date())):
            receipts[key] = [item, start, end]
    return {'as_at': pulled.isoformat(timespec='seconds'), 'receipts': receipts}
