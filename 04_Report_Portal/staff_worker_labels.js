// Enhance the authenticated web copy, including reports generated before this feature.
(() => {
  const onHire = document.getElementById('v-onhire');
  const revision = document.querySelector('meta[name="mmg-report-version"]')?.content;
  if (!onHire || !revision || document.documentElement.classList.contains('static')) return;

  const drawer = document.getElementById('dbody');
  const people = document.getElementById('v-people');
  const roots = [onHire, drawer, people].filter(Boolean);
  let numbers;
  let personNumbers;
  let onHireOnly;
  const optionNames = new WeakMap();
  let loading = false;
  let sequence = 0;
  const key = (company, worker) => JSON.stringify([company, worker]);

  function label(anchor, number, inside = false) {
    if (!anchor || !number) return;
    const existing = inside ? anchor.lastElementChild : anchor.nextElementSibling;
    if (existing?.classList.contains('staff-badge-number')) return;
    const tag = document.createElement('span');
    tag.className = 'staff-badge-number';
    tag.textContent = 'Badge no. ' + number;
    if (inside) anchor.append(tag);
    else anchor.after(tag);
  }

  function paint(root) {
    if (onHireOnly && (root === people || (root === drawer && !onHire.classList.contains('on')))) return;
    if (root === onHire) {
      for (const holder of root.querySelectorAll('.oh-gear-holder')) {
        label(holder.querySelector('.oh-holder-identity > span'), numbers.get(key(holder.closest('[data-company]')?.dataset.company, holder.dataset.holder)));
      }
      for (const link of root.querySelectorAll('.oh-holder-button, .oh-worker-link')) {
        label(link, numbers.get(link.dataset.hireHolder));
      }
      const filter = root.querySelector('#oh-holder');
      for (const option of filter?.options || []) {
        const number = numbers.get(option.value);
        if (number && !optionNames.has(option)) {
          optionNames.set(option, option.text);
          option.text += ' · Badge no. ' + number;
        }
      }
      const context = root.querySelector('#oh-context-title');
      if (context && filter?.value) label(context, numbers.get(filter.value), true);
    } else if (root === drawer) {
      const subject = root.querySelector('.oh-report-actions[data-report-worker]')?.dataset;
      const name = root.querySelector('.dh h3');
      if (subject) label(name, personNumbers.get(key(subject.reportCompany, subject.reportWorker)), true);
      else if (document.getElementById('drawer-context')?.textContent === 'Worker record') {
        const company = root.querySelector('.dh .ssub [data-open^="co:"]')?.textContent;
        label(name, personNumbers.get(key(company, name?.firstChild?.textContent)), true);
      }
      if (document.getElementById('drawer-context')?.textContent === 'Company holdings') {
        const company = root.querySelector('.oh-report-actions[data-report-company]')?.dataset.reportCompany
          || name?.firstChild?.textContent.trim();
        for (const anchor of root.querySelectorAll('td[data-open^="p:"] > b')) {
          label(anchor, numbers.get(key(company, anchor.textContent)));
        }
        for (const chip of root.querySelectorAll('.chip[data-open^="p:"]')) {
          const worker = [...chip.childNodes].find(node => node.nodeType === Node.TEXT_NODE && node.textContent.trim());
          if (worker) label(worker, numbers.get(key(company, worker.textContent.trim())));
        }
      }
      for (const button of root.querySelectorAll('.stock-holders .holder-link')) {
        const company = button.closest('tr').querySelector('[data-label="Company"]')?.textContent;
        label(button, numbers.get(key(company, button.textContent)));
      }
    } else if (root === people) {
      for (const row of root.querySelectorAll('.pp-entry')) {
        const name = row.querySelector('.pn');
        label(name, personNumbers.get(key(row.querySelector('.pc')?.textContent, name?.firstChild?.textContent)), true);
      }
    }
  }

  async function refresh() {
    if (document.hidden || loading || numbers) return;
    loading = true;
    const current = ++sequence;
    try {
      const response = await fetch('/staff/onhire/worker-numbers', {headers:{'X-Portal':'1'}, cache:'no-store'});
      if (!response.ok) return;
      const data = await response.json();
      if (current !== sequence || data.revision !== revision) return;
      onHireOnly = data.onhire_only === true;
      personNumbers = new Map(data.workers.filter(row => row.person_record).map(row => [key(row.company, row.worker), row.number]));
      numbers = new Map(data.workers.map(row => [key(row.company, row.worker), row.number]));
      for (const root of roots) paint(root);
    } catch {
      // On-hire information remains usable during a roster or network interruption.
    } finally {
      if (current === sequence) loading = false;
    }
  }

  function clear() {
    sequence++;
    numbers = null;
    personNumbers = null;
    loading = false;
    for (const option of onHire.querySelectorAll('#oh-holder option')) {
      if (optionNames.has(option)) {
        option.text = optionNames.get(option);
        optionNames.delete(option);
      }
    }
    for (const root of roots) root.querySelectorAll('.staff-badge-number').forEach(tag => tag.remove());
  }

  for (const root of roots) {
    new MutationObserver(changes => {
      if (numbers && changes.some(change => [...change.addedNodes].some(node =>
          node.nodeType === 1 && !node.classList.contains('staff-badge-number')))) paint(root);
    }).observe(root, {childList:true, subtree:true});
  }
  document.addEventListener('visibilitychange', () => document.hidden ? clear() : refresh());
  new MutationObserver(() => { if (onHire.classList.contains('on')) refresh(); })
    .observe(onHire, {attributes:true, attributeFilter:['class']});
  window.addEventListener('pagehide', clear);
  window.addEventListener('pageshow', refresh);
  window.addEventListener('online', refresh);
  refresh();
})();
