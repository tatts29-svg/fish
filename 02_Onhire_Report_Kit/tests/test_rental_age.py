import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from onhire_record import age_fields, display_name_order


class RentalAge(unittest.TestCase):
    def test_display_order_handles_accents_numeric_names_and_parenthesised_placeholders(self):
        names=['(Unassigned)','Zulu','Crew 10','Éloise','Crew 2']
        self.assertEqual(sorted(names,key=display_name_order), ['Crew 2','Crew 10','Éloise','Zulu','(Unassigned)'])

    def test_whole_days_across_midnight_and_boundaries(self):
        for start, expected in [
            ('2026-11-28T23:00', (0, 'Under 1 day', 'recent')),
            ('2026-11-28T00:48:01', (0, 'Under 1 day', 'recent')),
            ('2026-11-28T00:48:00', (1, '1 day', 'extended')),
            ('2026-11-27T00:48:00', (2, '2 days', 'extended')),
            ('2026-11-26T00:48:00', (3, '3 days', 'long')),
            ('2026-11-29T00:48:00', (0, 'Under 1 day', 'recent'))]:
            with self.subTest(start=start):
                self.assertEqual(tuple(age_fields(*start.split('T'), '2026-11-29T00:48:00').values()), expected)

    def test_site_local_and_offset_clocks_resolve_to_same_instant(self):
        native = age_fields(dt.date(2026,11,27), dt.time(6), dt.datetime(2026,11,28,6))
        utc = age_fields('2026-11-27','06:00','2026-11-27T20:00:00+00:00')
        self.assertEqual(native, utc)
        self.assertEqual(utc['on_hire_days'], 1)

    def test_unknown_ambiguous_or_future_input(self):
        expected = {'on_hire_days':None,'hire_age_label':'Age unavailable','hire_age_band':None}
        for day, clock, pull in [
                ('2026-11-28', None, '2026-11-29T00:48'), (None, '23:00', '2026-11-29T00:48'),
                ('2026-11-28', 'bad', '2026-11-29T00:48'), ('invalid', '23:00', '2026-11-29T00:48'),
                ('2026-11-28', '23:00', '2026-11-29'), ('2026-11-29', '00:48:01', '2026-11-29T00:48')]:
            with self.subTest(day=day, clock=clock, pull=pull):
                self.assertEqual(age_fields(day,clock,pull), expected)

    def test_downloads_compute_legacy_asset_age_from_its_date_and_time(self):
        from build_showcase import write_onhire
        old = dict(co='Example',who='Worker',desc='Drill',item='A',own='Coates',days=1,
                   date='28 Nov 2026',time='23:00',tag=None)
        shifts=dict(day_shift_date='2026-11-30',day_store_finish='18:00',night_finish_date='2026-12-01',
                    night_store_finish='06:00',timezone='AEST')
        data = dict(asat='29 Nov 2026 00:48',job={'title':'MMG'},return_instruction=shifts,
                    onhire=[dict(old,co='Zulu',who='Zed'),dict(old,co='Zulu',who='Y'),dict(old,co='Zulu',who='X'),
                            dict(old,item='B',time=''),dict(old,who='Amy')])
        with tempfile.TemporaryDirectory() as folder:
            write_onhire(data,folder)
            page = Path(folder,'onhire.html').read_text(encoding='utf8')
            self.assertIn('Under 1 day',page)
            self.assertIn('Age unavailable',page)
            self.assertIn('Night crew · Tue 01 Dec at 06:00 AEST',page)
            self.assertLess(page.index('<h2>Example'),page.index('<h2>Zulu'))
            wb=openpyxl.load_workbook(Path(folder,'onhire.xlsx'),read_only=True)
            try:
                self.assertEqual(wb.active['H6'].value,0)
                self.assertIn('Under 1 day', wb.active['H6'].number_format)
                self.assertEqual(wb.active['H7'].value,'Age unavailable')
                self.assertEqual([r[1] for r in list(wb.active.values)[5:]],['Amy','Worker','X','Y','Zed'])
                self.assertEqual([wb['By company']['A5'].value,wb['By company']['A6'].value],['Example','Zulu'])
                self.assertIn('Day crew · Mon 30 Nov at 18:00',wb.active['A4'].value)
            finally:
                wb.close()
