"""Read the SiteIQ evidence used to build shutdown averages."""
from collections import defaultdict
from datetime import datetime

from consumable_usage import TRANSACTION_SHEETS
from historical_cards import DAY, date_at, start_at, whole_dates
from qr_facts import event_key, text
from shift_movements import read_movements
from utilisation import stamp


def source_bounds(reference):
    """A SALES_STOCK file may declare a pull time without a REPORT_PERIOD."""
    raw = text(reference.get('REPORT_PERIOD'))
    low = high = None
    if raw:
        low, high = [datetime.strptime(part.strip(), '%d/%m/%Y %H:%M:%S') for part in raw.split(' - ')]
    pulled = reference.get('REQUESTED_DATE/TIME (LOCAL TIME)')
    if pulled and not isinstance(pulled, datetime):
        try:
            pulled = datetime.strptime(text(pulled), '%d/%m/%Y %I:%M %p')
        except ValueError:
            pulled = datetime.strptime(text(pulled), '%d/%m/%y %I:%M %p')
    if pulled:
        high = min(high, pulled) if high else pulled
    return low, high


def actual_time(day, clock):
    # Some older SiteIQ files use a two-digit year. Missing clocks cannot be
    # substituted with midday or midnight when selecting a 05:00 reporting day.
    if isinstance(day, str) and len(day.strip().split('/')[-1]) == 2:
        try:
            day = datetime.strptime(day.strip(), '%d/%m/%y').date()
        except ValueError:
            return None
    return stamp(day, clock)


def historical_rentals(book, read_sheet, through):
    people = defaultdict(set)

    def records():
        for sheet in TRANSACTION_SHEETS:
            for row in read_sheet(book, sheet):
                if text(row.get('PRODUCT_CATEGORY')).casefold() == 'rental':
                    key = event_key(text(row.get('TRANSACTION_ID')), text(row.get('SKU/ITEM_NUMBER')))
                    people[key].add((text(row.get('HIRER_NAME')), text(row.get('EMPLOYER_NAME'))))
                    for prefix in ('TRAN_START', 'TRAN_END'):
                        timestamp = actual_time(row.get(prefix + '_DATE'), row.get(prefix + '_TIME'))
                        if timestamp:
                            row[prefix + '_DATE'], row[prefix + '_TIME'] = timestamp.date(), timestamp.time()
                    yield row

    facts, _, excluded, _ = read_movements(records(), through)
    return facts, people, excluded


def sales_days(reader, path):
    """Gross units across elapsed 05:00 days between first and last positive draws."""
    reference, rows = reader(path)
    low, through = source_bounds(reference)
    daily = defaultdict(float)
    for row in rows:
        qty = float(row.get('SALES_QUANTITY') or 0)
        if qty <= 0 or not text(row.get('COMPANY_NAME')):
            continue
        when = actual_time(row.get('SALES_DATE'), row.get('SALES_TIME'))
        if not when:
            return []
        if (low and when < low) or (through and when > through):
            continue
        daily[date_at(when)] += qty
    if not daily or not through:
        return []
    first, last = whole_dates(low or start_at(min(daily)), through)
    first, last = max(first, min(daily)), min(last, max(daily))
    return [(first + i * DAY, daily[first + i * DAY]) for i in range((last - first).days + 1)]
