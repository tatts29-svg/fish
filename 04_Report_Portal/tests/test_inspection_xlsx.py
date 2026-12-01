from datetime import datetime
from io import BytesIO
import unittest
from zipfile import ZipFile

from openpyxl import load_workbook
from PIL import Image
from inspection_xlsx import build
from portal_design import DESIGN_ID


class InspectionWorkbook(unittest.TestCase):
    def setUp(self):
        latest = {"inspected_on": "2026-11-25", "due_on": "2027-02-25", "inspector": "Demo Inspector",
                  "result": "pass", "tag": "0009", "notes": "=A1"}
        self.reg = {"as_at": "2026-11-26T12:00", "sales_as_at": "2026-11-26T12:01",
                    "assets": [
                        {"category": "electrical", "id": "rental:001", "description": "=SUM(1,2)", "physical_ref": "001",
                         "source_ref": "002", "barcode": "COA~0050", "stock_status": "Available for Hire", "product_code": "ELEC",
                         "serial": "=008", "latest": latest},
                        {"category": "lifting", "id": "site:123", "description": "Round sling", "physical_ref": "S-4",
                         "source": "site", "source_ref": "STOCK-009"}],
                    "stock_lines": [{"category": "lifting", "subtype": "Endless round sling",
                                     "description": "SLING,ENDLESS,RND,1T,2M,WRS-010-020-E", "source_ref": "STOCK-009",
                                     "barcode": "00039", "available": 0, "returned": None, "issued": 12}]}

    def load(self):
        book = load_workbook(BytesIO(build(self.reg)))
        self.assertEqual(book.properties.creator, "Andrew Fisher")
        self.assertEqual(book.properties.keywords, DESIGN_ID)
        for sheet in book:
            self.assertIn("Created by Andrew Fisher", sheet["A2"].value)
            self.assertEqual(sheet.oddFooter.center.text, "Created by Andrew Fisher")
        self.addCleanup(book.close)
        return book

    def test_round_trip_does_not_duplicate_inspection_or_generate_stock_asset_ids(self):
        book = self.load()
        self.assertEqual(book.sheetnames[:6], ['Electrical', 'Height safety', 'Lifting', 'Radios', 'Radio batteries', 'Battery gear'])
        gear = book['Electrical']
        self.assertEqual(gear['A4'].value, 'Equipment description')
        self.assertEqual((gear['A5'].value, gear['A5'].data_type), ('=SUM(1,2)', 's'))
        self.assertEqual((gear['B5'].value, gear['B5'].number_format), ('001', '@'))
        self.assertEqual((gear['C4'].value, gear['C5'].value), ('Scan barcode', 'COA~0050'))
        self.assertEqual((gear['D5'].value, gear['D5'].data_type), ('=008', 's'))
        self.assertIsNone(gear['F5'].value)
        self.assertIsNone(gear['E5'].value)
        self.assertEqual(gear['S5'].value, '002')
        self.assertEqual(gear.freeze_panes, 'C5')
        self.assertEqual(len(gear.data_validations.dataValidation), 1)
        history = book['Latest inspections']
        self.assertEqual(history['E5'].value, datetime(2026, 11, 25))
        self.assertEqual(history['F5'].value, 'Pass')
        self.assertEqual((history['J5'].value, history['J5'].data_type), ('=A1', 's'))
        lift = book['Lifting']
        self.assertEqual(lift['B5'].value, 'S-4')
        self.assertIsNone(lift['T5'].value)
        self.assertEqual(lift['U5'].value, 'STOCK-009')
        self.assertIsNone(lift['B6'].value)
        self.assertEqual((lift['M6'].value, lift['N6'].value), (1, 2))
        stock = book['Stock quantities']
        self.assertEqual(stock['G5'].value, 0)
        self.assertIsNone(stock['I5'].value)
        self.assertEqual(stock['E5'].value, '00039')

    def test_availability_notice_on_entry_and_stock_sheets(self):
        self.reg['catalogue_notice'] = 'Showing saved register records.'
        book = self.load()
        for sheet in ('Electrical', 'Height safety', 'Lifting', 'Radios', 'Radio batteries', 'Battery gear', 'Stock quantities'):
            self.assertEqual(book[sheet]['A3'].value, self.reg['catalogue_notice'])

    def test_radio_label_readings_preserve_fleet_count_and_provisional_values(self):
        confirmed = {'mark': 'SD-DEMO/01', 'serial': '000123', 'status': 'matched', 'asset_id': 'rental:001'}
        provisional = {'mark': 'SD-DEMO/02', 'candidate': '000007', 'status': 'matched', 'asset_id': 'rental:002'}
        unlinked = {'mark': 'SD-DEMO/03', 'serial': '000135', 'status': 'unlinked'}
        conflict = {'mark': 'SD-DEMO/04', 'serial': '000146', 'recorded_serial': '000147',
                    'status': 'conflict', 'asset_id': 'rental:004'}
        self.reg['radio_photo_records'] = [confirmed, provisional, unlinked, conflict]
        self.reg['assets'] = [dict(category='radio', description='Sample handset', physical_ref=record['mark'],
                                   id=record['asset_id'], serial=serial, radio_photo=record)
                              for record, serial in [(confirmed, '000123'), (provisional, ''), (conflict, '000147')]]
        book = self.load()
        radios = book['Radios']
        self.assertEqual(radios.max_row, 7)
        self.assertEqual([radios[f'D{i}'].value for i in (5, 6, 7)], ['000123', None, '000147'])
        labels = book['Radio label readings']
        self.assertEqual(labels.max_row, 8)
        self.assertEqual([labels[f'{c}6'].value for c in 'ABCDE'],
                         ['SD-DEMO/02', None, '000007', None, 'Linked to register'])
        self.assertEqual(labels['C6'].number_format, '@')
        self.assertEqual(labels['E7'].value, 'Inventory link pending')
        self.assertEqual([labels[f'{c}8'].value for c in 'BDE'], ['000146', '000147', 'Review serial numbers'])

    def test_embeds_one_small_photo_for_repeated_items_across_register_and_stock_sheets(self):
        image = BytesIO()
        Image.new('RGB', (450, 300), 'navy').save(image, 'PNG')
        media = {'example.png': ('image/png', image.getvalue()), 'corrupt.png': ('image/png', b'bad')}
        self.reg['assets'][0]['photo_url'] = '/report-media/example.png'
        self.reg['assets'][0]['photo_caption'] = 'Example supplier catalogue'
        self.reg['assets'][1]['photo_url'] = '/report-media/corrupt.png'
        self.reg['assets'].append(dict(self.reg['assets'][1], id='site:124', photo_url='https://example.invalid/photo.jpg'))
        self.reg['stock_lines'][0]['photo_url'] = '/report-media/example.png'
        output = build(self.reg, images=media)
        with ZipFile(BytesIO(output)) as archive:
            pictures = [name for name in archive.namelist() if name.startswith('xl/media/')]
            self.assertEqual(len(pictures), 1)
            with Image.open(BytesIO(archive.read(pictures[0]))) as thumbnail:
                self.assertEqual(thumbnail.size, (128, 85))
        book = load_workbook(BytesIO(output))
        self.addCleanup(book.close)
        for name, image_cell in [('Electrical', 'A5'), ('Latest inspections', 'B5'),
                                 ('Stock quantities', 'C5'), ('Lifting', 'A7')]:
            sheet = book[name]
            self.assertEqual(len(sheet._images), 1)
            anchor = sheet._images[0].anchor
            cell = sheet[image_cell]
            self.assertEqual(anchor.editAs, 'twoCell')
            self.assertEqual((anchor._from.row, anchor._from.col), (cell.row - 1, cell.column - 1))
            self.assertEqual((anchor.to.row, anchor.to.col), (anchor._from.row, anchor._from.col))
            self.assertEqual(cell.alignment.indent, 6)
            self.assertGreater(sheet.row_dimensions[cell.row].height, 36)
        self.assertEqual(book['Electrical']['A5'].value, '=SUM(1,2)')
        self.assertEqual(book['Electrical']['A5'].comment.text, 'Example supplier catalogue')
        self.assertIn('Photos show the product type.', book['Electrical']['A2'].value)
        self.assertEqual(book['Electrical']['D5'].value, '=008')
        self.assertEqual(book['Lifting'].row_dimensions[5].height, 29)
        self.assertEqual(book['Lifting']['A5'].alignment.indent, 0)

    def test_retired_equipment_is_absent_from_download_and_compliance_counts(self):
        owner = {"company": "MMG", "month": "2026-11", "colour": "Yellow"}
        asset = self.reg['assets'][0]
        asset.update(category='other', registers=['other', 'radio', 'battery'], owner_testing=owner)
        self.reg['assets'].append(dict(asset, id='rental:009', registers=['other'], description='Cable hook'))
        self.reg['stock_lines'].append(dict(self.reg['stock_lines'][0], category='other', description='Cable ties'))
        book = self.load()
        self.assertNotIn('Other equipment', book.sheetnames)
        self.assertEqual(book['Radios']['A5'].value, asset['description'])
        self.assertEqual(book['Battery gear']['A5'].value, asset['description'])
        self.assertEqual(book['Latest inspections'].max_row, 5)
        self.assertEqual(book['Latest inspections']['A5'].value, 'Radios')
        self.assertEqual(book['Stock quantities'].max_row, 5)
        self.assertEqual(book['Compliance']['B5'].value, 1)

    def test_shared_radio_battery_and_mmg_evidence_stay_with_one_asset(self):
        asset = self.reg["assets"][0]
        asset.update(category="radio", registers=["radio", "battery"], owner="MMG", physical_ref="SD007",
                     serial="00123", owner_testing={"company": "MMG", "month": "2026-11", "colour": "Yellow"},
                     workbook_evidence={"make": "Unit make", "inspection_company": "Example", "inspector": "Tester",
                                        "inspection_month": "2026-11", "annual_inspected_on": "2026-09-03",
                                        "electrical_test_no": "00157"})
        book = self.load()
        self.assertIsNone(book["Electrical"]["A5"].value)
        for name in ("Radios", "Battery gear"):
            sheet = book[name]
            cells = dict(zip([c.value for c in sheet[4]], sheet[5]))
            self.assertEqual(cells['Physical asset ID / engraving'].value, 'SD007')
            self.assertEqual(cells['Serial number'].value, '00123')
            self.assertEqual(cells['Recorded inspection company'].value, 'Example')
            self.assertEqual(cells['Recorded inspector'].value, 'Tester')
            self.assertEqual(cells['Recorded inspection month'].value, 'November 2026')
            self.assertEqual(cells['Recorded electrical test ID'].value, '00157')
            self.assertEqual(cells['Owner testing month'].value, 'November 2026')
            self.assertEqual(cells['Site tag colour'].value, 'Yellow')
            self.assertEqual(cells['Annual inspection date'].value, datetime(2026, 9, 3))
            self.assertIsNone(cells['Inspection date'].value)
            self.assertIsNone(cells['Result'].value)
            baseline = cells['Serial number at download']
            self.assertEqual(baseline.value, '00123')
            self.assertTrue(sheet.column_dimensions[baseline.column_letter].hidden)
        self.assertEqual(book["Latest inspections"].max_row, 5)

    def test_declarations_export_separately_from_workbook_results_and_split_radio_batteries(self):
        electrical = dict(label="Coates compliant", company="Coates", category="electrical", month="2026-11",
                          inspector="Test Electrician", test_no="0012")
        lifting = dict(label="Coates compliant", company="Coates", category="lifting", month="2026-11", inspector="Test Rigger")
        self.reg.update(coates_declarations={"electrical": electrical, "lifting": lifting})
        self.reg["assets"][0].update(registers=["electrical"], coates_declaration=electrical,
                                     workbook_evidence={"inspector": "Workbook tester", "electrical_test_no": "A024"})
        self.reg["assets"].append(dict(id="rental:05", category="radio_battery", registers=["radio_battery", "battery"],
                                       description="Radio battery", physical_ref="SD005", serial="OLD", serial_applicable=False))
        self.reg["stock_lines"][0].update(coates_declaration=lifting)
        book = self.load()
        def row(sheet, number=5):
            return dict(zip([cell.value for cell in sheet[4]], [cell.value for cell in sheet[number]]))
        r = row(book['Electrical'])
        self.assertEqual((r['Owner testing company'], r['Electrical tester'], r['Electrical test ID']),
                         ('Coates', 'Test Electrician', '0012'))
        self.assertEqual((r['Recorded inspector'], r['Recorded electrical test ID']), ('Workbook tester', 'A024'))
        self.assertIsNone(r['Inspector'])
        self.assertIsNone(r['Result'])
        pack = row(book['Radio batteries'])
        self.assertEqual(pack['Physical asset ID / engraving'], 'SD005')
        self.assertNotIn('Serial number', pack)
        self.assertNotIn('serial', book['Radio batteries']['A2'].value.lower())
        self.assertIsNone(row(book['Battery gear'])['Serial number'])
        self.assertEqual(book['Battery gear']['D5'].fill.fgColor.rgb, '00D9DEE3')
        self.assertTrue(any('D5' in str(d.sqref) and d.formula1 == 'FALSE' for d in book['Battery gear'].data_validations.dataValidation))
        self.assertEqual(r['Compliance declaration'], 'Coates compliant')
        self.assertIsNone(row(book['Radios'])['Equipment description'])
        self.assertEqual(row(book['Stock quantities'])['Declared inspector'], 'Test Rigger')
        self.assertEqual(row(book['Lifting'], 6)['Declared inspector'], 'Test Rigger')
        self.assertIn('Coates lifting inspector · Test Rigger', book['Lifting']['A3'].value)
        self.assertIn('Electrical test ID 0012', book['Electrical']['A3'].value)
        declarations = [row(book['Compliance'], n) for n in (5, 6)]
        self.assertEqual([(r['Equipment register'], r['Assets covered']) for r in declarations], [('Electrical', 1), ('Lifting', 0)])

    def test_annual_colour_guide_and_dated_declarations_keep_individual_findings_visible(self):
        november = dict(company='Coates', category='electrical', label='Coates compliant', month='2026-11')
        december = dict(november, category='lifting', month='2026-12')
        self.reg['coates_declarations'] = {'electrical': november, 'lifting': december}
        self.reg['assets'][0].update(coates_declaration=november, status='failed')
        self.reg['assets'][0]['latest'].update(result='fail')
        self.reg['assets'][1].update(coates_declaration=december)
        self.reg['assets'].append(dict(self.reg['assets'][1], id='site:124', coates_declaration=None,
                                       owner_testing={'company': 'MMG', 'month': '2026-12'}))
        self.reg['assets'].append(dict(self.reg['assets'][1], id='site:125',
                                       coates_declaration=dict(december, month='unknown')))
        book = self.load()
        for name in ('Electrical', 'Height safety', 'Lifting', 'Compliance'):
            sheet = book[name]
            self.assertEqual(sheet['C1'].value, 'Coates tag colours\nby month')
            self.assertEqual([(cell.value, cell.fill.fgColor.rgb[-6:]) for cell in sheet[1][3:7]], [
                ('Red\nDecember–February', 'E5322D'), ('Green\nMarch–May', '2FA84F'),
                ('Blue\nJune–August', '2F6FE0'), ('Yellow\nSeptember–November', 'F5C518')])
        self.assertIsNone(book['Battery gear']['C1'].value)
        def fields(name, row):
            return dict(zip([cell.value for cell in book[name][4]], book[name][row]))
        failed = fields('Electrical', 5)
        self.assertEqual(failed['Site tag colour'].value, 'Yellow')
        self.assertEqual(failed['Site tag colour'].fill.fgColor.rgb[-6:], 'F5C518')
        self.assertEqual(failed['Individual inspection status'].value, 'Failed')
        self.assertIsNone(failed['Compliance declaration'].fill.patternType)
        self.assertIsNone(failed['Result'].value)
        self.assertEqual(book['Latest inspections']['F5'].value, 'Fail')
        for cells in (fields('Lifting', 5), fields('Compliance', 6)):
            self.assertEqual(cells['Site tag colour'].value, 'Red')
            self.assertEqual(cells['Compliance declaration'].fill.fgColor.rgb[-6:], 'E5322D')
        self.assertIsNone(fields('Lifting', 6)['Site tag colour'].value)
        self.assertIsNone(fields('Lifting', 7)['Site tag colour'].value)
