"""Read the SiteIQ evidence used to build shutdown averages."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal

from consumable_usage import TRANSACTION_SHEETS
from historical_cards import DAY, SECOND, date_at, start_at, whole_dates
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


def counter_period(book, start, end):
    """Aggregate full operating days for the counter charts. No identities leave this function."""
    from build_store_ops import _shift, _who
    from build_tool_holding import _ref, _sheet
    from consumable_usage import number, quantity

    reference = _ref(book)
    if (not set(TRANSACTION_SHEETS).issubset(book.sheetnames) or
            any(text(reference.get(key)) for key in ('INVOICED_CUSTOMER', 'CONTRACTOR', 'HIRER', 'TOOL_STORE'))):
        return None
    low, high = source_bounds(reference)
    if not low or not high or low > start or high < end:
        return None
    first, last = whole_dates(start, end)
    if start != start_at(first) or end + SECOND != start_at(last + DAY) or last < first:
        return None
    days = [first + i * DAY for i in range((last - first).days + 1)]
    hours = {kind: [0] * 24 for kind in ('issue', 'return', 'sale')}
    people, companies = defaultdict(set), defaultdict(set)
    shift_units = {'day': Decimal(0), 'night': Decimal(0)}
    daily_tools, daily_units = defaultdict(int), defaultdict(Decimal)

    def count(at, kind, person, company, qty):
        day, shift = date_at(at), _shift(at.hour)
        hours[kind][at.hour] += 1
        if person:
            people[day, shift].add(_who(person))
            people[day, 'all'].add(_who(person))
        if company:
            companies[day].add(_who(company))
        if kind == 'issue':
            daily_tools[day] += qty
        elif kind == 'sale':
            shift_units[shift] += qty
            daily_units[day] += qty

    # One ledger scan collects the consumables as the existing rental resolver
    # reconciles each transaction/asset pair. A missing time cannot be placed
    # on a 05:00 reporting day, so it cannot support an hourly average.
    sales = {}
    complete = True
    def rows_with_sales(workbook, sheet):
        nonlocal complete
        for row in _sheet(workbook, sheet):
            category = text(row.get('PRODUCT_CATEGORY')).casefold()
            if category == 'rental':
                for prefix in ('TRAN_START', 'TRAN_END'):
                    raw_day, clock = row.get(prefix + '_DATE'), row.get(prefix + '_TIME')
                    if raw_day and actual_time(raw_day, clock) is None:
                        complete = False
                yield row
            if category != 'consumable':
                continue
            at = actual_time(row.get('TRAN_START_DATE'), row.get('TRAN_START_TIME'))
            if at is None:
                complete = False
                continue
            if not start <= at <= end:
                continue
            qty = quantity(row.get('QUANTITY'))
            if qty is None:
                complete = False
                continue
            if qty == 0:
                continue
            key = text(row.get('TRANSACTION_ID')), text(row.get('SKU/ITEM_NUMBER'))
            value = at, text(row.get('HIRER_NAME')), text(row.get('EMPLOYER_NAME')), qty
            if not all(key) or (key in sales and sales[key] != value):
                complete = False
            sales[key] = value

    hires, names, excluded = historical_rentals(book, rows_with_sales, end)
    if excluded or not complete:
        return None
    for key, (issued, returned, qty) in hires.items():
        for clock, kind in ((issued, 'issue'), (returned, 'return')):
            if clock and start <= (at := datetime.fromisoformat(clock)) <= end:
                if len(names[key]) != 1:
                    return None
                person, company = next(iter(names[key]))
                count(at, kind, person, company, qty)
    for at, person, company, qty in sales.values():
        count(at, 'sale', person, company, qty)
    return {'first': first.isoformat(), 'last': last.isoformat(), 'hours': hours,
            'tallies': {'people': sum(len(people[d, 'all']) for d in days),
                        'companies': sum(len(companies[d]) for d in days),
                        'day_people': sum(len(people[d, 'day']) for d in days),
                        'night_people': sum(len(people[d, 'night']) for d in days),
                        'day_units': number(shift_units['day']), 'night_units': number(shift_units['night'])},
            'tools': [daily_tools[d] for d in days], 'cons': [number(daily_units[d]) for d in days]}
