import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[2] / '02_Onhire_Report_Kit')]
from qr_staff_returns import dated_worker_shifts
from upload_policy import MMG_PROJECT, MMG_SCHEDULE
from worker_shifts import annotate


class WorkerShiftRoster(unittest.TestCase):
    def test_verified_dated_assignment_has_priority_and_conflicts_use_observations(self):
        a = dict(company='Acme', employer='ACME LTD', hirer='Alex Brown', date='2026-11-28', time='10:00')
        facts = dict(project=MMG_PROJECT,schedule=MMG_SCHEDULE,asat='2026-11-29T05:45',hires=[a],movements=[],draws=[])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            roster = dict(schedule=MMG_SCHEDULE,people=[dict(hirer='Alex Brown',company='ACME LTD',barcode='0012')])
            staff = root/'qr-identities.json'
            staff.write_text(json.dumps(roster))
            csv = root/'worker_shift_roster.csv'
            header = 'project,schedule,shift_date,employer,external_id,shift\n'
            match = f'{MMG_PROJECT},{MMG_SCHEDULE},2026-11-28,ACME LTD,0012,night\n'
            def check(source, shift):
                annotate(facts, str.title, lambda current, holders: dated_worker_shifts(root,root,current,holders))
                out = a['shift_evidence']
                self.assertEqual((out['source'],out['shift']),(source,shift))
                self.assertNotIn('0012',str(out))
            check('last_issue','day')
            csv.write_text(header+match)
            check('roster','night')
            self.assertEqual(a['shift_evidence']['shift_date'],'2026-11-28')
            csv.write_text(header+match+match.replace('night','day'))
            check('last_issue','day')
            for wrong in [match.replace('0012','12'), match.replace('ACME LTD','Other'),
                          match.replace('2026-11-28','2026-11-29'), match.replace(MMG_SCHEDULE,'Other shut')]:
                csv.write_text(header+wrong)
                check('last_issue','day')
            csv.write_text(header+match)
            roster['blocked_barcodes']=['0012']
            staff.write_text(json.dumps(roster))
            check('last_issue','day')
