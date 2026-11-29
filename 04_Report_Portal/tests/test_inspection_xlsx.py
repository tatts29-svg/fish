from datetime import datetime
from io import BytesIO
import unittest

from openpyxl import load_workbook
from inspection_xlsx import build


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
        self.addCleanup(book.close)
        return book

    def test_round_trip_does_not_duplicate_inspection_or_generate_stock_asset_ids(self):
        book = self.load()
        self.assertEqual(book.sheetnames[:4], ['Electrical', 'Height safety', 'Lifting', 'Other equipment'])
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
        for sheet in ('Electrical', 'Height safety', 'Lifting', 'Other equipment', 'Stock quantities'):
            self.assertEqual(book[sheet]['A3'].value, self.reg['catalogue_notice'])
