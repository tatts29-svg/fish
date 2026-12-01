// The portal supplies the validated, job-matched invoice with its amounts already formatted.
function applyShutdownCharge() {
  const invoice = document.getElementById('shutdown-invoice');
  const costs = invoice?.closest('#v-costs');
  if (!costs) return;

  const subtotal = invoice.querySelector('[data-charge-subtotal]')?.textContent.trim();
  const number = invoice.dataset.invoiceNumber || invoice.querySelector('[data-invoice-number]')?.textContent.trim();
  if (!subtotal || !number) return;

  const label = 'Invoiced shutdown charge (ex GST)';
  const lead = `Tax invoice ${number} records a shutdown charge of ${subtotal} ex GST.`;
  const write = (node, value) => { if (node) node.textContent = value; };
  const textElement = (tag, text, className) => {
    const element = document.createElement(tag);
    if (className) element.className = className;
    element.textContent = text;
    return element;
  };

  const kpis = document.getElementById('kpis');
  let tile = kpis?.querySelector('[data-go="costs"]');
  if (kpis && !tile) {
    // The original runtime only creates a cost tile when it has a rostered plan.
    tile = document.createElement('button');
    tile.type = 'button';
    tile.className = 'kpi';
    tile.dataset.go = 'costs';
    tile.append(textElement('span', '→', 'go'), textElement('div', '', 'l'),
      textElement('div', '', 'n'), textElement('div', '', 's'));
    kpis.classList.replace('c4', 'c5');
    kpis.append(tile);
  }
  if (tile) {
    write(tile.querySelector('.l'), label);
    write(tile.querySelector('.n'), subtotal);
    write(tile.querySelector('.s'), `Tax invoice ${number}`);
  }
  const table = costs.querySelector('#cs-table');
  write(costs.querySelector('.vh h2'), table ? 'Shutdown charge and labour' : 'Invoiced shutdown charge');
  write(costs.querySelector('#cs-lead'), lead);

  const footer = document.getElementById('ftjob');
  write(footer, `Stock and transaction records come from SiteIQ exports. Tax invoice ${number} supplies the shutdown charge.`
    + (table ? ' The shutdown cost plan supplies the roster and scheduled costs.' : ''));
  const defs = document.getElementById('defs');
  if (defs) {
    let entry = defs.querySelector('[data-invoice-definition]');
    if (!entry) {
      entry = document.createElement('div');
      entry.className = 'def';
      entry.setAttribute('data-invoice-definition', '');
      entry.append(textElement('b', 'Invoiced shutdown charge'), textElement('span', lead));
      defs.append(entry);
    }
    const budgetDefinitions = {
      'Labour cost': ['Planned labour cost', 'The cost plan multiplies rostered hours by the day or night rate for each shift.'],
      'Scheduled shut cost': ['Planned cost through the pull date', 'The shutdown cost plan includes every shift and scheduled cost assigned to dates up to and including the SiteIQ pull date.'],
      'Still to come': ['Planned cost after the pull date', 'The portion of the whole-shutdown plan scheduled for later dates.']
    };
    budgetDefinitions['Shut cost to date'] = budgetDefinitions['Scheduled shut cost'];
    for (const term of defs.querySelectorAll('.def > b')) {
      const updated = budgetDefinitions[term.textContent];
      if (updated) {
        write(term, updated[0]);
        write(term.nextElementSibling, updated[1]);
      }
    }
  }

  function labelBudget() {
    // Current reports fill these on the first visit to Costs. PDF and earlier reports fill them at startup.
    write(costs.querySelector('#cs-lead'), lead);
    const cardFor = id => costs.querySelector(id)?.closest('.card');
    write(cardFor('#cs-starts')?.querySelector('h3'), 'Dates in the cost plan');
    write(costs.querySelector('#cs-ring .ringt .a'), 'Planned to pull date (ex GST)');
    const categories = cardFor('#cs-cyls');
    write(categories?.querySelector('h3'), 'Planned cost by category');
    write(categories?.querySelector('.sub'), 'Each gauge shows the planned cost through the SiteIQ pull date as a share of the full plan for that category. Amounts exclude GST.');

    const stats = costs.querySelector('#cs-stats');
    if (stats?.parentElement.matches('.vh')) stats.before(invoice);
    for (const caption of stats?.querySelectorAll('.l') || []) {
      const old = caption.textContent;
      if (old === 'Whole shut') write(caption, 'Whole-shutdown plan (ex GST)');
      if (old === 'Still to come' || old === 'Scheduled after pull date') write(caption, 'Planned after the pull date (ex GST)');
      if (old.startsWith('Days so far,')) write(caption, old.replace('Days so far,', 'Scheduled days through pull date,'));
      if (old.startsWith('Labour hours so far,')) write(caption, old.replace('Labour hours so far,', 'Rostered hours through pull date,'));
    }

    write(cardFor('#cs-chart')?.querySelector('h3'), 'Planned cost by day (ex GST)');
    const days = costs.querySelector('#cs-daysub');
    if (days?.textContent && !days.textContent.startsWith('No dated')) {
      write(days, 'Solid columns show planned costs through the SiteIQ pull date. Faded columns show the later days in the same cost plan.');
    }
    for (const legend of costs.querySelectorAll('#cs-leg span')) {
      if (legend.textContent === 'Faded = still to come') write(legend, 'Faded = planned after the pull date');
    }
    for (const person of costs.querySelectorAll('#cs-people .big small')) {
      if (!person.textContent.endsWith(' ex GST')) {
        write(person, person.textContent.replace(/^to date, of /, 'planned through the pull date, of ') + ' ex GST');
      }
    }
    write(cardFor('#cs-roster')?.querySelector('h3'), 'Roster and planned labour costs (ex GST)');
    for (const heading of costs.querySelectorAll('#cs-roster th')) {
      if (heading.textContent === 'Cost') write(heading, 'Planned cost');
    }
    write(costs.querySelector('#cs-roster .tot td'), 'Total planned labour cost');
    const daily = cardFor('#cs-table');
    write(daily?.querySelector('h3'), 'Daily cost plan');
    write(daily?.querySelector('.sub'), 'Scheduled costs by category, daily totals and running totals. All amounts exclude GST.');
    for (const heading of table.querySelectorAll('th')) {
      if (heading.textContent === 'Day total') write(heading, 'Planned day total');
      if (heading.textContent === 'Running total') write(heading, 'Planned running total');
    }
    for (const cell of table.querySelectorAll('.tot td:first-child')) {
      if (cell.textContent === 'Whole shut') write(cell, 'Whole-shutdown plan');
      else if (cell.textContent.startsWith('To the end of ')) write(cell, cell.textContent.replace('To the end of ', 'Planned through '));
    }
    const check = costs.querySelector('#cs-check');
    write(check?.querySelector('h3'), 'Compare a line with the cost plan');
    write(check?.querySelector('.sub'), 'Enter the invoice line amount ex GST to compare it with the planned cost for that date and category.');
    const amountLabel = check?.querySelector('#cs-check-amount')?.closest('label');
    if (amountLabel?.firstChild?.nodeType === Node.TEXT_NODE) amountLabel.firstChild.nodeValue = 'Invoice subtotal (AUD, ex GST)';
    write(costs.querySelector('[aria-controls="cs-check-date"]'), 'Compare a planned cost');
  }

  if (table?.firstElementChild) labelBudget();
  else if (table) {
    const observer = new MutationObserver(() => {
      if (table.firstElementChild) {
        observer.disconnect();
        labelBudget();
      }
    });
    observer.observe(table, {childList: true});
  }
}

applyShutdownCharge();
