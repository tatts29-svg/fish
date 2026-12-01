"""Editable MMG inspection workbook, generated on demand from the authorised register view."""
from calendar import month_name
from datetime import date
from io import BytesIO
import re
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.comments import Comment
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, TwoCellAnchor
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.utils.units import pixels_to_EMU
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.writer.excel import ExcelWriter
from PIL import Image

from tag_colours import TAG_PERIODS, declaration_tag

from portal_design import DESIGN_CREDIT, DESIGN_ID, DESIGNER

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
_INDIVIDUAL_STATUS = 'Individual inspection status'
_STATUS_LABELS = {'overdue': 'Overdue', 'due': 'Due today', 'due_soon': 'Due within 30 days',
                  'failed': 'Failed', 'withdrawn': 'Withdrawn', 'passed': 'Pass recorded'}
_FOLLOW_UP = {'Overdue', 'Due today', 'Due within 30 days', 'Failed', 'Withdrawn'}
_SERIAL_BASELINE = 'Serial number at download'
_SERIAL_ALLOWED = 'Serial number applies'
HEADERS = {k: _BASE + _EXTRA[k] + _SOURCE + _WORKBOOK + _OWNER_TEST + (_INDIVIDUAL_STATUS, _SERIAL_BASELINE, _SERIAL_ALLOWED)
           for k in CATEGORIES}
HEADERS['radio_battery'] = tuple(h for h in HEADERS['radio_battery'] if h not in ('Serial number', _SERIAL_BASELINE, _SERIAL_ALLOWED))
_STOCK = ('Category', 'Equipment group', 'Equipment description', 'Product / stock code', 'Stock barcode',
          'Owner', 'Available stock', 'Quantity issued', 'Quantity returned') + _OWNER_TEST
_LATEST = ('Category', 'Equipment description', 'Physical asset ID / engraving', 'Serial number', 'Inspection date',
           'Result', 'Next due', 'Inspector', 'Test tag / certificate no.', 'Action / notes', 'SiteIQ item number')
_RADIO_READINGS = ('Physical asset ID / engraving', 'Serial read from photo', 'Provisional reading',
                   'Register serial', 'Inventory match')
_RADIO_LINK = {'matched': 'Linked to register', 'unlinked': 'Inventory link pending',
               'ambiguous': 'Multiple inventory matches', 'conflict': 'Review serial numbers'}
_DATES = {'Inspection date', 'Next due', 'Date manufactured', 'Date first used', 'Annual inspection date'}
_IDENTIFIERS = {'Scan barcode', 'Physical asset ID / engraving', 'Serial number', 'Test tag / certificate no.', 'SiteIQ item number',
                'Product / stock code', 'Stock barcode', 'Recorded electrical test ID', 'Electrical test ID', _SERIAL_BASELINE,
                'Serial read from photo', 'Provisional reading', 'Register serial'}
_INPUT = {'Physical asset ID / engraving', 'Serial number', 'Inspection date', 'Result', 'Next due', 'Inspector',
          'Test tag / certificate no.', 'Location checked', 'Date manufactured', 'Date first used', 'Inspection findings',
          'Lifting / inspection details', 'Test type / readings', 'Manufacturer / model', 'Action / notes'}
_FONT = Font(name='Calibri', color='243542', size=11)
_INPUT_FONT = Font(name='Calibri', color='155775', size=11)
_INPUT_FILL = PatternFill('solid', fgColor='E9F5FA')
_DISABLED_FILL = PatternFill('solid', fgColor='D9DEE3')
_DARK_FILL = PatternFill('solid', fgColor='202D39')
_HEADING = Font(name='Calibri', bold=True, color='FFFFFF', size=11)
_FOLLOW_UP_FILL = PatternFill('solid', fgColor='FCE7D7')
_FOLLOW_UP_FONT = Font(name='Calibri', color='75300D', bold=True, size=11)
_TAG_STYLES = {
    name: (PatternFill('solid', fgColor=hex_colour.lstrip('#')),
           Font(name='Calibri', bold=True, color='FFFFFF' if name == 'Blue' else '000000', size=10))
    for _, name, hex_colour, _ in TAG_PERIODS
}


def _value(cell, value):
    if isinstance(value, str):
        # A serial, tag or user-entered note starting with '=' is still literal text.
        cell.value = ILLEGAL_CHARACTERS_RE.sub('', value)[:32767]
        cell.data_type = 's'
    else:
        cell.value = value


class _PhotoWorkbookWriter(ExcelWriter):
    def _write_images(self):
        # Each drawing has its own cell anchor. All uses of a product point to one JPEG.
        self._images = list({image.path: image for image in self._images}.values())
        super()._write_images()


def _thumbnails(register, images):
    result = {}
    if not images:
        return result
    urls = dict.fromkeys(row.get('photo_url') for group in ('assets', 'stock_lines')
                         for row in register.get(group, ()))
    for url in urls:
        if not url or not url.startswith('/report-media/'):
            continue
        media = images.get(url.removeprefix('/report-media/'))
        if not media:
            continue
        try:
            with Image.open(BytesIO(media[1])) as source:
                source.draft(source.mode, (128, 128))
                source.thumbnail((128, 128), Image.Resampling.LANCZOS)
                rgba = source.convert('RGBA')
                picture = Image.new('RGB', source.size, 'white')
                picture.paste(rgba, mask=rgba.getchannel('A'))
                output = BytesIO()
                picture.save(output, format='JPEG', quality=85)
        except (OSError, ValueError, Image.DecompressionBombError):
            continue
        result[url] = (f'/xl/media/product{len(result) + 1}.jpeg', output.getvalue())
    return result


def _place_thumbnail(sheet, cell, photo):
    path, data = photo
    image = ExcelImage(BytesIO(data))
    image._path = path
    scale = 44 / max(image.width, image.height)
    width, height = round(image.width * scale), round(image.height * scale)
    left, top = 4 + (44 - width) // 2, 4 + (44 - height) // 2
    # Both corners sit inside the description cell so filtering/sorting keeps the image with its item.
    start = AnchorMarker(col=cell.column - 1, row=cell.row - 1,
                         colOff=pixels_to_EMU(left), rowOff=pixels_to_EMU(top))
    end = AnchorMarker(col=start.col, row=start.row,
                       colOff=pixels_to_EMU(left + width), rowOff=pixels_to_EMU(top + height))
    image.anchor = TwoCellAnchor(editAs='twoCell', _from=start, to=end)
    sheet.add_image(image)
    cell.alignment = Alignment(horizontal='left', vertical='center', wrap_text=True, indent=6)


def _sheet(book, title, caption, headers, records, *, editable=False, source="", tag_guide=False, photos=None):
    sheet = book.create_sheet(title)
    columns = len(headers)
    last = get_column_letter(columns)
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = 'C5'
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=2 if tag_guide else columns)
    banner = sheet['A1']
    banner.value = f'MMG Dugald River  /  {title}'
    banner.fill = _DARK_FILL
    banner.font = Font(name='Calibri', size=18, color='FFFFFF', bold=True)
    banner.alignment = Alignment(vertical='center', indent=1, shrink_to_fit=True)
    sheet.row_dimensions[1].height = 40 if tag_guide else 36
    if tag_guide:
        centre = Alignment(horizontal='center', vertical='center', wrap_text=True)
        label = sheet['C1']
        label.value = 'Coates tag colours\nby month'
        label.fill, label.font, label.alignment = _DARK_FILL, _HEADING, centre
        for col, (months, name, _, _) in enumerate(TAG_PERIODS, 4):
            cell = sheet.cell(1, col, f'{name}\n{month_name[months[0]]}–{month_name[months[-1]]}')
            cell.fill, cell.font = _TAG_STYLES[name]
            cell.alignment = centre
    sheet.merge_cells(start_row=2, start_column=1, end_row=2, end_column=columns)
    if photos and any(record.get('photo_url') in photos for record in records):
        caption += ' Photos show the product type.'
    _value(sheet['A2'], f'{caption}  ·  {DESIGN_CREDIT}')
    sheet.oddFooter.center.text = DESIGN_CREDIT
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
        individual_follow_up = record.get(_INDIVIDUAL_STATUS) in _FOLLOW_UP
        photo = photos.get(record.get('photo_url')) if photos else None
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
            if header == _INDIVIDUAL_STATUS and individual_follow_up:
                cell.fill, cell.font = _FOLLOW_UP_FILL, _FOLLOW_UP_FONT
            elif entry and (header == 'Site tag colour' or
                            (header == 'Compliance declaration' and not individual_follow_up)):
                style = _TAG_STYLES.get(record.get('Site tag colour'))
                if style and (header == 'Site tag colour' or record.get('Owner testing company') == 'Coates'):
                    cell.fill, cell.font = style
            cell.alignment = Alignment(vertical='center', wrap_text=header in ('Equipment description', 'Action / notes'))
            if header == 'Equipment description' and photo:
                _place_thumbnail(sheet, cell, photo)
                if record.get('photo_caption'):
                    cell.comment = Comment(record['photo_caption'], 'Product reference')
                sheet.column_dimensions[cell.column_letter].width = 56
        sheet.row_dimensions[index].height = 41 if photo else 29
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
    if not isinstance(month, str) or len(month) != 7:
        return None
    try:
        return date.fromisoformat(month + '-01').strftime('%B %Y')
    except ValueError:
        return None


def _owner_testing(record):
    declaration = record.get('coates_declaration') or {}
    testing = declaration or record.get('owner_testing') or {}
    electrical = testing.get('category') == 'electrical'
    tag = declaration_tag(declaration.get('month')) if declaration.get('category') in ('electrical', 'height', 'lifting') else None
    colour = tag['name'] if tag else None
    if not declaration:
        colour = testing.get('colour')
    return {'Owner testing company': testing.get('company'), 'Owner testing month': _month_text(testing.get('month')),
            'Site tag colour': colour, 'Compliance declaration': testing.get('label'),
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
    return {'Equipment description': asset['description'], 'photo_url': asset.get('photo_url'),
            'photo_caption': asset.get('photo_caption'),
            'Physical asset ID / engraving': asset.get('physical_ref'),
            'Scan barcode': asset.get('barcode'), 'Serial number': serial, 'Equipment group': asset.get('subtype'), 'Owner': asset.get('owner'),
            'Supply / equipment scope': asset.get('scope'),
            'Register source / stock status': status, 'Storage location in export': asset.get('location'),
            'SiteIQ item number': None if site else asset.get('source_ref'),
            'Product / stock code': asset.get('source_ref') if site else asset.get('product_code'),
            _SERIAL_BASELINE: serial, _SERIAL_ALLOWED: serial_applies, 'Recorded make': evidence.get('make'),
            'Recorded inspection company': evidence.get('inspection_company'), 'Recorded inspector': evidence.get('inspector'),
            'Recorded inspection month': _month_text(evidence.get('inspection_month')),
            'Recorded electrical test ID': evidence.get('electrical_test_no'), 'Annual inspection date': evidence.get('annual_inspected_on'),
            _INDIVIDUAL_STATUS: _STATUS_LABELS.get(asset.get('status')),
            **_owner_testing(asset)}


def build(register, *, images=None):
    book = Workbook()
    book.remove(book.active)
    book.properties.title = 'MMG equipment inspection register'
    book.properties.creator = DESIGNER
    book.properties.keywords = DESIGN_ID
    photos = _thumbnails(register, images)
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
                      'photo_url': line.get('photo_url'), 'photo_caption': line.get('photo_caption'),
                      'Equipment description': line['description'], 'Product / stock code': line['source_ref'],
                      'Stock barcode': line.get('barcode'), 'Owner': line.get('owner'), 'Available stock': line.get('available'),
                      'Quantity issued': line.get('issued'), 'Quantity returned': line.get('returned'), **_owner_testing(line)})
        if group in ('lifting', 'height'):
            template = {'Equipment description': line['description'], 'Equipment group': line['subtype'],
                        'photo_url': line.get('photo_url'), 'photo_caption': line.get('photo_caption'),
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
        if group == 'radio' and register.get('radio_photo_records'):
            caption += ' See Radio label readings for the photographed SD marks and provisional serials.'
        if group == 'radio' and register.get('radio_photo_notice'):
            sheet_source = '  |  '.join(filter(None, (source, register['radio_photo_notice'])))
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
        _sheet(book, title, caption, HEADERS[group], entries[group], editable=True, source=sheet_source,
               tag_guide=group in ('electrical', 'height', 'lifting'), photos=photos)
    readings = register.get('radio_photo_records', ())
    if readings:
        serials = {asset['id']: asset.get('serial') for asset in scoped_assets}
        label_rows = []
        for reading in readings:
            state = _RADIO_LINK[reading['status']]
            if reading['status'] == 'conflict' and not reading.get('asset_id'):
                state = 'Review inventory match'
            elif reading['status'] == 'matched' and reading.get('match') == 'archived_reference':
                state = 'Linked by earlier rental record'
            label_rows.append({'Physical asset ID / engraving': reading['mark'], 'Serial read from photo': reading.get('serial'),
                               'Provisional reading': reading.get('candidate'), 'Register serial': serials.get(reading.get('asset_id')),
                               'Inventory match': state})
        _sheet(book, 'Radio label readings',
               'SD marks and serials transcribed from handset photographs. Confirm provisional readings on the handset.',
               _RADIO_READINGS, label_rows)
    _sheet(book, 'Stock quantities', 'Sales Stock' + (' · ' + str(register['sales_as_at']) + ' AEST' if register.get('sales_as_at') else '')
           + '. Each line identifies a product type.', _STOCK, stock, source=register.get('catalogue_notice') or '', photos=photos)
    _sheet(book, 'Latest inspections', 'Latest recorded inspection per individual asset. Use the category sheets to enter new results.',
           _LATEST, latest, photos=photos)
    _sheet(book, 'Compliance', 'Owner declarations are dated to their testing month. Asset counts cover individually identified equipment. See Latest inspections for individual results.',
           _COMPLIANCE, _compliance_summary(register.get('coates_declarations', {}), scoped_assets), tag_guide=True)
    destination = BytesIO()
    try:
        with ZipFile(destination, 'w', ZIP_DEFLATED) as archive:
            _PhotoWorkbookWriter(book, archive).write_data()
        return destination.getvalue()
    finally:
        book.close()
