import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_showcase import write_onhire


class OnHireDownload(unittest.TestCase):
    def test_print_and_excel_show_the_verified_mmg_barcode_and_preserve_the_item_number(self):
        base = dict(co='Example', who='A worker', desc='Radio', own='MMG', date='', time='')
        data = dict(job={'title': 'MMG Dugald River'}, asat='29 Nov 2026 07:40',
                    mmg_asset_barcodes={'ZINI-01': 'QA8801/092'},
                    onhire=[dict(base, item='ZINI-01'), dict(base, item='ZINI-02')])
        with tempfile.TemporaryDirectory() as directory:
            write_onhire(data, directory)
            page = Path(directory, 'onhire.html').read_text(encoding='utf-8')
            self.assertIn('MMG asset reference QA8801/092</strong><br><small>SiteIQ item ZINI-01', page)
            self.assertIn('MMG asset reference not recorded<br><small>SiteIQ item ZINI-02', page)
            workbook = load_workbook(Path(directory, 'onhire.xlsx'), read_only=True)
            try:
                header, first, second = list(workbook.active.values)[4:7]
                self.assertEqual(header[2:4], ('MMG asset reference', 'SiteIQ item number'))
                self.assertEqual(first[2:4], ('QA8801/092', 'ZINI-01'))
                self.assertEqual(second[2:4], (None, 'ZINI-02'))
            finally:
                workbook.close()

    def test_mmg_download_keeps_barcode_column_when_no_asset_has_a_matching_tag(self):
        row = dict(co='Example', who='A worker', desc='Radio', own='MMG', item='ZINI-02', date='', time='')
        data = dict(job={'title': 'Example'}, asat='29 Nov 2026 07:40', onhire=[row])
        with tempfile.TemporaryDirectory() as directory:
            for job_data, expected in [(data, 'Item number'), (dict(data, mmg_asset_barcodes={}), 'MMG asset reference')]:
                with self.subTest(expected=expected):
                    write_onhire(job_data, directory)
                    workbook = load_workbook(Path(directory, 'onhire.xlsx'), read_only=True)
                    try:
                        self.assertEqual(workbook.active['C5'].value, expected)
                    finally:
                        workbook.close()
