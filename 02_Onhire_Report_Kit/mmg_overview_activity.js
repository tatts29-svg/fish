// Rank the recorded shutdown activity already authorised for this edition of the dashboard.
const MMGOverviewActivity = (() => {
  const list = value => Array.isArray(value) ? value : [];
  const clean = value => typeof value === 'string' ? value.trim().replace(/\s+/g, ' ') : '';
  const normal = value => clean(value).toLowerCase();
  const names = new Intl.Collator('en-AU', { sensitivity: 'base', numeric: true });
  const compareNames = (a, b) => names.compare(a.name, b.name) || names.compare(a.company || '', b.company || '');
  const byCount = (a, b) => b.count - a.count;
  const byRate = (a, b) => b.same * a.eligible - a.same * b.eligible;

  function ranked(rows, compare, tieOrder = compareNames) {
    const sorted = [...rows].sort((a, b) => compare(a, b) || tieOrder(a, b));
    let rank = 0;
    return sorted.map((row, i) => {
      if (!i || compare(sorted[i - 1], row)) rank = i + 1;
      return { ...row, rank };
    });
  }

  // Several rental variants may refer to the same tool description. Keep consumable units separate.
  function rankProducts(records, catalogue) {
    const grouped = new Map();
    for (const row of records) {
      const name = clean(row.name);
      if (!name || !Number.isFinite(row.count) || row.count <= 0) continue;
      const unit = normal(row.unit);
      const identity = JSON.stringify([normal(name), unit]);
      const group = grouped.get(identity);
      if (group) group.count += row.count;
      else grouped.set(identity, { name, unit, count: row.count, key: catalogue.get(normal(name)) || '' });
    }
    return ranked([...grouped.values()], byCount);
  }

  function rentalIssues(data, evidence) {
    let records = [];
    let start = '';
    let end = '';
    if (Array.isArray(evidence.tools)) {
      records = evidence.tools;
      start = evidence.tools_from;
      end = evidence.tools_through;
    } else {
      const usage = data.utilisation;
      const interval = usage?.insights?.interval;
      const variants = new Map(list(usage?.variants).map(v => [v.history_key, v.name]));
      for (const day of list(interval?.days)) {
        for (const [key, metrics] of Object.entries(day.variants || {})) {
          if (variants.has(key)) records.push({ name: variants.get(key), count: metrics.issues });
        }
      }
      start = interval?.start;
      end = interval?.end;
    }
    const catalogue = new Map();
    for (const [id, tool] of Object.entries(data.tools || {})) {
      for (const label of [id, tool.name]) {
        const key = normal(label);
        if (key) catalogue.set(key, catalogue.has(key) && catalogue.get(key) !== id ? '' : id);
      }
    }
    for (const variant of list(data.utilisation?.variants)) {
      const key = normal(variant.name);
      if (key && !catalogue.has(key)) {
        const targets = new Set(list(variant.aliases).map(alias => catalogue.get(normal(alias))).filter(Boolean));
        if (targets.size === 1) catalogue.set(key, [...targets][0]);
      }
    }
    return { tools: rankProducts(records, catalogue), toolStart: start || '', toolEnd: end || '' };
  }

  function consumableIssues(data) {
    const stock = data.stock_categories?.consumables;
    const usage = data.consumable_usage;
    const sales = stock?.products ?? usage?.rows;
    const closeout = data.closeout?.consumables;
    const catalogue = new Map(list(data.clines).map(c => [normal(c.name), c.name]));
    if (Array.isArray(sales)) {
      const rows = sales.map(r => ({ name: r.name, count: r.issued, unit: r.unit }));
      return { consumables: rankProducts(rows, catalogue), consumableMeasure: 'issued',
        salesAsAt: stock?.as_at || usage?.as_at || data.sales_asat || '' };
    }
    if (Array.isArray(closeout?.lines)) {
      const rows = closeout.lines.map(r => ({ name: r.name, count: r.this, unit: r.unit }));
      return { consumables: rankProducts(rows, catalogue), consumableMeasure: 'used',
        salesAsAt: data.closeout.asat || data.closeout.closed_label || '' };
    }
    const rows = list(data.draws?.lines).map(r => ({ name: r.name, count: r.n }));
    return { consumables: rankProducts(rows, catalogue), consumableMeasure: 'issued', salesAsAt: data.sales_asat || '' };
  }

  function storeUsers(data, evidence) {
    const verified = Array.isArray(evidence.workers);
    const workers = verified ? evidence.workers : list(data.onhire).map(r => ({
      name: r.who, company: r.co, active_days: r.store_frequency?.active_days
    }));
    const identity = (name, co) => JSON.stringify([normal(name), normal(co)]);
    const people = new Map();
    for (const p of list(data.people)) {
      const id = identity(p.name, p.co);
      people.set(id, people.has(id) ? '' : p.key);
    }
    // Fallback hire rows repeat once per asset. Each person's active days are already distinct.
    const observations = new Map();
    for (const r of workers) {
      if (!clean(r.name) || !clean(r.company) || !Number.isSafeInteger(r.active_days) || r.active_days <= 0) continue;
      const id = identity(r.name, r.company);
      if (!observations.has(id)) observations.set(id, { name: clean(r.name), company: clean(r.company),
        count: r.active_days, key: people.get(id) || '' });
    }
    return { workers: ranked([...observations.values()], byCount),
      workerScope: verified && evidence.worker_scope === 'all_workers' ? 'all' :
        verified || Array.isArray(data.onhire) ? 'current-holders' : 'unavailable' };
  }

  function returnRates(data, evidence) {
    const verified = Array.isArray(evidence.companies);
    const followup = data.return_followup;
    const records = verified ? evidence.companies :
      list(followup?.companies).map(r => ({ company: r.company, ...r.current?.calendar_day }));
    const threshold = evidence.minimum ?? followup?.minimum;
    const minimum = Number.isSafeInteger(threshold) && threshold > 0 ? threshold : 5;
    const measured = [];
    for (const r of records) {
      if (!identified(r.company) || !Number.isSafeInteger(r.eligible) || r.eligible <= 0 ||
          !Number.isSafeInteger(r.same) || r.same < 0 || r.same > r.eligible) continue;
      measured.push({ name: clean(r.company), same: r.same, eligible: r.eligible,
        percent: Math.round(1000 * r.same / r.eligible) / 10 });
    }
    const eligible = measured.filter(r => r.eligible >= minimum);
    const tieOrder = (a, b) => b.eligible - a.eligible || compareNames(a, b);
    const small = measured.filter(r => r.eligible < minimum).sort(tieOrder).map(r => ({ ...r, rank: null }));
    return { companies: { best: ranked(eligible, byRate, tieOrder),
      lowest: ranked(eligible, (a, b) => byRate(b, a), tieOrder), small, unrankedCount: small.length, minimum },
      companyScope: verified ? 'all' : Array.isArray(followup?.companies) ? 'current-holders' : 'unavailable',
      returnThrough: evidence.returns_through || '',
      returnAsAt: evidence.as_at || evidence.transactions_asat || followup?.as_at || '' };
  }

  function identified(name) {
    const label = normal(name).replace(/^\(|\)$/g, '');
    return /\p{L}/u.test(label) && !/^(?:n\/a|unknown|unassigned|unconfirmed|unrecorded|not (?:recorded|specified)|(?:holder|company) un(?:confirmed|recorded))$/.test(label);
  }

  function mostOutstanding(rows, byWorker) {
    const grouped = new Map();
    for (const row of rows) {
      const name = byWorker ? row.worker : row.company;
      if (!identified(name) || (byWorker && (!identified(row.company) ||
          /(?:^store account$|free issue$|tool store consumables issue$)/i.test(name)))) continue;
      const id = JSON.stringify([normal(name), byWorker ? normal(row.company) : '']);
      const prior = grouped.get(id);
      if (prior) prior.count++;
      else grouped.set(id, byWorker ? { name, company: row.company, count: 1 } : { name, count: 1 });
    }
    const sorted = [...grouped.values()].sort((a, b) => byCount(a, b) || compareNames(a, b));
    return sorted.filter(row => row.count === sorted[0].count);
  }

  function outstandingGear(data, assetReference) {
    const closed = Array.isArray(data.closeout?.not_returned);
    const source = closed ? data.closeout.not_returned : data.onhire;
    const mmgAssets = new Set(list(data.assets).filter(r => r.mmg_owned).map(r => r.i));
    for (const row of list(data.stocktake?.rows)) {
      if (row.kind === 'tool' && /^mmg\b/i.test(row.owner || '')) mmgAssets.add(row.key);
    }
    const reference = assetReference || ((item, owner) => {
      const tag = clean(data.mmg_asset_barcodes?.[item]);
      if (tag && !/^zini/i.test(tag) && normal(item) !== normal(tag)) return 'MMG asset reference ' + tag;
      return mmgAssets.has(item) || /^mmg\b/i.test(owner) ? 'MMG asset reference not recorded' : item;
    });
    const rows = list(source).map(r => ({
      name: clean(r.desc), worker: clean(r.who), company: clean(r.co), item: clean(r.item), owner: clean(r.own),
      key: clean(r.pk), days: Number.isSafeInteger(r.days) && r.days >= 0 ? r.days : null,
      reference: reference(clean(r.item), clean(r.own))
    }));
    rows.sort((a, b) => (b.days ?? -1) - (a.days ?? -1) || compareNames(a, b) ||
      names.compare(a.worker, b.worker) || names.compare(a.item, b.item));
    return { rows, closed, leaders: mostOutstanding(rows, false), holders: mostOutstanding(rows, true),
      total: Array.isArray(source) ? rows.length : null,
      asAt: closed ? data.closeout.asat || data.closeout.closed_label || '' : data.utilisation?.asat || data.asat || '' };
  }

  function summarize(data, evidence, assetReference) {
    const source = evidence || data.overview_activity || {};
    const count = source.distinct_store_users;
    const distinctStoreUsers = Number.isSafeInteger(count) && count >= 0 ? count : null;
    return { distinctStoreUsers, ...rentalIssues(data, source), ...consumableIssues(data), ...storeUsers(data, source),
      ...returnRates(data, source), outstanding: outstandingGear(data, assetReference) };
  }

  return { summarize };
})();
if (typeof window !== 'undefined') window.MMGOverviewActivity = MMGOverviewActivity;
if (typeof module !== 'undefined' && module.exports) module.exports = MMGOverviewActivity;
