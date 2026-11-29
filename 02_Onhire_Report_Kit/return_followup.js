// Staff handover uses current holdings to select crews and completed hires to explain timing.
window.MMGReturnFollowup = (() => {
  function mount(host, evidence, allRows, asAt) {
    // Compare site-local readings on a fixed clock, independent of the viewer's timezone.
    function clock(date, time) {
      const parts = /^(\d{1,2}) ([A-Za-z]{3}) (\d{4})$/.exec(date || '');
      const hour = /^(\d{2}):(\d{2})$/.exec(time || '');
      if (!parts || !hour || !MON.includes(parts[2]) || +hour[1] > 23 || +hour[2] > 59) return NaN;
      return Date.UTC(+parts[3], MON.indexOf(parts[2]), +parts[1], +hour[1], +hour[2]);
    }
    const split = String(asAt || '').trim().split(/\s+/);
    const stock = clock(split.slice(0,3).join(' '),split[3]);
    const shift = 12 * 60 * 60 * 1000, offset = shift / 2;
    const currentShiftStart = Math.floor((stock - offset) / shift) * shift + offset;
    function fromEarlierShift(row) {
      // A missing time still qualifies when the entire issue date precedes this shift.
      return clock(row.date,row.time || '23:59') < currentShiftStart;
    }
    const companyFacts = new Map(evidence.companies.map(company => [company.company, company]));
    const holderFacts = new Map();
    const minimum = evidence.minimum || 5;
    const measures = {shift:'Same-shift returns', by_due:'Returns by the recorded due date'};
    const hasDue = evidence.companies.some(company => {
      for (const entity of [company, ...(company.holders || [])]) {
        if ([entity.current, ...(entity.previous || [])].some(p => p?.by_due?.eligible > 0)) return true;
      }
      return false;
    });
    for (const company of evidence.companies) {
      for (const holder of company.holders || []) holderFacts.set(JSON.stringify([company.company, holder.holder]), holder);
    }
    host.innerHTML = `<div class="oh-plan-controls">
      <label>Order by<select id="oh-handover-order"><option value="handover">Check-ins first</option><option value="rate">Highest return rate</option><option value="count">Most gear out</option></select></label>
      <label>Return history<select id="oh-handover-period"><option value="all">All shutdowns</option><option value="current">This shutdown</option><option value="previous">Earlier shutdowns</option></select></label>
      ${hasDue ? '<label>Measure<select id="oh-handover-measure"><option value="shift">Same-shift returns</option><option value="by_due">Returns by the recorded due date</option></select></label>' : ''}
    </div><p class="oh-order-note" id="oh-order-note"></p><p class="oh-metric-caption"></p><div id="oh-companies"></div>
    <details class="oh-method"><summary>How return timing is measured</summary><p>Day shift runs from 06:00 to 18:00 AEST. Night shift runs from 18:00 to 06:00. A hire completed after midnight can still count as a same-shift return. Longer hires may be part of the work plan.</p>
    <p>A suggested check-in means gear carried over from a previous shift and more than half of at least ${minimum} comparable hires came back after the selected timing point. Remaining groups follow the oldest issue date.</p><p>Percentages use completed hires with the dates and times needed for the selected measure. Earlier worker figures require a verified identity link. A dash means there is no comparable record for that period.</p>
    <p>${hasDue ? 'Due-date comparisons use hires with a recorded due date and a recorded return.' : 'The available records do not establish an individual due date. Shift timing describes when gear came back.'}</p></details>`;
    const order = host.querySelector('#oh-handover-order'), period = host.querySelector('#oh-handover-period');
    const metric = host.querySelector('#oh-handover-measure'), container = host.querySelector('#oh-companies');
    let selection = [], selectedCompany = '';
    const measure = () => metric?.value || 'shift';
    function observations(fact, scope) {
      const periods = [];
      if (scope !== 'previous' && fact?.current) periods.push(fact.current);
      if (scope !== 'current') periods.push(...(fact?.previous || []));
      return periods;
    }
    function sample(fact, scope) {
      const result = {same:0, eligible:0};
      for (const p of observations(fact, scope)) {
        const metric = p[measure()];
        if (metric?.eligible > 0) {
          result.same += metric.same;
          result.eligible += metric.eligible;
        }
      }
      return result;
    }
    function fraction(pair) {
      return pair.eligible ? fmt(pair.same)+' of '+fmt(pair.eligible) : '—';
    }
    function compareRate(a, b) {
      return b.sample.same * a.sample.eligible - a.sample.same * b.sample.eligible;
    }
    function arrange(rows, mode) {
      const ranked = rows.filter(row => row.sample.eligible >= minimum).sort(compareRate);
      let rank = 0;
      ranked.forEach((row, i) => {
        if (!i || compareRate(ranked[i-1], row)) rank = i + 1;
        row.rank = rank;
      });
      const sizeOrder = (a,b) => b.count - a.count || compareHireNames(a.name,b.name);
      return rows.sort((a, b) => {
        if (mode === 'rate') return (a.rank ?? Infinity) - (b.rank ?? Infinity) || sizeOrder(a,b);
        if (mode === 'handover') return Number(b.check) - Number(a.check) || b.age - a.age || sizeOrder(a,b);
        return sizeOrder(a,b);
      });
    }
    function item(name, rows, fact) {
      const sampled = sample(fact, period.value);
      const age = rows.reduce((oldest,row) => {
        const elapsed = stock - clock(row.date,row.time);
        return Number.isFinite(elapsed) && elapsed >= 0 ? Math.max(oldest,elapsed) : oldest;
      },-1);
      const carried = rows.filter(fromEarlierShift).length;
      return {name, count:rows.length, age, carried, fact, sample:sampled,
        check:carried > 0 && sampled.eligible >= minimum && 2 * sampled.same < sampled.eligible};
    }
    function badge(row) {
      if (order.value === 'rate') {
        return row.rank ? `<span class="oh-tier ranked">Rank ${fmt(row.rank)}</span>` : '<span class="oh-tier">Building history</span>';
      }
      return order.value === 'handover' && row.check ? '<span class="oh-tier check">Confirm return plan</span>' : '';
    }
    function rate(row) {
      const pair = row.sample;
      const due = measure() === 'by_due';
      if (!pair.eligible) return `<span class="oh-rate missing"><small>${due ? 'No completed hires with a due date' : 'No completed hires with both times recorded'}</small></span>`;
      const unit = pair.eligible === 1 ? 'completed hire' : 'completed hires';
      const result = fraction(pair)+' '+unit+' returned '+(due ? 'by the due date' : 'in the issue shift');
      if (pair.eligible < minimum) return `<span class="oh-rate"><small>${result}</small></span>`;
      return `<span class="oh-rate"><b>${esc(formatMeasuredPercent(pair.same,pair.eligible))}</b><small>${result}</small><i aria-hidden="true" style="--fill:${Math.min(100,100*pair.same/pair.eligible)}%"></i></span>`;
    }
    function historyCompare(fact) {
      return `<span class="oh-period-compare"><span>This shutdown <b>${fraction(sample(fact,'current'))}</b></span><span>Earlier shutdowns <b>${fraction(sample(fact,'previous'))}</b></span></span>`;
    }
    function periodsText(fact) {
      return (fact?.previous || []).filter(p => p[measure()]?.eligible > 0).map(p => {
        const dates = [p.first_issue_date,p.last_issue_date].filter(Boolean);
        return esc(p.schedule || 'Earlier shutdown') + (dates.length ? ' ('+esc([...new Set(dates)].join(' to '))+')' : '');
      }).join(' · ');
    }
    function workerRow(row, company) {
      const key = JSON.stringify([company, row.name]);
      return `<div class="oh-worker-row"><div class="oh-party"><button type="button" class="oh-worker-link" data-hire-holder="${esc(key)}" aria-label="${esc('View assets held by '+row.name)}">${esc(row.name)}</button>${badge(row)}${historyCompare(row.fact)}${row.check?`<small>${plural(row.carried,'asset')} from a previous shift</small>`:''}</div><div class="oh-quantity"><b>${fmt(row.count)}</b><small>on hire now</small></div>${rate(row)}${window.MMGOnHireGear?.reportActions(company,row.name)||''}</div>`;
    }
    function render(rows, company) {
      selection = rows; selectedCompany = company;
      const groups = new Map();
      for (const r of allRows) {
        const key = r.co || '';
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(r);
      }
      const open = new Set([...container.querySelectorAll('details[open]')].map(el => el.dataset.company));
      const mode = order.value;
      const selected = new Set(rows.map(r => r.co || ''));
      const list = arrange([...groups.entries()].map(([co, members]) => item(co, members, companyFacts.get(co))),mode).filter(row => selected.has(row.name));
      const measureText = measure() === 'shift' ? 'in the issue shift' : 'by the recorded due date';
      const note = mode === 'rate' ? `Highest share returned ${measureText} first. Companies are compared across the current on-hire fleet and workers within their company. Ranking starts at ${minimum} comparable completed hires. Equal rates share a rank.`
        : mode === 'handover' ? `Check in first where gear spans shifts and most previous returns came back ${measure()==='shift'?'in a later shift':'after the recorded due date'} (${minimum}+ completed hires).`
        : 'Companies and their workers are ordered by how many assets they hold at the stock pull.';
      host.querySelector('#oh-order-note').textContent = note;
      host.querySelector('.oh-metric-caption').textContent = measure()==='shift' ? 'Same-shift returns · Day 6 am–6 pm the same day · Night 6 pm–6 am the next morning (AEST).' : 'Returns by the due date recorded against each completed hire.';
      container.innerHTML = list.map(group => {
        const co = group.name, holdings = groups.get(co), workers = new Map();
        let unknown = 0;
        for (const r of holdings) {
          if (!r.who?.trim() || r.who === '—') {unknown++; continue;}
          if (!workers.has(r.who)) workers.set(r.who, []);
          workers.get(r.who).push(r);
        }
        const people = arrange([...workers].map(([name, items]) => item(name,items,holderFacts.get(JSON.stringify([co,name])))),mode);
        const coverage = periodsText(group.fact);
        return `<details class="oh-co-group" data-company="${esc(co)}"${open.has(co)||(company && co === company)?' open':''}>
          <summary><span class="oh-disclose" aria-hidden="true"></span><span class="oh-party"><strong>${esc(co || 'Company unrecorded')}</strong>${badge(group)}<small>${plural(people.length,'recorded holder')}${group.age >= 0?' · Oldest issue '+(group.age?plural(group.age,'day')+' ago':'today'):''}${group.check?' · '+plural(group.carried,'asset')+' from a previous shift':''}</small></span><span class="oh-quantity"><b>${fmt(group.count)}</b><small>on hire now</small></span>${rate(group)}</summary>
          <div class="oh-company-body"><div class="oh-co-evidence"><div><b>${esc(measures[measure()])}</b>${historyCompare(group.fact)}</div>${co?`<button type="button" class="btn ghost" data-hire-company="${esc(co)}">View company assets</button>`:''}</div>
          ${window.MMGOnHireGear?.reportActions(co)||''}
          ${coverage ? `<small class="oh-coverage">Earlier records · ${coverage}</small>` : ''}
          <div class="oh-crew-head"><h5>Workers with gear</h5><span>${esc(measures[measure()])}</span></div>
          ${people.map(person => workerRow(person,co)).join('')}${unknown?`<p>${plural(unknown,'asset')} with no holder recorded.</p>`:''}</div>
        </details>`;
      }).join('');
      if (!rows.length) container.innerHTML = '<p class="empty">No assets to collect in this selection.</p>';
    }
    host.querySelector('.oh-plan-controls').addEventListener('change', () => render(selection,selectedCompany));
    function earlierShift(fact) {
      const amounts = {same:0,eligible:0};
      for (const p of fact.previous || []) {
        amounts.same += p.shift?.same || 0;
        amounts.eligible += p.shift?.eligible || 0;
      }
      return amounts.eligible ? fraction(amounts)+' back in the issue shift' : 'Same-shift timing unavailable.';
    }
    return {render, holderFact:key => holderFacts.get(key), earlierShift};
  }
  return {mount};
})();
