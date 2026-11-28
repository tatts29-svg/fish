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

  function assetPiece(row) {
    const id = String(row.item || 'Unrecorded');
    const known = Number.isInteger(row.on_hire_days) && row.on_hire_days >= 0 &&
      ['recent','extended','long'].includes(row.hire_age_band);
    const band = known ? row.hire_age_band : 'unknown';
    const label = known ? row.hire_age_label + ' on hire' : 'Age unavailable';
    return `<span class="oh-gear-piece"><span class="oh-asset-prefix">Asset</span> <span class="oh-gear-id">${esc(id)}</span>
      <span class="oh-hire-age" data-age-band="${band}">${esc(label)}</span></span>`;
  }

  function product(group) {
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
      <div class="oh-product-ids">${items.map(assetPiece).join('')}</div></li>`;
  }

  function returnRecord(period) {
    if (!period) return '';
    const pair = period.shift;
    const score = pair.eligible >= 5 ? 1 + Math.floor((16*pair.same+pair.eligible)/(2*pair.eligible))/2 : null;
    function outcome(pair, when) {
      if (pair.eligible === 2 && pair.same === 2) return 'Both completed hires came back '+when+'.';
      if (pair.eligible === 1 && pair.same === 1) return 'The one completed hire came back '+when+'.';
      return fmt(pair.same)+' of '+plural(pair.eligible,'completed hire')+' came back '+when+'.';
    }
    const sameShift = pair.eligible ? outcome(pair,'during the shift they were issued') : 'Same-shift returns need issue and return times.';
    const sameDate = period.calendar_day?.eligible ? outcome(period.calendar_day,'on the same calendar day they were issued') : 'Daily returns need issue and return dates.';
    const byDue = period.by_due?.eligible ? outcome(period.by_due,'by the agreed due date')
      : 'On-time returns: no completed hire has a recorded due date in this period.';
    const label = score === null ? 'Return record' :
      `<span class="oh-earned-stars" aria-hidden="true">${stars(score)}</span><b>${fmt(score)} / 5</b><span>Same-shift return rating</span>`;
    return `<details class="oh-gear-record"><summary>${label}</summary><div><strong>Returns this shutdown</strong>
      <p>${sameShift}</p><p>${sameDate}</p><p>${byDue}</p>
      ${score === null ? '<p>Stars appear after five completed hires with issue and return times.</p>' : ''}</div></details>`;
  }

  function holder([name, rows], record) {
    const variants = [...groupRows(rows, r => JSON.stringify([r.dk, r.desc, r.own])).values()];
    variants.sort((a, b) => String(a[0].desc || '').localeCompare(String(b[0].desc || '')));
    return `<section class="oh-gear-holder" data-holder="${esc(name)}">
      <h4><span>${esc(name || 'Holder unrecorded')}</span><small>${plural(rows.length,'asset')} still out</small></h4>
      ${returnRecord(record)}<ul class="oh-products">${variants.map(product).join('')}</ul></section>`;
  }

  function render(container, rows, records) {
    if (!rows.length) {
      container.innerHTML = '<p class="empty">No gear is on hire in this selection.</p>';
      return;
    }
    const companies = [...groupRows(rows, r => r.co || '').entries()].sort(compareGroupNames);
    container.innerHTML = companies.map(([company, holdings]) => {
      const workers = groupRows(holdings, r => r.who && r.who !== '—' ? r.who : '');
      return `<section class="oh-gear-company" data-company="${esc(company)}">
        <h3><span>${esc(company || 'Company unrecorded')}</span><small>${plural(holdings.length,'asset')} still out</small></h3>
        <div class="oh-gear-crew">${[...workers.entries()].sort(compareGroupNames).map(entry => holder(entry, records.get(JSON.stringify([company,entry[0]])))).join('')}</div></section>`;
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
    view.classList.add('gear-first');
    const periods = new Map();
    for (const company of D.return_followup?.companies || []) {
      for (const worker of company.holders) {
        if (worker.current) periods.set(JSON.stringify([company.company,worker.holder]), worker.current);
      }
    }
    return {analysis, toggle, render:rows=>render(gear, rows, periods)};
  }
  return {mount};
})();
