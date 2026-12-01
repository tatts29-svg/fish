/* The MMG Overview uses the same published evidence as the rest of the signed-in report. */
(() => {
  const views = new WeakMap();
  const number = new Intl.NumberFormat('en-AU', {maximumFractionDigits: 1});
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const join = (...parts) => parts.filter(Boolean).join(' · ');
  const quantity = (value, noun, plural = noun + 's') => number.format(value) + ' ' + (value === 1 ? noun : plural);

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function stamp(value, time = true) {
    if (!value) return '';
    const iso = /^(\d{4})-(\d\d)-(\d\d)(?:[ T](\d\d:\d\d))?/.exec(String(value));
    if (!iso) return String(value);
    return [Number(iso[3]), months[Number(iso[2]) - 1], iso[1], time && iso[4] ? iso[4] : ''].filter(Boolean).join(' ');
  }

  function period(start, end) {
    const first = stamp(start, false), last = stamp(end, false);
    if (first && last && first !== last) return first + ' – ' + last;
    return last || first;
  }

  function card(id, title, tone) {
    const article = element('article', 'mgo-card');
    article.id = id;
    article.dataset.tone = tone;
    const heading = element('h3', 'mgo-title', title);
    article.append(heading);
    return article;
  }

  function selectors(parent, state, key, label, options, render) {
    const group = element('div', 'mgo-switch');
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', label);
    const body = element('div', 'mgo-body');
    body.id = parent.id + '-results';
    const buttons = options.map(([value, text]) => {
      const button = element('button', '', text);
      button.type = 'button';
      button.dataset.focusKey = key + '-' + value;
      button.setAttribute('aria-controls', body.id);
      button.onclick = () => {
        if (state[key] === value) return;
        state[key] = value;
        refresh();
      };
      group.append(button);
      return button;
    });
    function refresh() {
      buttons.forEach((button, i) => button.setAttribute('aria-pressed', String(options[i][0] === state[key])));
      body.replaceChildren();
      render(body, state[key]);
    }
    parent.append(group, body);
    refresh();
  }

  function note(text) {
    return element('p', 'mgo-note', text);
  }

  function rankedRow({name, rank, detail, value, share, image, recordKey}) {
    const row = element('li', 'mgo-row');
    if (rank != null) {
      const ordinal = element('span', 'mgo-rank', number.format(rank));
      ordinal.setAttribute('aria-label', 'Rank ' + rank);
      row.append(ordinal);
    }
    if (typeof image === 'string' && /^(data:image\/|\/(?!\/))/.test(image)) {
      const img = element('img', 'mgo-photo');
      img.alt = '';
      img.loading = 'lazy';
      img.decoding = 'async';
      img.src = image;
      row.append(img);
    }
    const label = element('div', 'mgo-label');
    const title = element(recordKey ? 'button' : 'strong', 'mgo-name', name);
    if (recordKey) {
      title.type = 'button';
      title.dataset.open = recordKey;
      title.dataset.focusKey = 'record-' + recordKey;
      title.setAttribute('aria-label', 'View record for ' + name);
    }
    label.append(title);
    if (detail) label.append(element('span', 'mgo-detail', detail));
    row.append(label);
    if (value) row.append(element('strong', 'mgo-value', value));
    if (Number.isFinite(share)) {
      const track = element('span', 'mgo-meter');
      track.setAttribute('aria-hidden', 'true');
      const fill = element('span', '');
      fill.style.width = Math.max(0, Math.min(100, share)) + '%';
      track.append(fill);
      label.append(track);
    }
    return row;
  }

  function list(parent, key, rows, state, noun, empty, rowFor) {
    if (!rows.length) {
      parent.append(element('p', 'mgo-empty', empty));
      return;
    }
    const items = element('ul', 'mgo-list');
    items.id = 'mgo-list-' + key;
    items.setAttribute('role', 'list');
    if (rows.length <= 10) {
      items.replaceChildren(...rows.map(rowFor));
      parent.append(items);
      return;
    }

    const group = element('div', 'mgo-switch');
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', 'Number of ' + noun + ' shown');
    const prefix = rows[0].rank == null ? 'First ' : 'Top ';
    const choices = [10];
    if (rows.length >= 20) choices.push(20);
    if (rows.length !== 20) choices.push(Infinity);

    function paint() {
      const count = Math.min(state.limits[key] ?? 10, rows.length);
      const scrollable = count > 20;
      items.classList.toggle('mgo-expanded', scrollable);
      if (scrollable) items.tabIndex = 0;
      else items.removeAttribute('tabindex');
      items.replaceChildren(...rows.slice(0, count).map(rowFor));
      items.scrollTop = 0;
      choices.forEach((limit, i) => {
        group.children[i].setAttribute('aria-pressed', String(count === Math.min(limit, rows.length)));
      });
    }
    for (const limit of choices) {
      const all = limit === Infinity;
      const label = all ? 'All ' + number.format(rows.length) : prefix + limit;
      const button = element('button', '', label);
      button.type = 'button';
      button.setAttribute('aria-label', 'Show ' + label.toLowerCase() + (all ? ' ' + noun : ''));
      button.setAttribute('aria-controls', items.id);
      button.dataset.focusKey = 'size-' + key + '-' + limit;
      button.onclick = () => {
        state.limits[key] = limit;
        paint();
      };
      group.append(button);
    }
    parent.append(group, items);
    paint();
  }

  function targetLink(article, target, text) {
    if (!document.getElementById('v-' + target)) return;
    const action = element('button', 'mgo-go', text);
    action.type = 'button';
    action.dataset.go = target;
    action.dataset.focusKey = 'go-' + article.id;
    const arrow = element('span', '', '→');
    arrow.setAttribute('aria-hidden', 'true');
    action.append(arrow);
    article.append(action);
  }

  function closeoutSummary(record) {
    if (!record) return null;
    const count = value => Number.isSafeInteger(value) && value >= 0;
    const returned = record.returned || {};
    const stock = record.stocktake || {};
    const items = record.not_returned;
    const hasReturns = count(returned.back) && count(returned.total) && returned.back <= returned.total;
    if (!hasReturns && !Array.isArray(items) && typeof stock.complete !== 'boolean' && !count(stock.sighted)) return null;

    const section = element('section', 'mgo-closeout');
    section.id = 'mmg-shutdown-closeout-summary';
    const heading = element('div', 'mgo-closehead');
    const title = element('h3', '', 'Shutdown close-out');
    title.id = 'mgo-closeout-heading';
    section.setAttribute('aria-labelledby', title.id);
    heading.append(title);
    const when = record.closed_label || stamp(record.asat);
    if (when) heading.append(element('span', '', when));
    section.append(heading);
    const metrics = element('dl', 'mgo-closemetrics');
    const metric = (label, value, detail, tone) => {
      const cell = element('div', '');
      cell.dataset.tone = tone;
      const amount = element('dd', '', value);
      if (detail) amount.append(element('small', '', detail));
      cell.append(element('dt', '', label), amount);
      metrics.append(cell);
    };

    const returnCount = hasReturns ? number.format(returned.back) + ' of ' + quantity(returned.total, 'asset') : '';
    const returnRate = hasReturns && returned.total ? number.format(100 * returned.back / returned.total) + '%' : '';
    metric('Back on the shelf', returnRate || (hasReturns ? '0' : '—'), returnCount, 'returned');
    metric('Still to return', Array.isArray(items) ? number.format(items.length) : '—', 'Assets at close-out', 'out');
    const sighted = count(stock.sighted) && count(stock.lines) && stock.sighted <= stock.lines;
    const status = stock.complete === true ? 'Complete' : stock.complete === false ? 'Open' : '—';
    metric('Stocktake', status, sighted ? number.format(stock.sighted) + ' of ' + quantity(stock.lines, 'line') + ' sighted' : '', 'stock');
    section.append(metrics);
    return section;
  }

  function renderMmgOverviewActivity(data, evidence) {
    const overview = document.getElementById('v-overview');
    const model = window.MMGOverviewActivity;
    if (!overview || !model || !data) return;
    let root = overview.querySelector('#mmg-overview-activity');
    if (!root) {
      root = element('section', 'noprint');
      root.id = 'mmg-overview-activity';
      root.setAttribute('aria-labelledby', 'mgo-activity-heading');
      root.tabIndex = -1;
      const opening = overview.querySelector('.overview-opening');
      if (opening) opening.after(root);
      else overview.prepend(root);
    }
    let state = views.get(root);
    if (!state) {
      state = {usage:'tools', order:'lowest', open:{}, limits:{}};
      views.set(root, state);
    } else if (state.data === data && state.evidence === evidence) return;
    const activity = model.summarize(data, evidence, typeof assetReference === 'function' ? assetReference : undefined);
    const focusKey = root.contains(document.activeElement) && document.activeElement.dataset.focusKey;
    const reportChanged = state.data !== data;
    state.data = data;
    state.evidence = evidence;
    const header = element('header', 'mgo-header');
    const title = element('h2', '', 'How the store went');
    title.id = 'mgo-activity-heading';
    const participation = element('dl', 'mgo-participation');
    const hasCount = activity.distinctStoreUsers !== null;
    const count = element('dd', '', hasCount ? number.format(activity.distinctStoreUsers) : 'Unavailable');
    count.dataset.storeUserCount = '';
    if (!hasCount) count.className = 'mgo-unknown';
    participation.title = 'Each identifiable person with a recorded issue or return is counted once this shutdown.';
    const label = element('dt', '', 'People who used the store');
    label.append(element('small', '', 'Counted once this shutdown'));
    participation.append(label, count);
    header.append(title, participation);
    const grid = element('div', 'mgo-grid');
    const used = card('mmg-most-used', 'Most-used items', 'issued');
    const consumablePhotos = new Map((data.clines || []).map(line => [line.name, line.cp]));
    selectors(used, state, 'usage', 'Equipment or consumables', [['tools', 'Rental gear'], ['consumables', 'Consumables']], (body, key) => {
      const isTool = key === 'tools';
      const rows = activity[key];
      const date = isTool ? period(activity.toolStart, activity.toolEnd) : stamp(activity.salesAsAt);
      const caption = isTool ? 'Ranked by recorded hire issues' : 'Ranked by units ' + activity.consumableMeasure;
      body.append(note(join(caption, date)));
      const highest = rows[0]?.count;
      list(body, key, rows, state, 'items', isTool ? 'No hire issues recorded for this period.' : 'No consumable use recorded for this period.', r => {
        const source = isTool ? data.pics?.[data.tools?.[r.key]?.pic] : data.cpics?.[consumablePhotos.get(r.key)];
        return rankedRow({name:r.name, rank:r.rank, image:source, recordKey:r.key && (isTool ? 't:' : 'cl:') + r.key, share: highest > 0 ? r.count / highest * 100 : null,
          value:isTool ? quantity(r.count, 'issue') : (r.unit ? number.format(r.count) + ' ' + r.unit : quantity(r.count, 'unit'))});
      });
    });
    const open = activity.outstanding;
    const outstanding = card('mmg-outstanding-gear', open.closed ? 'Unreturned at close-out' : 'Gear still on hire', 'out');
    const headline = element('div', 'mgo-out-total');
    if (Number.isFinite(open.total)) {
      headline.append(element('strong', '', number.format(open.total)), element('span', '', open.total === 1 ? 'asset' : 'assets'));
    }
    outstanding.append(headline);
    if (open.asAt) outstanding.append(note((open.closed ? 'Close-out record' : 'Rental stock') + ' · ' + stamp(open.asAt)));
    if (open.leaders?.length) {
      const leaders = open.leaders;
      const summary = element('p', 'mgo-priority');
      const subject = leaders.length > 2 ? quantity(leaders.length, 'company', 'companies') : leaders.map(r => r.name).join(' and ');
      summary.append(element('strong', '', 'Most outstanding'), document.createTextNode(subject + ' · ' +
        quantity(leaders[0].count, 'asset') + (leaders.length > 1 ? ' each' : '')));
      outstanding.append(summary);
    }
    list(outstanding, 'outstanding', open.rows, state, 'assets', open.total === 0 ? 'All recorded gear has been returned.' : 'There are no item details in this snapshot.', r => {
      const holder = join(r.worker, r.company);
      const duration = !open.closed && Number.isFinite(r.days) ? quantity(r.days, 'day') + ' on hire' : '';
      return rankedRow({name:r.name || 'Equipment description unavailable', detail:[holder, join(r.reference, duration)].filter(Boolean).join('\n')});
    });
    if (!open.closed) targetLink(outstanding, 'onhire', 'View on-hire list');

    const workers = card('mmg-store-users', 'Most frequent store users', 'people');
    workers.append(note('Ranked by active store days. Each day runs from 06:00 to 06:00 AEST.'));
    if (activity.workerScope === 'current-holders') workers.append(note('Workers with gear on hire at the rental stock pull.'));
    const maxDays = activity.workers[0]?.count;
    list(workers, 'workers', activity.workers, state, 'workers', 'No worker activity with a recorded operating day.', r =>
      rankedRow({name:r.name, rank:r.rank, detail:r.company, value:quantity(r.count, 'day'), recordKey:r.key && 'p:' + r.key,
        share:maxDays > 0 ? r.count / maxDays * 100 : null}));

    const companies = card('mmg-company-returns', 'Same-day returns by company', 'returns');
    const ranks = activity.companies;
    selectors(companies, state, 'order', 'Company rankings', [['lowest','Lowest rate'], ['best','Highest rate']], (body, key) => {
      body.append(note('Share of completed hires returned on the issue date (AEST). Minimum ' + ranks.minimum + ' completed hires.'));
      if (activity.companyScope === 'current-holders') body.append(note('Includes companies with current holders only.'));
      const companyRow = r =>
        rankedRow({name:r.name, rank:r.rank, detail:number.format(r.same) + ' of ' + quantity(r.eligible, 'completed hire'),
          value:number.format(r.percent) + '%', share:r.percent});
      list(body, 'companies-' + key, ranks[key], state, 'companies', 'No companies have enough completed hires to rank.', companyRow);
      if (ranks.small.length) {
        const small = element('details', 'mgo-small');
        const summary = element('summary', '', quantity(ranks.small.length, 'company', 'companies') + ' with fewer than ' + ranks.minimum + ' completed hires');
        summary.dataset.focusKey = 'small-companies';
        small.append(summary);
        small.open = !!state.open.small;
        small.ontoggle = () => { if (small.isConnected) state.open.small = small.open; };
        list(small, 'small-companies', ranks.small, state, 'companies', '', companyRow);
        body.append(small);
      }
      if (activity.returnThrough) body.append(note('Transactions through ' + stamp(activity.returnThrough) + ' AEST'));
      else if (activity.returnAsAt) body.append(note('Transaction export · ' + stamp(activity.returnAsAt)));
    });
    grid.append(used, outstanding, workers, companies);
    let trend = root.querySelector('#mmg-overview-store-trend');
    if (!trend) {
      const close = closeoutSummary(data.closeout);
      trend = element('div', 'mgo-trend');
      trend.id = 'mmg-overview-store-trend';
      root.replaceChildren(header, ...(close ? [close] : []), trend, grid);
    } else {
      root.querySelector('.mgo-header').replaceWith(header);
      if (reportChanged) {
        root.querySelector('#mmg-shutdown-closeout-summary')?.remove();
        const close = closeoutSummary(data.closeout);
        if (close) trend.before(close);
      }
      root.querySelector('.mgo-grid').replaceWith(grid);
    }
    if (typeof window.renderMmgOverviewStoreTrend === 'function' && state.trendData !== data) {
      window.renderMmgOverviewStoreTrend(trend, data);
      state.trendData = data;
    }
    updateMmgOverviewOpening(data, activity);
    if (focusKey) [...root.querySelectorAll('[data-focus-key]')].find(node => node.dataset.focusKey === focusKey)?.focus({preventScroll:true});
    return root;
  }

  function updateMmgOverviewOpening(report, model) {
    const overview = document.getElementById('v-overview');
    const actions = overview?.querySelector('#overview-actions');
    if (!actions) return;

    function jumpTo(id) {
      const section = document.getElementById(id);
      if (!section) return;
      if (typeof focusReportSection === 'function') {
        focusReportSection(section);
      } else {
        section.tabIndex = -1;
        section.focus();
        section.scrollIntoView({block: 'start'});
      }
    }

    let explore = actions.querySelector('.mmg-explore-activity');
    if (!explore) {
      explore = document.createElement('button');
      explore.type = 'button';
      explore.className = 'btn ghost mmg-explore-activity';
      explore.textContent = 'Explore store activity';
      explore.onclick = () => jumpTo('mmg-overview-activity');
      actions.append(explore);
    }

    const feature = overview.querySelector('#overview-feature');
    const leader = model.tools[0];
    const sharedLead = Boolean(leader && model.tools[1]?.count === leader.count);
    const featureKey = leader && JSON.stringify([leader.key, leader.name, leader.count, sharedLead]);
    if (feature && leader?.count > 0 && feature.dataset.usageLeader !== featureKey) {
      feature.dataset.usageLeader = featureKey;
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'feat-stock';
      button.innerHTML = '<span class="feat-info"><span class="feat-caption"></span><strong class="feat-name"></strong><span class="feat-figures"><span class="feat-stat"><strong></strong><small>Recorded issues</small></span></span><span class="feat-link">See usage ranking ↗</span></span>';
      button.querySelector('.feat-caption').textContent = sharedLead ? 'Joint most-issued tool' : 'Most-issued tool';
      button.querySelector('.feat-name').textContent = leader.name;
      button.querySelector('.feat-stat strong').textContent = leader.count.toLocaleString('en-AU');
      button.onclick = () => jumpTo('mmg-most-used');
      const tool = report.tools?.[leader.key];
      const picture = tool?.pic != null ? report.pics?.[tool.pic] : null;
      if (typeof picture === 'string' && /^(data:image\/|\/(?!\/))/.test(picture)) {
        const image = document.createElement('img');
        image.className = 'feat-image';
        image.alt = '';
        image.src = picture;
        button.prepend(image);
      } else {
        button.classList.add('text-only');
      }
      feature.replaceChildren(button);
      feature.hidden = false;
      overview.classList.add('has-feature');
    }

    if (!model.outstanding.closed) return;
    const count = model.outstanding.total;
    if (!Number.isInteger(count)) return;
    const eyebrow = overview.querySelector('#eyebrow');
    if (eyebrow) eyebrow.textContent = 'Shutdown close-out';
    const lead = overview.querySelector('#lead');
    if (lead) {
      const title = document.createElement('b');
      title.textContent = count ? count.toLocaleString('en-AU') + (count === 1 ? ' item outstanding' : ' items outstanding') : 'No outstanding gear recorded';
      lead.replaceChildren(title, document.createTextNode(' at close-out.'));
    }
    const handback = actions.querySelector('[data-go="onhire"], .mmg-closeout-return');
    if (handback) {
      handback.removeAttribute('data-go');
      handback.classList.add('mmg-closeout-return');
      handback.textContent = count ? 'Review outstanding gear' : 'View return record';
      handback.onclick = () => jumpTo('mmg-outstanding-gear');
    }
    // The rental snapshot may predate the signed-off return record.
    const stockTile = overview.querySelector('#kpis [data-go="onhire"] .l');
    if (stockTile) stockTile.textContent = 'On hire at stock pull';
    const stockTitle = overview.querySelector('#cosub')?.parentElement?.querySelector('h3');
    if (stockTitle) stockTitle.textContent = 'Gear by company at stock pull';
    if (feature && !leader?.count) {
      const caption = feature.querySelector('.feat-caption');
      if (caption && !caption.textContent.includes('stock pull')) caption.textContent += ' at stock pull';
    }
  }


  window.renderMmgOverviewActivity = renderMmgOverviewActivity;
})();
