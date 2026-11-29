const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const template = fs.readFileSync(path.join(__dirname, '..', 'showcase_page.html'), 'utf8');
const rules = template.slice(template.indexOf('const returnPlan=D.return_instruction;'), template.indexOf('const snapshotPhase='));
const plan = {
  day_shift_date: '2026-11-30', night_shift_date: '2026-11-30', night_finish_date: '2026-12-01',
  day_store_finish: '18:00', night_store_finish: '06:00', timezone: 'AEST',
  late_return_collection_date: '2026-12-01'
};

function guidance(instruction, mmgDugaldRiver = true) {
  return vm.runInNewContext(rules + '\nfinalReturnNote', {D: {return_instruction: instruction}, mmgDugaldRiver});
}

test('staff handback identifies both Monday shifts and early departures before Tuesday collection', () => {
  const note = guidance(plan);
  assert.match(note, /before they leave site, even if they finish early/);
  assert.match(note, /Each company must check its crew’s gear is back/);
  assert.match(note, /Monday day shift by 18:00 Mon,? 30 Nov/);
  assert.match(note, /Monday night shift by 06:00 Tue,? 1 Dec AEST/);
  assert.match(note, /Tuesday day crew demobilises the store and collects late tools\. The shift deadlines still apply/);
});

test('a matching job instruction is required before announcing a late collection', () => {
  for (const note of [guidance(null), guidance(plan, false), guidance({...plan, late_return_collection_date: null}),
    guidance({...plan, late_return_collection_date: '2026-12-02'})]) {
    assert.doesNotMatch(note, /collects late tools|demobilises the store/);
  }
});
