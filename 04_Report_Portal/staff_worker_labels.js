// Enhance the authenticated web copy, including reports generated before this feature.
(() => {
  const access = document.getElementById('staff-qr');
  const onHire = document.getElementById('v-onhire');
  const revision = document.querySelector('meta[name="mmg-report-version"]')?.content;
  if (!access || !onHire || !revision || document.documentElement.classList.contains('static')) return;

  const drawer = document.getElementById('dbody');
  const people = document.getElementById('v-people');
  const roots = [onHire, drawer, people].filter(Boolean);
  let numbers;
  let personNumbers;
  let loading = false;
  let sequence = 0;
  const key = (company, worker) => JSON.stringify([company, worker]);

  function label(anchor, workerKey, inside = false) {
    const number = (inside ? personNumbers : numbers).get(workerKey);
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
    if (root === onHire) {
      for (const holder of root.querySelectorAll('.oh-gear-holder')) {
        label(holder.querySelector('.oh-holder-identity > span'), key(holder.closest('[data-company]')?.dataset.company, holder.dataset.holder));
      }
      for (const link of root.querySelectorAll('.oh-holder-button, .oh-worker-link')) {
        label(link, link.dataset.hireHolder);
      }
    } else if (root === drawer) {
      const subject = root.querySelector('.oh-report-actions[data-report-worker]')?.dataset;
      const name = root.querySelector('.dh h3');
      if (subject) label(name, key(subject.reportCompany, subject.reportWorker), true);
      else if (document.getElementById('drawer-context')?.textContent === 'Worker record') {
        const company = root.querySelector('.dh .ssub [data-open^="co:"]')?.textContent;
        label(name, key(company, name?.firstChild?.textContent), true);
      }
    } else if (root === people) {
      for (const row of root.querySelectorAll('.pp-entry')) {
        const name = row.querySelector('.pn');
        label(name, key(row.querySelector('.pc')?.textContent, name?.firstChild?.textContent), true);
      }
    }
  }

  async function refresh() {
    if (access.hidden || loading || numbers) return;
    loading = true;
    const current = ++sequence;
    try {
      const response = await fetch('/staff/onhire/worker-numbers', {headers:{'X-Portal':'1'}, cache:'no-store'});
      if (!response.ok) return;
      const data = await response.json();
      if (current !== sequence || access.hidden || data.revision !== revision) return;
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
    for (const root of roots) root.querySelectorAll('.staff-badge-number').forEach(tag => tag.remove());
  }

  for (const root of roots) {
    new MutationObserver(changes => {
      if (numbers && changes.some(change => [...change.addedNodes].some(node =>
          node.nodeType === 1 && !node.classList.contains('staff-badge-number')))) paint(root);
    }).observe(root, {childList:true, subtree:true});
  }
  new MutationObserver(() => access.hidden ? clear() : refresh()).observe(access, {attributes:true, attributeFilter:['hidden']});
  window.addEventListener('pagehide', clear);
  window.addEventListener('pageshow', refresh);
  window.addEventListener('online', refresh);
  refresh();
})();
