import datetime as dt
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from openpyxl import Workbook, load_workbook

from import_inspection_register import BASELINE, OPTIONAL_SHEETS, SHEETS, plan, read_rows


class InspectionImport(TestCase):
    headers = ("Equipment description", "Physical asset ID / engraving", "Serial number", "Inspection date",
               "Result", "Next due", "Inspector", "Test tag / certificate no.", "Action / notes", "Owner",
               "SiteIQ item number", "Product / stock code", "Location checked", "Test type / readings")
    baseline = {"Equipment description":"Corded drill", "Owner":"Coates", "Physical asset ID / engraving":"00003",
                "SiteIQ item number":"00003", "Product / stock code":"DRILL"}
    details = {"Inspection date":dt.date(2026, 1, 8), "Next due":"09/02/2026", "Inspector":"A Driver",
               "Result":"Pass", "Test type / readings":"Instrument A, reading 2"}
    catalogue = {"assets":[dict(id="rental:00003", category="electrical", source_ref="00003", physical_ref="00003")],
                 "stock_lines":[dict(source_ref="SLG-01", barcode="SLG-SKU")]}

    def rows(self, values, title="Electrical", headers=None, legacy_radios=False):
        with TemporaryDirectory() as folder:
            p = Path(folder) / "sheet.xlsx"
            b = Workbook(); b.remove(b.active)
            headers = headers or self.headers
            sheets = {**SHEETS, **OPTIONAL_SHEETS} if title in OPTIONAL_SHEETS else SHEETS
            for name in sheets:
                if legacy_radios and name == 'Radio batteries':
                    continue
                s = b.create_sheet(name)
                for i, h in enumerate(headers if name == title else self.headers, 1):
                    s.cell(4, i, h)
                if name == title:
                    for record in values:
                        s.append([record.get(h) for h in headers])
            b.save(p);b.close()
            return read_rows(p)

    def test_empty_and_incomplete_workbook(self):
        with patch("import_inspection_register.load_workbook", wraps=load_workbook) as opened:
            self.assertEqual(self.rows([self.baseline]), [])
            self.assertTrue(opened.call_args.args[0].closed)
            with self.assertRaisesRegex(ValueError, "Electrical row 5"):
                self.rows([dict(self.baseline, Result="Fail")])
            self.assertTrue(opened.call_args.args[0].closed)
        with self.assertRaisesRegex(ValueError, "duplicate inspection"):
            self.rows([{**self.baseline, **self.details}]*2)

    def test_match_record_keep_details_and_skip_previous(self):
        rows = self.rows([{**self.baseline, **self.details}])
        additions, events = plan(rows, self.catalogue, lambda _:[])
        self.assertEqual(additions, {})
        event = events[0][1]
        self.assertEqual((event["asset_id"],event["due_on"],event["result"]), ("rental:00003","2026-02-09","pass"))
        self.assertIn("Instrument A, reading 2",event["notes"])
        self.assertEqual(plan(rows,self.catalogue,lambda _:[event]), ({}, []))
        with self.assertRaisesRegex(ValueError, "different inspection already exists"):
            plan(rows,self.catalogue,lambda _:[dict(event,result="fail")])

    def test_coates_asset_number_from_both_workbook_editions(self):
        item, scan = "1225360", "COA~5428210"
        old = {**self.baseline, **self.details, "SiteIQ item number":item, "Physical asset ID / engraving":scan}
        updated = dict(old, **{"Physical asset ID / engraving":item, "Scan barcode":scan})
        headers = self.headers[:2] + ("Scan barcode",) + self.headers[2:]
        records = self.rows([old])
        self.assertEqual(records, self.rows([updated], headers=headers))
        self.assertEqual(records, self.rows([dict(old, **{"Physical asset ID / engraving":"COA-5428210"})]))
        catalog = {"assets":[dict(id="rental:"+item, category="electrical", owner="Coates",
                                  physical_ref=scan, source_ref=item)]}
        adds, events = plan(records, catalog, lambda _:[])
        self.assertFalse(adds)
        self.assertEqual(events[0][1]["physical_ref"], item)
        self.assertEqual(plan(records,catalog,lambda _:[dict(events[0][1],physical_ref=scan)]), ({}, []))

    def test_unique_sling_mark_matches_after_partial_apply(self):
        data = {**self.details, "Equipment description":"Sling", "Physical asset ID / engraving":"tag-0007",
                "Product / stock code":"SLG-01", "Owner":"MMG"}
        rows = self.rows([data],"Lifting")
        adds,events = plan(rows,self.catalogue,lambda _:[])
        asset_id, upload = next(iter(adds.items()))
        register = {**self.catalogue, "assets":[dict(upload,id=asset_id)]}
        retry = plan(rows,register,lambda _:[])
        self.assertEqual(retry, ({},events))
        rows = self.rows([{**data,"Physical asset ID / engraving":"SLG-SKU"}],"Lifting")
        with self.assertRaisesRegex(ValueError,"stock product"):
            plan(rows,self.catalogue,lambda _:[])

    def test_uncertain_match_blocks_batch_before_writes(self):
        rows = self.rows([{**self.details,**self.baseline,"SiteIQ item number":"transposed"}])
        with self.assertRaisesRegex(ValueError,"could not uniquely match"):
            plan(rows,self.catalogue,lambda _:[])

    def test_older_other_equipment_sheet_requires_an_existing_scoped_asset(self):
        headers = (*self.headers, BASELINE)
        asset = dict(self.catalogue["assets"][0], description=self.baseline["Equipment description"])
        register = {"assets": [asset]}
        edited = {**self.baseline, "Serial number": "00-S", BASELINE: ""}
        for row in (edited, {**edited, **self.details}):
            rows = self.rows([row], "Other equipment", headers)
            adds, events = plan(rows, register, lambda _: [])
            self.assertFalse(adds)
            self.assertEqual(events[0][1]["asset_id"], asset["id"])
            with self.assertRaisesRegex(ValueError, "Other equipment row 5: this asset is outside"):
                plan(rows, {"assets": []}, lambda _: [])
            with self.assertRaisesRegex(ValueError, "does not match"):
                plan(rows, {"assets": [dict(asset, description="Different equipment")]}, lambda _: [])
        self.assertEqual(self.rows([self.baseline], "Other equipment", headers), [])

    def test_serial_only_from_related_register_preserves_inspections_and_checks_concurrent_edits(self):
        headers = (*self.headers, BASELINE)
        source = dict(self.baseline, **{'Serial number': '00123', BASELINE: ''})
        entries = self.rows([source], "Radios", headers)
        asset = dict(self.catalogue['assets'][0], registers=['electrical', 'radio', 'battery'], serial='')
        def no_inspection_history(asset_id):
            self.fail("Serial-only entry requested inspection history")
        register = {'assets': [asset]}
        adds, changes = plan(entries + entries, register, no_inspection_history)
        self.assertFalse(adds)
        self.assertEqual(len(changes), 1)
        update = changes[0][1]
        self.assertEqual((update['asset_id'], update['previous_serial'], update['serial']), ('rental:00003', '', '00123'))
        self.assertNotIn('result', update)
        self.assertNotIn('inspected_on', update)
        self.assertEqual(plan(entries, {'assets': [dict(asset, serial='00123')]}, no_inspection_history), ({}, []))
        with self.assertRaisesRegex(ValueError, "changed in the portal"):
            plan(entries, {'assets': [dict(asset, serial='other')]}, no_inspection_history)
        with self.assertRaisesRegex(ValueError, "different serial numbers"):
            plan(entries + self.rows([dict(source, **{'Serial number': 'different'})], 'Battery gear', headers),
                 register, no_inspection_history)
        self.assertEqual(self.rows([dict(source, **{BASELINE: '00123'})], 'Battery gear', headers), [])

    def test_full_inspection_from_battery_sheet_keeps_legacy_event_format(self):
        record = {**self.baseline, **self.details, BASELINE: '', 'Serial number': '006'}
        rows = self.rows([record], 'Battery gear', (*self.headers, BASELINE))
        asset = dict(self.catalogue['assets'][0], registers=['electrical', 'battery'])
        events = plan(rows, {'assets': [asset]}, lambda _: [])[1]
        self.assertEqual(events[0][1]['serial'], '006')
        self.assertNotIn('previous_serial', events[0][1])

    def test_radio_battery_serial_ignored_in_previous_combined_and_new_separate_sheet(self):
        headers = (*self.headers, BASELINE)
        source = dict(self.baseline, **{'Serial number': '0090', BASELINE: ''})
        current = dict(self.catalogue['assets'][0], category='radio_battery', registers=['radio_battery', 'battery'],
                       serial_applicable=False)
        register = {'assets': [current]}
        for sheet, old in [('Radio batteries', False), ('Radios', True)]:
            rows = self.rows([source], sheet, headers, legacy_radios=old)
            self.assertEqual(plan(rows, register, lambda _: []), ({}, []))
        with self.assertRaisesRegex(ValueError, 'category points to a different asset'):
            plan(self.rows([source], 'Radios', headers), register, lambda _: [])

    def test_new_pack_sheet_without_serial_accepts_real_inspection_and_keeps_legacy_record(self):
        headers = tuple(h for h in self.headers if h != 'Serial number')
        source = {**self.baseline, **self.details}
        rows = self.rows([source], 'Radio batteries', headers)
        asset = dict(self.catalogue['assets'][0], category='radio_battery', registers=['radio_battery', 'battery'],
                     serial_applicable=False)
        register = {'assets': [asset]}
        event = plan(rows, register, lambda _: [])[1][0][1]
        self.assertEqual(event['serial'], '')
        self.assertEqual(plan(rows, register, lambda _: [dict(event, serial='historic')]), ({}, []))

    def test_battery_pack_edits_on_older_electrical_sheet_omit_serial_and_preserve_real_inspection(self):
        headers = (*self.headers, BASELINE)
        source = {**self.baseline, 'Equipment description': 'Spare pack', 'Serial number': '0090', BASELINE: ''}
        asset = dict(self.catalogue['assets'][0], category='battery', registers=['battery'], description='Spare pack',
                     serial_applicable=False)
        register = {'assets': [asset]}
        self.assertEqual(plan(self.rows([source], 'Electrical', headers), register, lambda _: []), ({}, []))
        event = plan(self.rows([{**source, **self.details}], 'Electrical', headers), register, lambda _: [])[1][0][1]
        self.assertEqual(event['serial'], '')
