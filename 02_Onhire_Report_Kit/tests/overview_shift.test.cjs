const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const window = {};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '..', 'shift_trends.js'), 'utf8'), {window});
const night = {day:'2026-11-28', shift:'Night', start:'2026-11-28T18:00:00', end:'2026-11-29T06:00:00'};
const day = {day:'2026-11-29', shift:'Day', start:night.end, end:'2026-11-29T18:00:00'};
const records = {as_at:'2026-11-29T00:40:00', shifts:[night, day]};

test('Overview keeps post-midnight activity on the night shift that started it', () => {
  const {shiftAtReport} = window.MMGShiftTrends;
  assert.equal(shiftAtReport(records), night);
  assert.equal(shiftAtReport({...records, report_at:night.start}), night);
  assert.equal(shiftAtReport({...records, report_at:'2026-11-29T05:59:59'}), night);
});

test('a later report pull selects the new shift even when its Transactions export is older', () => {
  const {shiftAtReport} = window.MMGShiftTrends;
  assert.equal(shiftAtReport({...records, report_at:day.start}), day);
  assert.equal(shiftAtReport({...records, report_at:day.end}), null);
  assert.equal(shiftAtReport({report_at:night.start, shifts:[]}), null);
});
