import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_showcase import write_onhire
from shut_costs import MMG_SCHEDULE


class OnHireDownload(unittest.TestCase):
    def test_physical_markings_and_coates_numbers_in_mixed_gear_exports(self):
        base = dict(co='Example', who='A worker', desc='Radio', own='MMG', date='', time='')
        data = dict(job={'title': 'MMG Dugald River', 'schedule': MMG_SCHEDULE}, asat='29 Nov 2026 07:40',
                    mmg_asset_barcodes={'ZINI-01': 'QA8801/092', 'ZINI-03': 'ZINI-03', 'X-01': 'QA999/1'},
                    onhire=[dict(base, item='ZINI-01', own='MMG Australia Limited'), dict(base, item='ZINI-02'),
                            dict(base, item='ZINI-03'), dict(base, own='Coates', item='X-01')])
        with tempfile.TemporaryDirectory() as directory:
            write_onhire(data, directory)
            page = Path(directory, 'onhire.html').read_text(encoding='utf-8')
            self.assertIn('QA8801/092', page)
            self.assertIn('Marking not recorded', page)
            self.assertIn('X-01', page)
            self.assertNotIn('ZINI-', page)
            self.assertNotIn('QA999/1', page)
            workbook = load_workbook(Path(directory, 'onhire.xlsx'), read_only=True)
            try:
                header, *records = list(workbook.active.values)[4:]
                self.assertEqual(header[2:4], ('Asset number', 'Description'))
                self.assertCountEqual([row[2] for row in records],
                                 ['QA8801/092', 'Marking not recorded', 'Marking not recorded', 'X-01'])
                self.assertNotIn('ZINI-', repr(records))
            finally:
                workbook.close()

    def test_legacy_mmg_and_other_job_exports(self):
        row = dict(co='Example', who='A worker', desc='Radio', own='MMG', item='ZINI-02', date='', time='')
        base = dict(asat='29 Nov 2026 07:40', onhire=[row])
        with tempfile.TemporaryDirectory() as directory:
            for scope, label, value in [
                    (dict(job={'title':'Example'}), 'Item number', 'ZINI-02'),
                    (dict(job={'title':'MMG Dugald River', 'schedule':MMG_SCHEDULE}), 'Asset number', 'Marking not recorded'),
                    (dict(job={'title':'Example'}, mmg_asset_barcodes={}), 'Asset number', 'Marking not recorded')]:
                with self.subTest(scope=scope):
                    write_onhire(dict(base, **scope), directory)
                    workbook = load_workbook(Path(directory, 'onhire.xlsx'), read_only=True)
                    try:
                        self.assertEqual((workbook.active['C5'].value, workbook.active['C6'].value), (label, value))
                    finally:
                        workbook.close()
