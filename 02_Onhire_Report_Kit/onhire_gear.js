// The visual register uses current stock only. Return analysis has its own disclosure.
window.MMGOnHireGear = (() => {
  function groupRows(rows, key) {
    const groups = new Map();
    for (const row of rows) {
      const value = key(row);
      if (!groups.has(value)) groups.set(value, []);
      groups.get(value).push(row);
    }
    return groups;
  }

  function compareGroupNames(a, b) {
    return compareHireNames(a[0], b[0]);
  }

  function assetPiece(row, review, heldOverDay) {
    const mmg = isMmgAsset(row.item,row.own);
    const id = mmg ? mmgAssetBarcodes.get(row.item) || 'Not recorded' : row.item || 'Unrecorded';
    const prefix = mmg ? 'MMG asset reference' : 'Asset';
    const identifier = mmg && mmgAssetBarcodes.has(row.item)
      ? '<strong class="oh-gear-id">'+esc(id)+'</strong>' : '<span class="oh-gear-id">'+esc(id)+'</span>';
    const known = Number.isInteger(row.on_hire_days) && row.on_hire_days >= 0 &&
      ['recent','extended','long'].includes(row.hire_age_band);
    const band = known ? row.hire_age_band : 'unknown';
    const label = heldOverDay && (!known || row.on_hire_days === 1) ? 'Held over 24 hours'
      : known ? row.hire_age_label + ' on hire' : 'Age unavailable';
    const issue = review?.issues.get(row);
    const flag = issue === 'earlier' ? `<span class="oh-final-flag">${review.state.stale ? 'Check still out' : 'Check return first'}</span>`
      : issue === 'unknown' ? '<span class="oh-final-unknown">Issue timing unconfirmed</span>' : '';
    return `<span class="oh-gear-piece"${heldOverDay ? ' data-held-over-day title="Held over 24 hours at the rental snapshot"' : ''}${issue ? ' data-final-issue="'+issue+'"' : ''}><span class="oh-asset-prefix">${prefix}</span> ${identifier}
      <span class="oh-hire-age" data-age-band="${band}">${esc(label)}</span>${flag}</span>`;
  }

  function product(group, review, older) {
    const row = group[0];
    const tool = row.dk && D.tools[row.dk];
    const name = row.desc || tool?.name || 'Unrecorded equipment';
    const source = tool?.pic != null && D.pics?.[tool.pic];
    const image = source
      ? `<img class="oh-product-photo" src="${esc(source)}" alt="" loading="lazy" decoding="async">`
      : '<span class="oh-product-photo oh-no-photo">Photo unavailable</span>';
    const contents = `<span class="oh-product-name">${esc(name)}</span>`;
    const title = tool ? `<button type="button" class="oh-product-title" data-open="t:${esc(row.dk)}">${contents}</button>`
      : `<div class="oh-product-title">${contents}</div>`;
    const items = [...group].sort((a, b) => compareHireNames(a.item, b.item));
    return `<li class="oh-product" data-variant="${esc(row.dk || name)}">${image}${title}
      <span class="oh-product-qty" aria-label="${plural(group.length,'asset')}">×${fmt(group.length)}</span>
      <div class="oh-product-ids">${items.map(item => assetPiece(item, review, older.has(item))).join('')}</div></li>`;
  }

  function hasObservations(pair) {
    return Number.isInteger(pair?.eligible) && pair.eligible > 0 && Number.isInteger(pair.same)
      && pair.same >= 0 && pair.same <= pair.eligible;
  }

  function sameShiftScore(period) {
    const pair = period?.shift;
    if (!hasObservations(pair) || pair.eligible < 5) return null;
    return 1 + Math.floor((16*pair.same+pair.eligible)/(2*pair.eligible))/2;
  }

  function startingStar(name) {
    if (missingHireName(name) || !/\p{L}/u.test(name) ||
        /(?:^store account$|free issue$|tool store consumables issue$)/i.test(name.trim())) return '';
    return '<span class="mmg-starting-star"><svg class="stars single-star" width="20" height="20" viewBox="0 0 20 20" aria-hidden="true"><g class="starter-face"><use class="star-earned" href="#rating-star"/></g></svg><span>Starting star</span></span>';
  }

  function companyRating(name) {
    const period = D.return_followup?.companies?.find(c => c.company === name)?.current;
    return nameRating(name,sameShiftScore(period));
  }

  function nameRating(name,score) {
    if (missingHireName(name)) return '';
    if (score === null) return startingStar(name);
    const label = 'Same-shift return rating this shutdown: ' + fmt(score) + ' out of 5';
    return `<span class="oh-name-rating" role="img" aria-label="${label}" title="${label}">
      <span aria-hidden="true">${stars(score)}</span><b aria-hidden="true">${fmt(score)} / 5</b></span>`;
  }

  function returnRecord(period, score) {
    if (!period) return '';
    const pair = period.shift;
    function outcome(pair, when) {
      if (pair.eligible === 2 && pair.same === 2) return 'Both completed hires came back '+when+'.';
      if (pair.eligible === 1 && pair.same === 1) return 'The one completed hire came back '+when+'.';
      return fmt(pair.same)+' of '+plural(pair.eligible,'completed hire')+' came back '+when+'.';
    }
    const sameShift = hasObservations(pair) ? outcome(pair,'during the shift they were issued') : 'Same-shift returns need issue and return times.';
    const sameDate = hasObservations(period.calendar_day) ? outcome(period.calendar_day,'on the same calendar day they were issued') : 'Daily returns need issue and return dates.';
    const byDue = hasObservations(period.by_due) ? outcome(period.by_due,'by the agreed due date')
      : 'On-time returns: no completed hire has a recorded due date in this period.';
    const label = score === null ? 'Return record' : 'Same-shift return rating details';
    return `<details class="oh-gear-record"><summary>${label}</summary><div><strong>Returns this shutdown</strong>
      <p>${sameShift}</p><p>${sameDate}</p><p>${byDue}</p>
      ${score === null ? '<p>The same-shift return rating starts after five completed hires with issue and return times.</p>' : ''}</div></details>`;
  }

  function shiftLabel(evidence) {
    const duty = {day:'Day shift', night:'Night shift'}[evidence?.shift];
    if (!duty) return 'Shift unconfirmed';
    if (evidence.source === 'pattern') return 'Usually ' + duty.toLowerCase();
    if (evidence.source === 'roster') return 'Rostered · ' + duty;
    if (evidence.source === 'last_issue') return 'Last issue · ' + duty;
    return 'Shift unconfirmed';
  }

  function shiftBadge(evidence, id) {
    const shift = evidence?.shift;
    const source = evidence?.source;
    if (!['day', 'night'].includes(shift) || !['pattern','last_issue','roster'].includes(source)) {
      return {badge:'<small class="oh-shift-unknown">Shift unconfirmed</small>', detail:''};
    }
    const label = shiftLabel(evidence);
    const stamp = String(evidence.issued_at || '').slice(0,16).split('T');
    const count = shift === 'day' ? evidence.day_shifts : evidence.night_shifts;
    const observations = evidence.sample > 0 ? (shift === 'day' ? 'Day' : 'Night') + '-shift pickups on '
      + fmt(count) + ' of ' + plural(evidence.sample,'recent shift') + ' with a recorded issue.' : '';
    const issued = stamp.length === 2 ? 'Latest pickup: ' + shiftDate(stamp[0]) + ' at ' + stamp[1] + ' AEST.' : '';
    const detail = source === 'roster' ? 'The worker roster confirms this assignment.'
      : [observations,issued,'Day pickups start at 5:30 am and night pickups at 5:30 pm AEST. Each shift counts once, however many tools were issued.'].filter(Boolean).join(' ');
    return {badge:'<button type="button" class="oh-shift-badge" data-shift="'+shift+'" aria-expanded="false" aria-controls="'+id+'"><i aria-hidden="true">'+(shift==='day'?'☀':'☾')+'</i>'+esc(label)+'</button>',
      detail:'<p class="oh-shift-detail" id="'+id+'" hidden>'+esc(detail)+'</p>'};
  }

  const reportIcons = {
    print:'M5 5V2h6v3M4 12H2V6h12v6h-2M4 9h8v5H4zM11.5 7h.01',
    save:'M8 1.5v9M4.5 7L8 10.5 11.5 7M2.5 12.5v2h11v-2',
    email:'M1.5 3.5h13v9h-13zM2 4l6 4.6L14 4'
  };
  function reportActions(company,worker) {
    if(!company || company==='—' || worker==='' || worker==='—' || STATIC || !mmgDugaldRiver || !/^https?:$/.test(location.protocol) || !window.MMGOnhireReportActions?.open)return '';
    const subject=worker?worker+' · '+company+' · worker report':company+' · company report';
    const buttons=Object.entries(reportIcons).map(([action,path])=>{
      const label=action[0].toUpperCase()+action.slice(1);
      return `<button type="button" data-report-action="${action}" aria-label="${esc(label+' '+subject)}"><svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path d="${path}"/></svg>${label}</button>`;
    }).join('');
    return `<div class="oh-report-actions noprint" role="group" data-report-company="${esc(company)}"${worker?' data-report-worker="'+esc(worker)+'"':''} aria-label="${esc(subject)}">${buttons}</div>`;
  }

  function earlierCount(rows, review) {
    return review ? rows.filter(row => review.issues.get(row) === 'earlier').length : 0;
  }

  function countLine(rows, count, review) {
    const priority = count ? `<span class="oh-earlier-count">${fmt(count)} to check</span>` : '';
    return `<small>${plural(rows.length,'asset')} ${review?.state.stale ? 'on snapshot' : 'still out'}${priority}</small>`;
  }

  function reviewSummary(rows, review) {
    if (!review) return '';
    const count = earlierCount(rows, review);
    const collection = review.state.phase === 'collection';
    const heading = collection ? 'Demobilisation returns' : 'Final shift returns';
    const total = count ? plural(count, 'earlier issue') + ' to check' : 'No confirmed earlier issues in this selection';
    const plan = D.return_instruction;
    const dayDate = shiftDate(plan.day_shift_date), finishDate = shiftDate(plan.night_finish_date);
    const deadlines = collection
      ? `The final night shift ended at ${plan.night_store_finish} ${finishDate} AEST. Check late returns with the demobilisation crew.`
      : `Day shift by ${plan.day_store_finish} ${dayDate} · Night shift by ${plan.night_store_finish} ${finishDate} AEST. Return gear before leaving site if finishing early.`;
    const action = review.state.stale
      ? 'Check the latest rental stock before contacting crews. ' + (review.state.snapshotLabel ? 'Last snapshot · '+review.state.snapshotLabel+'.' : 'Rental snapshot time unavailable.')
      : collection ? '' : 'Companies should check that all gear is back before workers leave site.';
    return `<section class="oh-final-review" aria-label="${heading}" data-phase="${review.state.phase}">
      <h3>${heading}</h3><p class="oh-review-count">${esc(total)}</p>
      <p class="oh-review-deadlines">${esc(deadlines)}</p>
      <p>Flags mark gear issued before 05:30 AEST on ${esc(dayDate)}. ${esc(action)}</p></section>`;
  }

  function holder([name, rows], record, evidence, id, review) {
    const variants = [...groupRows(rows, r => JSON.stringify([r.dk, r.desc, r.own])).values()];
    variants.sort((a, b) => String(a[0].desc || '').localeCompare(String(b[0].desc || '')));
    const shift = shiftBadge(evidence, id);
    const count = earlierCount(rows, review);
    const score = sameShiftScore(record);
    const older = new Set(rows.filter(row => window.MMGFinalHandback?.heldOver24Hours?.(D.asat,row.date,row.time,row.held_over_24h)));
    const ageNote = older.size ? `<p class="oh-held-note"><strong>Held over 24 hours</strong> · ${plural(older.size,'asset')} at the rental snapshot</p>` : '';
    return `<section class="oh-gear-holder" data-holder="${esc(name)}"${older.size ? ' data-aged-assets="'+older.size+'"' : ''}${count ? ' data-earlier-count="'+count+'"' : ''}>
      <h4><span class="oh-holder-identity"><span>${esc(name || 'Holder unrecorded')}</span>${nameRating(name,score)}${shift.badge}</span>${countLine(rows,count,review)}</h4>
      ${ageNote}${reportActions(rows[0].co,name)}${shift.detail}${returnRecord(record,score)}<ul class="oh-products">${variants.map(group => product(group,review,older)).join('')}</ul></section>`;
  }

  function render(container, rows, records, shiftRecords, state) {
    if (!rows.length) {
      container.innerHTML = '<p class="empty">No gear is on hire in this selection.</p>';
      return;
    }
    const review = state && {state, issues:new Map(rows.map(row =>
      [row, window.MMGFinalHandback.classify(state,row.date,row.time)]))};
    const companies = [...groupRows(rows, r => r.co || '').entries()].sort(compareGroupNames);
    let index = 0;
    container.innerHTML = reviewSummary(rows, review) + companies.map(([company, holdings]) => {
      const workers = groupRows(holdings, r => r.who && r.who !== '—' ? r.who : '');
      const count = earlierCount(holdings, review);
      return `<section class="oh-gear-company" data-company="${esc(company)}"${count ? ' data-earlier-count="'+count+'"' : ''}>
        <h3><span class="oh-company-identity"><span>${esc(company || 'Company unrecorded')}</span>${nameRating(company,sameShiftScore(records.get(JSON.stringify([company]))))}</span>${countLine(holdings,count,review)}</h3>
        ${reportActions(company)}<div class="oh-gear-crew">${[...workers.entries()].sort(compareGroupNames).map(entry => {
          const key = JSON.stringify([company,entry[0]]);
          return holder(entry, records.get(key), shiftRecords.get(key), 'oh-shift-' + (++index), review);
        }).join('')}</div></section>`;
    }).join('');
  }

  function mount() {
    const view = $('#v-onhire'), records = $('#hire-records'), filter = $('#oh-filter-block');
    const toolbar = document.createElement('div');
    toolbar.className = 'oh-gear-tools';
    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'btn ghost';
    toggle.textContent = 'Filters';
    toggle.setAttribute('aria-controls', filter.id);
    toggle.setAttribute('aria-expanded', 'false');
    toggle.onclick = () => {
      filter.hidden = !filter.hidden;
      toggle.setAttribute('aria-expanded', String(!filter.hidden));
    };
    filter.open = true;
    filter.hidden = true;
    const search = $('#oh-q');
    search.setAttribute('aria-label', 'Search gear, asset numbers, companies or workers');
    search.placeholder = 'Search gear or holder';
    const report = $('#oh-collection-report');
    report.textContent = 'Return list';
    toolbar.append(search, toggle, report);
    filter.before(toolbar);
    filter.querySelector('.oh-search-label').remove();

    const analysis = document.createElement('details');
    analysis.id = 'oh-analysis';
    const summary = document.createElement('summary');
    summary.textContent = 'Return history and details';
    analysis.append(summary);
    const body = document.createElement('div');
    body.className = 'oh-analysis-body';
    analysis.append(body);
    const sort = $('#oh-sort-label');
    for (const selector of ['#oh-stats', '#oh-final', '#oh-routine-tips', '#oh-views', '#oh-handover', '#oh-person-pattern', '#oh-list', '#oh-foot', '#oh-more', '#oh-pattern-directory', '.hire-breakdowns']) {
      body.append(view.querySelector(selector));
    }
    body.querySelector('#oh-list').before(sort);
    const gear = document.createElement('div');
    gear.id = 'oh-gear';
    gear.setAttribute('aria-label', 'Current gear by company and worker');
    records.append(analysis, gear);
    if(D.onhire.some(row=>isMmgAsset(row.item,row.own))){
      const hint=document.createElement('p');
      hint.className='sub';
      hint.textContent='Match the MMG asset reference to the barcode or engraving on the tool.';
      gear.before(hint);
    }
    view.classList.add('gear-first');
    const periods = new Map();
    for (const company of D.return_followup?.companies || []) {
      periods.set(JSON.stringify([company.company]), company.current);
      for (const worker of company.holders) {
        if (worker.current) periods.set(JSON.stringify([company.company,worker.holder]), worker.current);
      }
    }
    const shiftRecords = new Map((D.hirers || []).map(h => [JSON.stringify([h.co,h.name]), h.shift_evidence]));
    gear.addEventListener('click', event => {
      const badge = event.target.closest('.oh-shift-badge');
      if (!badge) return;
      const detail = document.getElementById(badge.getAttribute('aria-controls'));
      detail.hidden = !detail.hidden;
      badge.setAttribute('aria-expanded', String(!detail.hidden));
    });
    let currentRows;
    const policy = mmgDugaldRiver && D.return_instruction;
    const rules = window.MMGFinalHandback;
    let boundaryTimer, currentPhase;
    function paint(rows) {
      currentRows = rows;
      const state = policy && rules?.state(policy,D.asat);
      currentPhase = state?.phase;
      render(gear, rows, periods, shiftRecords, state);
    }
    function scheduleBoundary() {
      clearTimeout(boundaryTimer);
      if (document.hidden || !policy || !rules) return;
      const now = Date.now();
      const state = rules.state(policy,D.asat,now);
      if (currentRows && state?.phase !== currentPhase) paint(currentRows);
      const next = rules.nextChange(policy,now);
      if (next > now) boundaryTimer = setTimeout(scheduleBoundary, Math.min(next - now + 10, 2147483647));
    }
    if (policy && rules) {
      scheduleBoundary();
      document.addEventListener('visibilitychange', scheduleBoundary);
      window.addEventListener('pageshow', scheduleBoundary);
    }
    return {analysis, toggle, render:paint};
  }
  document.addEventListener('click', event => {
    const button=event.target.closest('button[data-report-action]');
    const group=button?.closest('.oh-report-actions[data-report-company]');
    if(!group || !document.documentElement.hasAttribute('data-onhire-exports'))return;
    const company=group.dataset.reportCompany, worker=group.dataset.reportWorker;
    const request={scope:worker?'worker':'company',company,action:button.dataset.reportAction,trigger:button};
    if(worker){
      request.worker=worker;
      // Display filters can hide other assets belonging to this same worker and company.
      request.items=[...new Set(D.onhire.filter(r=>r.co===company && r.who===worker).map(r=>r.item).filter(Boolean))];
    }
    window.MMGOnhireReportActions.open(request);
  });
  return {mount,shiftLabel,reportActions,startingStar,companyRating};
})();
