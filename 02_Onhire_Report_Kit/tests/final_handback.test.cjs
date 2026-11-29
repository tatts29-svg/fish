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

const sandbox = {window:{}};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '..', 'final_handback.js'), 'utf8'), sandbox);
const handback = sandbox.window.MMGFinalHandback;
const aest = value => Date.parse(value + '+10:00');

test('held over 24 hours uses elapsed rental time, independently of the final shift plan', () => {
  const held = handback.heldOver24Hours;
  for (const pull of ['1 Dec 2026 05:39','2026-12-01T05:39:00','2026-11-30T19:39:00Z']) {
    assert.equal(held(pull, '30 Nov 2026', '05:39'), false);
    assert.equal(held(pull, '2026-11-30', '05:38:59'), true);
    assert.equal(held(pull, '2026-11-30', '23:30'), false);
    assert.equal(held(pull, '2026-12-01', '05:40'), false);
    assert.equal(held(pull, '2026-11-31', '05:39'), false);
    assert.equal(held(pull, '2026-11-28', ''), false);
  }
  assert.equal(held('2026-12-01', '2026-11-01', '04:00'), false);
  // A legacy minute-only issue could be 05:39:59. The exact flag wins
  // when the source records seconds that its presentation intentionally omits.
  assert.equal(held('2026-12-01T05:39:10', '2026-11-30', '05:39'), false);
  assert.equal(held('2026-12-01T05:39:10', '2026-11-30', '05:39', true), true);
  assert.equal(held('2026-12-01T05:39:10', '2026-11-30', '05:39', false), false);
});

test('final shift timing uses Queensland time, including after midnight', () => {
  const pull = '30 Nov 2026 05:39';
  const phase = when => handback.state(plan, pull, aest(when))?.phase;
  assert.equal(phase('2026-11-30T05:59'), undefined);
  assert.equal(handback.nextChange(plan, aest('2026-11-29T23:00')), aest('2026-11-30T06:00'));
  assert.equal(phase('2026-11-30T06:00'), 'day');
  assert.equal(phase('2026-11-30T17:59'), 'day');
  assert.equal(phase('2026-11-30T18:00'), 'night');
  assert.equal(phase('2026-12-01T00:00'), 'night');
  assert.equal(phase('2026-12-01T06:00'), 'collection');
  assert.equal(phase('2026-12-02T00:00'), undefined);
  assert.equal(handback.state({...plan, late_return_collection_date:null}, pull, aest('2026-12-01T06:00')), null);
  assert.equal(handback.state({...plan, timezone:'UTC'}, pull, aest('2026-11-30T06:00')), null);
});

test('only an earlier current issue proven by the rental snapshot is eligible', () => {
  const now = aest('2026-11-30T06:45');
  for (const pull of ['30 Nov 2026 05:39','2026-11-30T05:39:00','2026-11-29T19:39Z','2026-11-30T05:39+10:00']) {
    const state = handback.state(plan, pull, now);
    assert.equal(state.stale, true);
    assert.match(state.snapshotLabel, /05:39 AEST/);
    assert.equal(handback.classify(state,'29 Nov 2026',''), 'earlier');
    assert.equal(handback.classify(state,'2026-11-30','05:29:59'), 'earlier');
    assert.equal(handback.classify(state,'2026-11-30','05:30'), 'final');
    assert.equal(handback.classify(state,'2026-11-30','06:39'), 'unknown');
    assert.equal(handback.classify(state,'2026-11-30',''), 'unknown');
    assert.equal(handback.classify(state,'2026-11-31','05:15'), 'unknown');
    assert.equal(handback.classify(state,'2026-11-29','01:75'), 'unknown');
  }
  assert.equal(handback.state(plan,'30 Nov 2026 06:20',now).stale, false);
  for (const pull of ['','30 Nov 2026 07:00']) {
    assert.equal(handback.classify(handback.state(plan,pull,now),'2026-11-29','07:00'), 'unknown');
  }
  const overnight = handback.state(plan, '2026-12-01T02:15', aest('2026-12-01T03:00'));
  assert.equal(overnight.stale, false);
  assert.equal(handback.classify(overnight,'2026-12-01','02:00'), 'final');
});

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
