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

  function assetPiece(row, heldOverDay) {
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
    return `<span class="oh-gear-piece"${heldOverDay ? ' data-held-over-day title="Held over 24 hours at the rental snapshot"' : ''}><span class="oh-asset-prefix">${prefix}</span> ${identifier}
      <span class="oh-hire-age" data-age-band="${band}">${esc(label)}</span></span>`;
  }

  function product(group, older) {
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
      <div class="oh-product-ids">${items.map(item => assetPiece(item, older.has(item))).join('')}</div></li>`;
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

  const starPoints = [[10,1.8],[12.5,7],[18.2,7.8],[14.1,11.8],[15.1,17.5],
    [10,14.8],[4.9,17.5],[5.9,11.8],[1.8,7.8],[7.5,7]];
  const outline = 'M' + starPoints.join(' ') + 'Z';

  function partialStar(fraction) {
    // Cut the star polygon at the earned width before sending it to the browser.
    // Thus an unearned portion has no orange geometry, even when the halo is animated.
    const edge = 1.8 + 16.4 * fraction, kept = [];
    let [lastX,lastY] = starPoints[starPoints.length-1];
    for (const [x,y] of starPoints) {
      if ((lastX <= edge) !== (x <= edge)) {
        kept.push([edge,lastY + (y-lastY) * (edge-lastX) / (x-lastX)]);
      }
      if (x <= edge) kept.push([x,y]);
      lastX=x; lastY=y;
    }
    return 'M' + kept.join(' ') + 'Z';
  }

  function drawStars(score, size) {
    const building = score === null;
    const identity = building ? 'aria-hidden="true"' : `role="img" aria-label="${score} out of 5"`;
    let slots = '';
    for (let index=0; index<5; index++) {
      const fraction = building ? 0 : Math.min(1, Math.max(0, score-index));
      const shape = fraction === 1 ? outline : fraction > 0 ? partialStar(fraction) : '';
      const halo = shape || (building ? outline : '');
      slots += `<g transform="translate(${index*20} 0)">` +
        (halo ? `<path class="star-halo" d="${halo}" fill="none"/>` : '') +
        `<path class="star-shell" d="${outline}" fill="none"/>` +
        (shape ? `<path class="star-earned" d="${shape}" fill="currentColor"/>` : '') + '</g>';
    }
    return `<svg class="stars mmg-star-strip${size === 'lg' ? ' lg' : ''}" width="100" height="20" viewBox="0 0 100 20" ${identity} focusable="false">${slots}</svg>`;
  }

  function buildingRating(name) {
    if (missingHireName(name) || !/\p{L}/u.test(name) ||
        /(?:^store account$|free issue$|tool store consumables issue$)/i.test(name.trim())) return '';
    return '<span class="mmg-building-rating">' + drawStars(null) + '<span>Building return rating</span></span>';
  }

  function storeUseText(record) {
    const days = record?.active_days;
    if (!record) return '';
    if (!Number.isInteger(days) || days < 1) return 'Store use frequency unconfirmed';
    const count = 'Store use recorded on ' + days + ' operating ' + (days === 1 ? 'day' : 'days') + ' this shutdown';
    const gap = record.mean_gap_days;
    if (days < 2 || !Number.isFinite(gap) || gap < 1) return count;
    return count + ' · ' + gap + (gap === 1 ? ' day' : ' days') + ' apart on average';
  }

  function offlineStoreUse(record) {
    // The signed-in copy projects only the fields permitted for its role.
    if (!record || document.querySelector('meta[name="mmg-report-version"]')) return '';
    const text = storeUseText(record);
    return text ? '<small class="staff-store-use">' + text + '</small>' : '';
  }

  function companyRating(name) {
    const period = D.return_followup?.companies?.find(c => c.company === name)?.current;
    return nameRating(name,sameShiftScore(period));
  }

  function nameRating(name,score) {
    if (missingHireName(name)) return '';
    if (score === null) return buildingRating(name);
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
    return duty && ['pattern','roster','last_issue'].includes(evidence.source) ? duty : 'Shift unconfirmed';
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

  function countLine(rows, state) {
    return `<small>${plural(rows.length,'asset')} ${state?.stale ? 'on snapshot' : 'still out'}</small>`;
  }

  function reviewSummary(state) {
    if (!state) return '';
    const collection = state.phase === 'collection';
    const heading = collection ? 'Demobilisation returns' : 'Final shift returns';
    const plan = D.return_instruction;
    const dayDate = shiftDate(plan.day_shift_date), finishDate = shiftDate(plan.night_finish_date);
    const deadlines = collection
      ? `The final night shift ended at ${plan.night_store_finish} ${finishDate} AEST. Check late returns with the demobilisation crew.`
      : `Day shift by ${plan.day_store_finish} ${dayDate} · Night shift by ${plan.night_store_finish} ${finishDate} AEST. Return gear before leaving site if finishing early.`;
    const action = state.stale
      ? 'Check the latest rental stock before contacting crews. ' + (state.snapshotLabel ? 'Last snapshot · '+state.snapshotLabel+'.' : 'Rental snapshot time unavailable.')
      : collection ? '' : 'Companies should check that all gear is back before workers leave site.';
    return `<section class="oh-final-review" aria-label="${heading}" data-phase="${state.phase}">
      <h3>${heading}</h3>
      <p class="oh-review-deadlines">${esc(deadlines)}</p>
      ${action ? '<p class="oh-review-action">'+esc(action)+'</p>' : ''}</section>`;
  }

  function holder([name, rows], record, evidence, id, state) {
    const variants = [...groupRows(rows, r => JSON.stringify([r.dk, r.desc, r.own])).values()];
    variants.sort((a, b) => String(a[0].desc || '').localeCompare(String(b[0].desc || '')));
    const shift = shiftBadge(evidence, id);
    const score = sameShiftScore(record);
    const older = new Set(rows.filter(row => window.MMGFinalHandback?.heldOver24Hours?.(D.asat,row.date,row.time,row.held_over_24h)));
    const ageNote = older.size ? `<p class="oh-held-note"><strong>Held over 24 hours</strong> · ${plural(older.size,'asset')} at the rental snapshot</p>` : '';
    return `<section class="oh-gear-holder" data-holder="${esc(name)}"${older.size ? ' data-aged-assets="'+older.size+'"' : ''}>
      <h4><span class="oh-holder-identity"><span>${esc(name || 'Holder unrecorded')}</span>${nameRating(name,score)}${shift.badge}</span>${countLine(rows,state)}</h4>
      ${offlineStoreUse(rows[0].store_frequency)}
      ${ageNote}${reportActions(rows[0].co,name)}${shift.detail}${returnRecord(record,score)}<ul class="oh-products">${variants.map(group => product(group,older)).join('')}</ul></section>`;
  }

  function render(container, rows, records, shiftRecords, state) {
    if (!rows.length) {
      container.innerHTML = '<p class="empty">No gear is on hire in this selection.</p>';
      return;
    }
    const companies = [...groupRows(rows, r => r.co || '').entries()].sort(compareGroupNames);
    let index = 0;
    container.innerHTML = reviewSummary(state) + companies.map(([company, holdings]) => {
      const workers = groupRows(holdings, r => r.who && r.who !== '—' ? r.who : '');
      return `<section class="oh-gear-company" data-company="${esc(company)}">
        <h3><span class="oh-company-identity"><span>${esc(company || 'Company unrecorded')}</span>${nameRating(company,sameShiftScore(records.get(JSON.stringify([company]))))}</span>${countLine(holdings,state)}</h3>
        ${reportActions(company)}<div class="oh-gear-crew">${[...workers.entries()].sort(compareGroupNames).map(entry => {
          const key = JSON.stringify([company,entry[0]]);
          return holder(entry, records.get(key), shiftRecords.get(key), 'oh-shift-' + (++index), state);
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
  return {mount,shiftLabel,reportActions,buildingRating,companyRating,drawStars,storeUseText,offlineStoreUse};
})();
