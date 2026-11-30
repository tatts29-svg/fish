"""Editable MMG inspection workbook, generated on demand from the authorised register view."""
from datetime import date
from io import BytesIO
import re

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo


CATEGORIES = {'electrical': 'Electrical', 'height': 'Height safety', 'lifting': 'Lifting',
              'radio': 'Radios', 'radio_battery': 'Radio batteries', 'battery': 'Battery gear'}
_BASE = ('Equipment description', 'Physical asset ID / engraving', 'Scan barcode', 'Serial number', 'Inspection date',
         'Result', 'Next due', 'Inspector', 'Test tag / certificate no.', 'Location checked', 'Equipment group', 'Owner')
_EXTRA = {'electrical': ('Supply / equipment scope', 'Test type / readings'),
          'height': ('Date manufactured', 'Date first used', 'Inspection findings'),
          'lifting': ('WLL from stock (t)', 'Length from stock (m)', 'Lifting / inspection details'),
          'radio': ('Inspection findings',), 'radio_battery': ('Inspection findings',), 'battery': ('Inspection findings',)}
_SOURCE = ('Manufacturer / model', 'Action / notes', 'Register source / stock status', 'Storage location in export',
           'SiteIQ item number', 'Product / stock code')
_OWNER_TEST = ('Owner testing company', 'Owner testing month', 'Site tag colour', 'Compliance declaration',
               'Declared inspector', 'Electrical tester', 'Electrical test ID')
_COMPLIANCE = ('Equipment register', 'Assets covered') + _OWNER_TEST
_WORKBOOK = ('Recorded make', 'Recorded inspection company', 'Recorded inspector', 'Recorded inspection month',
             'Recorded electrical test ID', 'Annual inspection date')
_SERIAL_BASELINE = 'Serial number at download'
_SERIAL_ALLOWED = 'Serial number applies'
HEADERS = {k: _BASE + _EXTRA[k] + _SOURCE + _WORKBOOK + _OWNER_TEST + (_SERIAL_BASELINE, _SERIAL_ALLOWED) for k in CATEGORIES}
HEADERS['radio_battery'] = tuple(h for h in HEADERS['radio_battery'] if h not in ('Serial number', _SERIAL_BASELINE, _SERIAL_ALLOWED))
_STOCK = ('Category', 'Equipment group', 'Equipment description', 'Product / stock code', 'Stock barcode',
          'Owner', 'Available stock', 'Quantity issued', 'Quantity returned') + _OWNER_TEST
_LATEST = ('Category', 'Equipment description', 'Physical asset ID / engraving', 'Serial number', 'Inspection date',
           'Result', 'Next due', 'Inspector', 'Test tag / certificate no.', 'Action / notes', 'SiteIQ item number')
_DATES = {'Inspection date', 'Next due', 'Date manufactured', 'Date first used', 'Annual inspection date'}
_IDENTIFIERS = {'Scan barcode', 'Physical asset ID / engraving', 'Serial number', 'Test tag / certificate no.', 'SiteIQ item number',
                'Product / stock code', 'Stock barcode', 'Recorded electrical test ID', 'Electrical test ID', _SERIAL_BASELINE}
_INPUT = {'Physical asset ID / engraving', 'Serial number', 'Inspection date', 'Result', 'Next due', 'Inspector',
          'Test tag / certificate no.', 'Location checked', 'Date manufactured', 'Date first used', 'Inspection findings',
          'Lifting / inspection details', 'Test type / readings', 'Manufacturer / model', 'Action / notes'}
_FONT = Font(name='Calibri', color='243542', size=11)
_INPUT_FONT = Font(name='Calibri', color='155775', size=11)
_INPUT_FILL = PatternFill('solid', fgColor='E9F5FA')
_DISABLED_FILL = PatternFill('solid', fgColor='D9DEE3')
_DARK_FILL = PatternFill('solid', fgColor='202D39')
_HEADING = Font(name='Calibri', bold=True, color='FFFFFF', size=11)


def _value(cell, value):
    if isinstance(value, str):
        # A serial, tag or user-entered note starting with '=' is still literal text.
        cell.value = ILLEGAL_CHARACTERS_RE.sub('', value)[:32767]
        cell.data_type = 's'
    else:
        cell.value = value


def _sheet(book, title, caption, headers, records, *, editable=False, source=""):
    sheet = book.create_sheet(title)
    columns = len(headers)
    last = get_column_letter(columns)
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = 'C5'
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=columns)
    banner = sheet['A1']
    banner.value = f'MMG Dugald River  /  {title}'
    banner.fill = _DARK_FILL
    banner.font = Font(name='Calibri', size=18, color='FFFFFF', bold=True)
    banner.alignment = Alignment(vertical='center', indent=1)
    sheet.row_dimensions[1].height = 36
    sheet.merge_cells(start_row=2, start_column=1, end_row=2, end_column=columns)
    _value(sheet['A2'], caption)
    sheet['A2'].alignment = Alignment(wrap_text=True, vertical='center', indent=1)
    sheet['A2'].fill = PatternFill('solid', fgColor='FBEADE')
    sheet.row_dimensions[2].height = 29
    if source:
        sheet.merge_cells(start_row=3, start_column=1, end_row=3, end_column=columns)
        _value(sheet['A3'], source)
        sheet['A3'].font = _FONT
        sheet.row_dimensions[3].height = 18
    for column, header in enumerate(headers, 1):
        cell = sheet.cell(4, column, header)
        cell.font, cell.fill = _HEADING, _DARK_FILL
        cell.alignment = Alignment(vertical='center', wrap_text=True)
        width = max(17, min(34, len(header) + 5))
        if header in ('Equipment description', 'Action / notes', 'Inspection findings'):
            width = 48
        sheet.column_dimensions[get_column_letter(column)].width = width
        if header in (_SERIAL_BASELINE, _SERIAL_ALLOWED):
            sheet.column_dimensions[get_column_letter(column)].hidden = True
    sheet.row_dimensions[4].height = 31
    no_serial = DataValidation(type='custom', formula1='FALSE', allow_blank=True, showErrorMessage=True, errorStyle='stop')
    no_serial.error = 'Identify this battery by its asset number or engraving.'
    for index, record in enumerate(records or [{}], 5):
        for column, header in enumerate(headers, 1):
            cell = sheet.cell(index, column)
            entry = record.get(header)
            if header in _DATES:
                if entry:
                    entry = date.fromisoformat(entry)
                cell.number_format = 'dd mmm yyyy'
            elif header in _IDENTIFIERS:
                if entry is not None:
                    entry = str(entry)
                cell.number_format = '@'
            _value(cell, entry)
            if header == 'Serial number' and record.get(_SERIAL_ALLOWED) is False:
                cell.fill = _DISABLED_FILL
                if editable:
                    no_serial.add(cell)
            elif editable and header in _INPUT:
                cell.font, cell.fill = _INPUT_FONT, _INPUT_FILL
            else:
                cell.font = _FONT
            cell.alignment = Alignment(vertical='center', wrap_text=header in ('Equipment description', 'Action / notes'))
        sheet.row_dimensions[index].height = 29
    name = 'MMG' + title.replace(' ', '')
    table = Table(displayName=name, ref=f'A4:{last}{sheet.max_row}')
    table.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=False, showColumnStripes=False)
    sheet.add_table(table)
    if editable:
        results = DataValidation(type='list', formula1='"Pass,Fail,Withdrawn"', allow_blank=True, showErrorMessage=True)
        results.error = 'Select a recorded inspection result.'
        sheet.add_data_validation(results)
        result_col = get_column_letter(headers.index('Result') + 1)
        results.add(f'{result_col}5:{result_col}1048576')
        if no_serial.sqref:
            sheet.add_data_validation(no_serial)
    sheet.print_title_rows = '1:4'
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = 'landscape'
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A3
    sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 1, 0


def _month_text(month):
    return date.fromisoformat(month + '-01').strftime('%B %Y') if month else None


def _owner_testing(record):
    testing = record.get('coates_declaration') or record.get('owner_testing') or {}
    electrical = testing.get('category') == 'electrical'
    return {'Owner testing company': testing.get('company'), 'Owner testing month': _month_text(testing.get('month')),
            'Site tag colour': testing.get('colour'), 'Compliance declaration': testing.get('label'),
            'Declared inspector': None if electrical else testing.get('inspector'),
            'Electrical tester': testing.get('inspector') if electrical else None, 'Electrical test ID': testing.get('test_no')}


def _register_groups(record):
    groups = record.get('registers') or [record['category']]
    return [group for group in dict.fromkeys(groups) if group in CATEGORIES]


def _compliance_summary(declarations, assets):
    rows = {}

    def add(group, record, count):
        details = _owner_testing(record)
        if details['Owner testing company']:
            key = (group, *details.values())
            if key not in rows:
                rows[key] = {'Equipment register': group, 'Assets covered': 0, **details}
            rows[key]['Assets covered'] += count

    for category, declaration in declarations.items():
        if category in CATEGORIES:
            add(CATEGORIES[category], {'coates_declaration': declaration}, 0)
    for asset in assets:
        declaration = asset.get('coates_declaration') or {}
        group = CATEGORIES[declaration['category']] if declaration else 'All registered equipment'
        add(group, asset, 1)
    return sorted(rows.values(), key=lambda r: (r['Owner testing company'], r['Equipment register']))


def _identity(asset):
    site = asset.get('source') == 'site' or asset['id'].startswith('site:')
    status = asset.get('stock_status') or asset.get('source')
    if site:
        status = 'Site register'
    elif asset.get('in_inventory') is False:
        status = 'Earlier rental inventory'
    evidence = asset.get('workbook_evidence') or {}
    serial_applies = asset.get('serial_applicable', True)
    serial = asset.get('serial') if serial_applies else None
    return {'Equipment description': asset['description'], 'Physical asset ID / engraving': asset.get('physical_ref'),
            'Scan barcode': asset.get('barcode'), 'Serial number': serial, 'Equipment group': asset.get('subtype'), 'Owner': asset.get('owner'),
            'Supply / equipment scope': asset.get('scope'),
            'Register source / stock status': status, 'Storage location in export': asset.get('location'),
            'SiteIQ item number': None if site else asset.get('source_ref'),
            'Product / stock code': asset.get('source_ref') if site else asset.get('product_code'),
            _SERIAL_BASELINE: serial, _SERIAL_ALLOWED: serial_applies, 'Recorded make': evidence.get('make'),
            'Recorded inspection company': evidence.get('inspection_company'), 'Recorded inspector': evidence.get('inspector'),
            'Recorded inspection month': _month_text(evidence.get('inspection_month')),
            'Recorded electrical test ID': evidence.get('electrical_test_no'), 'Annual inspection date': evidence.get('annual_inspected_on'),
            **_owner_testing(asset)}


def build(register):
    book = Workbook()
    book.remove(book.active)
    book.properties.title = 'MMG equipment inspection register'
    book.properties.creator = 'MMG Dugald River tool store'
    entries = {k: [] for k in CATEGORIES}
    latest, stock, scoped_assets = [], [], []
    for asset in register['assets']:
        groups = _register_groups(asset)
        if not groups:
            continue
        scoped_assets.append(asset)
        row = _identity(asset)
        for group in groups:
            entries[group].append(row)
        check = asset.get('latest')
        if check:
            latest.append({**row, 'Category': CATEGORIES[groups[0]], 'Inspection date': check['inspected_on'],
                           'Next due': check.get('due_on'), 'Result': check['result'].capitalize(),
                           'Inspector': check.get('inspector'), 'Test tag / certificate no.': check.get('tag'),
                           'Action / notes': check.get('notes')})
    for line in register.get('stock_lines', ()):
        groups = _register_groups(line)
        if not groups:
            continue
        group = groups[0]
        stock.append({'Category': ', '.join(CATEGORIES[g] for g in groups), 'Equipment group': line['subtype'],
                      'Equipment description': line['description'], 'Product / stock code': line['source_ref'],
                      'Stock barcode': line.get('barcode'), 'Owner': line.get('owner'), 'Available stock': line.get('available'),
                      'Quantity issued': line.get('issued'), 'Quantity returned': line.get('returned'), **_owner_testing(line)})
        if group in ('lifting', 'height'):
            template = {'Equipment description': line['description'], 'Equipment group': line['subtype'],
                        'Owner': line.get('owner'), 'Register source / stock status': 'Individual tag entry',
                        'Storage location in export': line.get('location'), 'Product / stock code': line['source_ref'],
                        **_owner_testing(line)}
            spec = re.match(r'^SLING,ENDLESS,RND,(\d+(?:\.\d+)?)T,(\d+(?:\.\d+)?)M\b', line['description'], re.I)
            if spec:
                template['WLL from stock (t)'], template['Length from stock (m)'] = map(float, spec.groups())
            if line.get('wll_t') is not None:
                template['WLL from stock (t)'] = line['wll_t']
            if line.get('length_m') is not None:
                template['Length from stock (m)'] = line['length_m']
            entries[group].append(template)
    source = register.get('catalogue_notice') or ('Rental Stock · ' + str(register['as_at']) + ' AEST' if register.get('as_at') else '')
    for group, title in CATEGORIES.items():
        caption = ('Identify each radio battery by its asset number or engraving.' if group == 'radio_battery' else
                   'Enter serial numbers in the blue cells in column D.')
        caption += ' For an inspection, enter its date, result and inspector. Edit one row per asset across the register sheets.'
        sheet_source = source
        if group in ('lifting', 'height'):
            caption += ' For stock lines, enter each physical tag on its own row.'
        declaration = register.get('coates_declarations', {}).get(group) or {}
        if declaration.get('inspector'):
            if group == 'electrical':
                label = f"{declaration['company']} · Electrical tester · {declaration['inspector']}"
                if declaration.get('test_no'):
                    label += f" · Electrical test ID {declaration['test_no']}"
            else:
                label = f"{declaration['company']} {title.lower()} inspector · {declaration['inspector']}"
            sheet_source = '  |  '.join(filter(None, (source, label)))
        _sheet(book, title, caption, HEADERS[group], entries[group], editable=True, source=sheet_source)
    _sheet(book, 'Stock quantities', 'Sales Stock' + (' · ' + str(register['sales_as_at']) + ' AEST' if register.get('sales_as_at') else '')
           + '. Each line identifies a product type.', _STOCK, stock, source=register.get('catalogue_notice') or '')
    _sheet(book, 'Latest inspections', 'Latest recorded inspection per individual asset. Use the category sheets to enter new results.',
           _LATEST, latest)
    _sheet(book, 'Compliance', 'Owner declarations for the November shutdown. Asset counts cover individually identified equipment. See the category sheets for evidence recorded against each item.',
           _COMPLIANCE, _compliance_summary(register.get('coates_declarations', {}), scoped_assets))
    destination = BytesIO()
    try:
        book.save(destination)
        return destination.getvalue()
    finally:
        book.close()
