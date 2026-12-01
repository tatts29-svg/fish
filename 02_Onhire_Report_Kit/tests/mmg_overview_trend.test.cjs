const test = require('node:test');
const assert = require('node:assert/strict');
global.window = {};
require('../shift_trends.js');
const { build } = require('../mmg_overview_trend.js');

const iso = ms => new Date(ms).toISOString().slice(0, 19);
function shift(start, rental = true, sales = true) {
  const begin = Date.parse(start + 'Z');
  return { day: start.slice(0, 10), shift: start.includes('T06:') ? 'Day' : 'Night', start, events: [],
    bins: Array.from({ length: 24 }, (_, i) => {
      const start = iso(begin + i * 1800000), end = iso(begin + (i + 1) * 1800000);
      return { start, end, covered_intervals: rental ? [{ start, end }] : [],
        consumable_covered_intervals: sales ? [{ start, end }] : [], issued: rental ? 0 : null,
        returned: rental ? 0 : null, consumable_issues: sales ? 0 : null, consumable_units: sales ? 0 : null };
    }) };
}
function snapshot(shifts, extra = {}) {
  return { shift_movements: { shifts, as_at: '2026-07-05T05:59:59', consumable_as_at: '2026-07-05T05:59:59', ...extra } };
}

test('a 06:00 operating day includes its overnight shift with one receipt for multiple units', () => {
  const d = shift('2026-07-01T06:00:00'), n = shift('2026-07-01T18:00:00');
  d.bins[0].issued = 6;
  n.bins[22].returned = 3;
  n.bins[22].consumable_issues = 1;
  n.bins[22].consumable_units = 19;
  const records = snapshot([n, d, d]); // repeated shift reading must not double-count
  const daily = build(records).points;
  assert.equal(daily.length, 1);
  assert.deepEqual([daily[0].day, daily[0].issued, daily[0].returned, daily[0].consumable_issues],
    ['2026-07-01', 6, 3, 1]);
  assert.deepEqual(daily[0].coverage, { issued: 'full', returned: 'full', consumable_issues: 'full' });
  const shifts = build(records, 'shift').points;
  assert.deepEqual(shifts.map(r => [r.shift, r.issued, r.returned, r.consumable_issues]), [
    ['Day',6,0,0], ['Night',0,3,1],
  ]);
});

test('separate coverage for each series, preserves calendar gaps and omits unobserved future', () => {
  const d = shift('2026-07-01T06:00:00', true, false);
  const n = shift('2026-07-03T18:00:00', false, true);
  const future = shift('2026-07-04T06:00:00', false, false);
  d.bins[0].issued = 3;
  n.bins[22].consumable_issues = 1;
  const daily = build(snapshot([d, n, future])).points;
  assert.equal(daily.length, 3);
  assert.deepEqual(daily.map(r => [r.issued, r.returned, r.consumable_issues]), [
    [3, null, null], [null, null, null], [null, null, 1],
  ]);
  assert.deepEqual(daily[0].coverage, { issued: 'partial', returned: 'partial', consumable_issues: 'unknown' });
  assert.deepEqual(daily[1].coverage, { issued: 'unknown', returned: 'unknown', consumable_issues: 'unknown' });
  const rows = build(snapshot([d, n]), 'shift').points;
  assert.equal(rows[0].returned, 0);
  assert.equal(rows.at(-1).issued, null);
});

test('only real stock issues supplement the rental ledger; stock units never manufacture receipts', () => {
  const d = shift('2026-07-01T06:00:00', false, false);
  d.bins[0].issued = 1;
  d.bins[0].stock_evidence = { issued: 2, consumable_units: 18 };
  d.bins[1].stock_evidence = { issued: 0, consumable_units: 0 };
  const point = build(snapshot([d], { stock_evidence: {
    rental_as_at: '2026-07-01T08:00:00', sales_as_at: '2026-07-01T08:00:00' } }), 'shift').points[0];
  assert.deepEqual([point.issued, point.returned, point.consumable_issues], [2, null, null]);
  assert.equal(point.coverage.issued, 'partial');
  assert.deepEqual(build({}).points, []);
});

test('partial and excluded sales affect only the sales windows, and excluded gear affects only rentals', () => {
  const day = shift('2026-07-01T06:00:00', true, false);
  day.bins[5].consumable_issues = 2;
  const flags = { consumable_partial_source: true, consumable_excluded: 1 };
  const [partialSale] = build(snapshot([day], flags), 'shift').points;
  assert.deepEqual([partialSale.issued, partialSale.returned, partialSale.consumable_issues], [0,0,2]);
  assert.deepEqual(partialSale.coverage, { issued: 'full', returned: 'full', consumable_issues: 'partial' });

  const prev = shift('2026-07-01T18:00:00');
  const next = shift('2026-07-02T06:00:00');
  next.bins[3].consumable_covered_intervals = [];
  next.bins[3].consumable_issues = null;
  const [first, later] = build(snapshot([prev, next], { consumable_excluded: 1 }), 'shift').points;
  assert.equal(first.consumable_issues, 0);
  assert.equal(later.consumable_issues, null);
  assert.equal(later.returned, 0);
  assert.equal(later.coverage.consumable_issues, 'partial');

  const [excludedRentals] = build(snapshot([prev], { excluded: 1 }), 'shift').points;
  assert.deepEqual([excludedRentals.issued, excludedRentals.returned, excludedRentals.consumable_issues], [null,null,0]);
});
