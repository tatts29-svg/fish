// MMG records rental times in Queensland local time (UTC+10 all year).
window.MMGFinalHandback = (() => {
  const minute = 60_000;
  const hour = 60 * minute;
  const day = 24 * hour;
  const offset = 10 * hour;
  const months = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ');
  const stampFormat = new Intl.DateTimeFormat('en-AU', {
    timeZone:'Australia/Brisbane', weekday:'short', day:'numeric', month:'short', year:'numeric',
    hour:'2-digit', minute:'2-digit', hourCycle:'h23'
  });

  function siteMidnight(value) {
    if (typeof value !== 'string') return NaN;
    let year, month, date;
    const iso = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
    if (iso) {
      year = Number(iso[1]);
      month = Number(iso[2]);
      date = Number(iso[3]);
    } else {
      const display = /^(\d{1,2}) ([A-Z][a-z]{2}) (\d{4})$/.exec(value);
      if (!display) return NaN;
      year = Number(display[3]);
      month = months.indexOf(display[2]) + 1;
      date = Number(display[1]);
    }
    const utc = new Date(Date.UTC(year, month - 1, date));
    if (utc.getUTCFullYear() !== year || utc.getUTCMonth() + 1 !== month || utc.getUTCDate() !== date) return NaN;
    return utc.getTime() - offset;
  }

  function clockTime(value) {
    const clock = /^(\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,6}))?)?$/.exec(value);
    if (!clock || +clock[1] > 23 || +clock[2] > 59 || +clock[3] > 59) return NaN;
    return +clock[1] * hour + +clock[2] * minute + Number(clock[3] || 0) * 1000
      + Number((clock[4] || '').slice(0, 3).padEnd(3, '0'));
  }

  function snapshotTime(value) {
    // Reports on disk use "30 Nov 2026 05:39". QR projections use local ISO.
    if (typeof value !== 'string') return NaN;
    const stamp = /^(.+?)[T ](\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?)(Z|[+-]\d{2}:\d{2})?$/.exec(value);
    if (!stamp) return NaN;
    const local = siteMidnight(stamp[1]) + clockTime(stamp[2]);
    if (!stamp[3]) return local;
    if (stamp[3] === 'Z') return local + offset;
    const zone = clockTime(stamp[3].slice(1));
    return local + offset - (stamp[3][0] === '-' ? -zone : zone);
  }

  function heldOver24Hours(rentalAsAt, issuedDate, issuedTime, recorded) {
    // New reports calculate this before rounding clocks for display. Saved
    // reports only carry the displayed clocks, so compare at their precision.
    if (typeof recorded === 'boolean') return recorded;
    const asAt = snapshotTime(rentalAsAt);
    const issued = siteMidnight(issuedDate) + clockTime(issuedTime);
    const comparableAsAt = /^\d{2}:\d{2}$/.test(issuedTime) ? Math.floor(asAt / minute) * minute : asAt;
    return comparableAsAt - issued > day;
  }

  function boundaries(plan) {
    if (plan?.timezone !== 'AEST' || plan.night_shift_date !== plan.day_shift_date ||
        plan.day_store_finish !== '18:00' || plan.night_store_finish !== '06:00') return null;
    const shiftDay = siteMidnight(plan.day_shift_date);
    const followingDay = siteMidnight(plan.night_finish_date);
    if (!Number.isFinite(shiftDay) || followingDay !== shiftDay + day) return null;
    const start = shiftDay + 6 * hour;
    const handover = shiftDay + 18 * hour;
    const finish = followingDay + 6 * hour;
    const end = plan.late_return_collection_date === plan.night_finish_date ? followingDay + day : finish;
    return {start, handover, finish, end};
  }

  function nextChange(plan, now = Date.now()) {
    const times = boundaries(plan);
    return times ? [times.start, times.handover, times.finish, times.end].find(time => time > now) ?? null : null;
  }

  function label(time) {
    return stampFormat.format(time) + ' AEST';
  }

  function state(plan, rentalAsAt, now = Date.now()) {
    const times = boundaries(plan);
    if (!times || !Number.isFinite(now) || now < times.start || now >= times.end) return null;
    const phase = now < times.handover ? 'day' : now < times.finish ? 'night' : 'collection';
    const phaseStart = phase === 'day' ? times.start : phase === 'night' ? times.handover : times.finish;
    const asAt = snapshotTime(rentalAsAt);
    const snapshot = Number.isFinite(asAt) && asAt <= now ? asAt : null;
    return {phase, stale:snapshot === null || snapshot < phaseStart,
      snapshotLabel:snapshot === null ? '' : label(snapshot), nextChange:nextChange(plan, now),
      dayDeadlineLabel:label(times.handover), nightDeadlineLabel:label(times.finish),
      earlyPickup:times.start - 30 * minute, nightFinish:times.finish, snapshot};
  }

  function classify(current, issuedDate, issuedTime) {
    if (!current || current.snapshot === null) return 'unknown';
    const date = siteMidnight(issuedDate);
    if (!Number.isFinite(date)) return 'unknown';
    // A date-only issue could fall anywhere in that day. Flag only a proven earlier issue.
    if (issuedTime == null || issuedTime === '') {
      return date + day <= current.earlyPickup && date + day <= current.snapshot ? 'earlier' : 'unknown';
    }
    const issued = date + clockTime(issuedTime);
    if (!Number.isFinite(issued) || issued > current.snapshot || issued >= current.nightFinish) return 'unknown';
    return issued < current.earlyPickup ? 'earlier' : 'final';
  }

  return {state, classify, nextChange, heldOver24Hours};
})();
