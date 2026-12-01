/* Daily and shift totals on the signed-in Overview, drawn from the counter records. */
(() => {
  const series = [
    ['issued', 'Gear issued'], ['returned', 'Gear returned'], ['consumable_issues', 'Consumable issues']
  ];
  const ns = 'http://www.w3.org/2000/svg';
  const format = new Intl.NumberFormat('en-AU');
  const shortDate = new Intl.DateTimeFormat('en-AU', {day:'numeric', month:'short', timeZone:'UTC'});
  const longDate = new Intl.DateTimeFormat('en-AU', {weekday:'short', day:'numeric', month:'short', timeZone:'UTC'});
  const renders = new WeakMap();

  function svgNode(tag, attrs, parent, text) {
    const node = document.createElementNS(ns, tag);
    for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
    if (text !== undefined) node.textContent = text;
    parent.append(node);
    return node;
  }

  function dateLabel(point, short = false) {
    const day = new Date(point.day + 'T12:00:00Z');
    const date = (short ? shortDate : longDate).format(day);
    if (!point.shift) return date;
    const shift = String(point.shift).toLowerCase();
    return date + (short ? ' ' + shift[0].toUpperCase() : ' · ' + shift + ' shift');
  }

  // Some retained reports predate the curved path helper.
  function straightTrace(run) {
    function pathTo(edge) {
      if (edge < run[0].x) return '';
      let d = 'M ' + run[0].x + ' ' + run[0].y;
      for (let i = 1; i < run.length; i++) {
        const a = run[i - 1], b = run[i];
        if (edge < b.x) return d + ' L ' + edge + ' ' + (a.y + (b.y - a.y) * (edge - a.x) / (b.x - a.x));
        d += ' L ' + b.x + ' ' + b.y;
      }
      return d;
    }
    return {full:pathTo(Infinity), pathTo};
  }

  function renderMmgOverviewStoreTrend(mount, data) {
    const existing = renders.get(mount);
    if (existing?.data === data) return;
    existing?.dispose();
    const trend = window.MMGOverviewTrend;
    if (!trend) return;
    mount.innerHTML = '<div class="mgs-heading"><div><h3>Counter activity across the shutdown</h3><p>Gear issues, returns and consumable issue transactions. Operating days start at 06:00 AEST.</p></div><div class="mgo-switch" role="group" aria-label="Chart interval"><button type="button" value="day" aria-pressed="true">By day</button><button type="button" value="shift" aria-pressed="false">By shift</button></div></div><div class="mgs-plot"></div><div class="mgs-inspector"><div class="mgs-controls"><label>Explore activity <select id="mmg-activity-date"></select></label><button type="button" data-replay>Replay trace</button></div><dl class="mgs-readings"></dl></div><p class="mgs-key"></p>';
    const plot = mount.querySelector('.mgs-plot');
    const select = mount.querySelector('select');
    const replay = mount.querySelector('[data-replay]');
    const notes = mount.querySelector('.mgs-key');
    const readings = mount.querySelector('.mgs-readings');
    const motion = matchMedia('(prefers-reduced-motion: reduce)');
    const controller = new AbortController();
    const options = {signal: controller.signal};
    for (const [key, label] of series) {
      const group = document.createElement('div');
      group.dataset.series = key;
      const term = document.createElement('dt');
      term.textContent = label;
      const value = document.createElement('dd');
      value.dataset.reading = key;
      group.append(term, value);
      readings.append(group);
    }

    let mode = 'day', points = [], active = -1, frame = 0, elapsed = 0;
    let visible = false, width = 0, mark, curves = [], dots = [];
    const duration = 1800;
    const left = 39, right = 16, top = 20;
    const x = i => points.length > 1 ? left + (width - left - right) * i / (points.length - 1) : (width + left - right) / 2;
    const measured = p => series.some(([key]) => Number.isFinite(p[key]));

    function inspect(i) {
      if (!points[i]) return;
      active = i;
      select.selectedIndex = i;
      if (mark) {
        mark.setAttribute('x1', x(i));
        mark.setAttribute('x2', x(i));
      }
      for (const [key] of series) {
        const value = points[i][key];
        const partial = Number.isFinite(value) && points[i].coverage?.[key] === 'partial';
        readings.querySelector('[data-reading="' + key + '"]').textContent = Number.isFinite(value)
          ? format.format(value) + (partial ? ' · partial' : '') : '—';
      }
    }

    function paint() {
      const full = elapsed >= duration;
      const edge = left - 10 + (width - left - right + 20) * Math.min(1, elapsed / duration);
      for (const {node, curve} of curves) {
        node.setAttribute('d', full ? curve.full : curve.pathTo(edge));
      }
      for (const dot of dots) dot.node.style.visibility = full || dot.x <= edge ? 'visible' : 'hidden';
    }

    function stop() {
      if (frame) cancelAnimationFrame(frame);
      frame = 0;
    }

    function play() {
      stop();
      if (motion.matches) elapsed = duration;
      paint();
      replay.disabled = motion.matches || points.length < 2;
      if (!visible || document.hidden || elapsed >= duration || !points.length) return;
      let last;
      function tick(time) {
        if (last !== undefined) elapsed = Math.min(duration, elapsed + time - last);
        last = time;
        paint();
        frame = elapsed < duration ? requestAnimationFrame(tick) : 0;
      }
      frame = requestAnimationFrame(tick);
    }

    function draw() {
      const available = Math.round(plot.getBoundingClientRect().width);
      if (available < 100) return;
      width = available;
      stop();
      curves = [];
      dots = [];
      mark = null;
      plot.replaceChildren();
      if (!points.some(measured)) {
        const empty = document.createElement('p');
        empty.className = 'mgs-empty';
        empty.textContent = 'Counter activity is unavailable for this shutdown.';
        plot.append(empty);
        return;
      }
      const height = width < 500 ? 190 : 226;
      const base = height - 32;
      const peak = Math.max(1, ...points.flatMap(p => series.map(([k]) => p[k] || 0)));
      const rough = peak / 4;
      const unit = Math.pow(10, Math.floor(Math.log10(rough)));
      const step = Math.max(1, [1, 2, 2.5, 5, 10].map(n => n * unit).find(n => n >= rough));
      const ceiling = Math.ceil(peak / step) * step;
      const y = n => base - (base - top) * n / ceiling;
      const svg = svgNode('svg', {viewBox:'0 0 ' + width + ' ' + height, 'data-store-snake':'', role:'img', 'aria-label':'Recorded counter activity. Use Explore activity for exact counts.'}, plot);
      for (let n = 0; n <= ceiling; n += step) {
        svgNode('line', {x1:left, x2:width - right, y1:y(n), y2:y(n), class:'mgs-gridline'}, svg);
        svgNode('text', {x:left - 9, y:y(n) + 4, 'text-anchor':'end', class:'mgs-axis'}, svg, format.format(n));
      }
      const slots = Math.max(2, Math.floor((width - left - right) / (mode === 'shift' ? 95 : 76)));
      const tickIds = new Set();
      const ticks = Math.min(points.length, slots);
      for (let tick = 0; tick < ticks; tick++) tickIds.add(Math.round(tick * (points.length - 1) / Math.max(1, ticks - 1)));
      for (const i of tickIds) {
        svgNode('text', {x:x(i), y:height - 7, 'text-anchor':i === 0 ? 'start' : i === points.length - 1 ? 'end' : 'middle', class:'mgs-axis'}, svg, dateLabel(points[i], true));
      }
      mark = svgNode('line', {x1:0, x2:0, y1:top, y2:base, class:'mgs-cursor'}, svg);
      for (const [key] of series) {
        const layer = svgNode('g', {'data-series':key}, svg);
        const defs = svgNode('defs', {}, layer);
        let run = [];
        function flush() {
          if (run.length >= 2) {
            const id = 'mmg-snake-' + key + '-' + curves.length;
            const geometry = window.MMGShiftTrends?.movementCurve?.(run) || straightTrace(run);
            const path = svgNode('path', {id, 'data-run':'', fill:'none'}, defs);
            curves.push({node:path, curve:geometry});
            for (const finish of ['rim','body','core','light']) {
              svgNode('use', {href:'#' + id, class:'mgs-tube mgs-' + finish}, layer);
            }
          }
          run = [];
        }
        for (const [i, p] of points.entries()) {
          if (!Number.isFinite(p[key])) { flush(); continue; }
          const point = {x:x(i), y:y(p[key])};
          const part = p.coverage?.[key] === 'partial';
          if (i && points[i - 1].end !== p.start) flush();
          run.push(point);
          const marker = svgNode('circle', {cx:point.x, cy:point.y, r:part ? 4.4 : 2.7, class:part ? 'mgs-dot mgs-partial' : 'mgs-dot'}, layer);
          dots.push({node:marker, x:point.x});
        }
        flush();
        for (const dot of layer.querySelectorAll('.mgs-dot')) layer.append(dot);
      }
      function locate(event) {
        const rect = svg.getBoundingClientRect();
        const pos = (event.clientX - rect.left) * width / rect.width;
        const i = Math.round((pos - left) / (width - left - right) * (points.length - 1));
        inspect(Math.max(0, Math.min(points.length - 1, i)));
      }
      svg.onpointerdown = locate;
      svg.onpointermove = event => { if (event.pointerType === 'mouse') locate(event); };
      inspect(active);
      play();
    }

    function changeInterval(next) {
      const previousDay = points[active]?.day;
      mode = next;
      points = trend.build(data, mode).points;
      for (const button of mount.querySelectorAll('.mgo-switch button')) button.setAttribute('aria-pressed', String(button.value === mode));
      select.replaceChildren(...points.map((p, i) => new Option(dateLabel(p), String(i))));
      const available = points.some(measured);
      select.disabled = !available;
      mount.querySelector('.mgs-inspector').hidden = !available;
      notes.hidden = !available;
      const partial = points.some(p => series.some(([k]) => p.coverage?.[k] === 'partial' && Number.isFinite(p[k])));
      const gap = points.some(p => series.some(([k]) => !Number.isFinite(p[k])));
      notes.textContent = [partial ? 'Open markers show partial counts.' : '', gap ? 'Gaps indicate periods without a recorded count.' : ''].filter(Boolean).join(' ');
      let index = points.findIndex(p => p.day === previousDay && measured(p));
      if (index < 0) index = points.findLastIndex(measured);
      active = Math.max(0, index);
      elapsed = motion.matches ? duration : 0;
      draw();
    }

    const observer = new IntersectionObserver(entries => {
      visible = entries[0].isIntersecting;
      play();
    });
    observer.observe(mount);
    const resize = new ResizeObserver(() => {
      const newWidth = Math.round(plot.getBoundingClientRect().width);
      if (newWidth !== width) draw();
    });
    resize.observe(plot);
    select.addEventListener('change', () => inspect(select.selectedIndex), options);
    replay.addEventListener('click', () => { elapsed = 0; play(); }, options);
    for (const button of mount.querySelectorAll('.mgo-switch button')) button.onclick = () => changeInterval(button.value);
    motion.addEventListener('change', play, options);
    document.addEventListener('visibilitychange', play, options);
    renders.set(mount, {data, dispose() { stop(); observer.disconnect(); resize.disconnect(); controller.abort(); }});
    changeInterval('day');
  }

  window.renderMmgOverviewStoreTrend = renderMmgOverviewStoreTrend;
})();
