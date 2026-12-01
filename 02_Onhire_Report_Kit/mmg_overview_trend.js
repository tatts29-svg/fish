// Operating-day and shift totals from the same half-hour readings as the store counter chart.
const MMGOverviewTrend = (() => {
  const fields = ['issued', 'returned', 'consumable_issues'];
  const halfHour = 30 * 60 * 1000;
  const localTime = time => new Date(time).toISOString().slice(0, 19);
  const clock = value => Date.parse(value + 'Z');
  const validCount = value => Number.isFinite(value) && value >= 0;

  function fullyCovered(bin, field, start, end) {
    const ranges = field === 'consumable_issues' ? bin.consumable_covered_intervals : bin.covered_intervals;
    return Array.isArray(ranges) && ranges.some(r => clock(r.start) <= start && clock(r.end) >= end);
  }

  function build(data, granularity = 'day') {
    const movements = data?.shift_movements || {};
    const asAt = movements.report_at || movements.as_at || '';
    const empty = { points: [], asAt, firstDate: '', lastDate: '' };
    const slots = new Map();
    const profile = typeof window !== 'undefined' && window.MMGShiftTrends?.movementProfile;
    for (const shift of movements.shifts || []) {
      if (!Array.isArray(shift.bins)) continue;
      // This reconciles disjoint Rental Stock issues with Transactions. Sales Stock
      // units do not establish the number of separate consumable issue receipts.
      const bins = profile ? profile({ date: shift.day, shifts: [shift] }, shift.shift,
        movements.as_at, movements.consumable_as_at, movements.return_observation_window,
        movements.stock_evidence)?.bins : shift.bins;
      for (const bin of bins || []) {
        const start = clock(bin.start);
        if (Number.isFinite(start)) slots.set(start, bin);
      }
    }
    if (!slots.size) return empty;

    const ordered = [...slots.keys()].sort((a, b) => a - b);
    const perShift = granularity === 'shift';
    const steps = perShift ? 24 : 48;
    const length = steps * halfHour;
    // AEST timestamps are already site-local. Numeric UTC arithmetic keeps browser locale out of the buckets.
    const six = 6 * 3600000;
    const origin = Math.floor((ordered[0] - six) / length) * length + six;
    const points = [];
    for (let start = origin; start <= ordered.at(-1); start += length) {
      const day = localTime(start - six).slice(0, 10);
      const shift = perShift ? (new Date(start).getUTCHours() === 6 ? 'Day' : 'Night') : null;
      const point = { day, shift, start: localTime(start), end: localTime(start + length), coverage: {} };
      for (const field of fields) {
        let sum = 0, complete = true, observed = false;
        for (let at = start; at < start + length; at += halfHour) {
          const bin = slots.get(at);
          if (!validCount(bin?.[field])) {
            complete = false;
            continue;
          }
          const known = fullyCovered(bin, field, at, at + halfHour);
          const ranges = field === 'consumable_issues' ? bin.consumable_covered_intervals : bin.covered_intervals;
          observed ||= bin[field] > 0 || Boolean(ranges?.length);
          complete &&= known;
          sum += bin[field];
        }
        // The sales ledger already removes incomplete-source and unresolved receipt windows.
        // Excluded rental rows have no bin attribution, so only rental totals are lower bounds.
        if (field !== 'consumable_issues' && movements.excluded > 0) complete = false;
        point[field] = sum || (complete ? 0 : null);
        point.coverage[field] = complete ? 'full' : observed ? 'partial' : 'unknown';
      }
      points.push(point);
    }
    const measured = point => fields.some(field => point[field] !== null);
    const first = points.findIndex(measured);
    if (first < 0) return empty;
    let last = points.length - 1;
    while (last > first && !measured(points[last])) last--;
    return { points: points.slice(first, last + 1), asAt, firstDate: points[first].day, lastDate: points[last].day };
  }
  return { build };
})();
if (typeof window !== 'undefined') window.MMGOverviewTrend = MMGOverviewTrend;
if (typeof module !== 'undefined' && module.exports) module.exports = MMGOverviewTrend;
