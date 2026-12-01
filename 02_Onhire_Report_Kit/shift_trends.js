/* Manager shift charts. All source timestamps and labels use Queensland local time. */
(() => {
  'use strict';
  const mounts = new WeakMap();
  const dayFormat = new Intl.DateTimeFormat('en-AU', {weekday:'short', day:'numeric', month:'short', year:'numeric', timeZone:'UTC'});
  const number = new Intl.NumberFormat('en-AU');
  const time = value => value ? String(value).slice(11, 16) : '—';
  const date = value => dayFormat.format(new Date(value.slice(0, 10) + 'T12:00:00Z'));
  const stamp = value => value ? date(value) + ' · ' + time(value) : '—';
  const millis = value => value ? Date.parse(String(value).replace(/(?:Z|\+10:00)$/, '') + 'Z') : NaN;
  const local = value => new Date(value).toISOString().slice(0, 19);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[char]));
  const numeric = val => Number.isFinite(val);
  const fmt = val => numeric(val) ? number.format(val) : '—';
  const total = vals => vals.some(numeric) ? vals.reduce((sum, val) => sum + (numeric(val) ? val : 0), 0) : null;
  const interval = bin => time(bin.start) + '–' + time(bin.end);
  const svgLine = '<svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M2 14l4-5 4 2 6-8M13 3h3v3" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const controls = {stocktake:{title:'Stocktake activity', source:'Physical count records', series:[['count_events','Count entries','count']]},
    movement:{title:'Gear movements and consumable issues', source:'SiteIQ transactions', series:[['issued','Gear issued','issue'],['returned','Gear returned','return'],['consumable_issues','Consumable issues','sale']]}};
  let nextId = 0;

  function movementDays(data) {
    const days = new Map();
    for (const shift of data.shifts || []) {
      const key = shift.day;
      if (!days.has(key)) days.set(key, {date:key, shifts:[]});
      days.get(key).shifts.push(shift);
    }
    return [...days.values()];
  }

  const movementFields = controls.movement.series.map(([field])=>field);
  const movementObserved = b => movementFields.some(field=>numeric(b[field])) || b.consumable_units>0;
  const salesField = field => field === 'consumable_issues' || field === 'consumable_units';
  const seriesCoverage = (bin, field) => salesField(field) ? bin.consumableCoverage : bin.coverage;

  function supplementaryReading(bin,field) {
    if (field==='issued' && bin.issued_stock_as_at)
      return {source:'Rental Stock',description:'gear issues from Rental Stock',at:bin.issued_stock_as_at};
    if (field==='returned' && bin.returnSubset)
      return {source:'Earlier hires',description:'returns on earlier hires',at:local(millis(bin.returnSubsetEnd)-1000)};
    if (field==='consumable_units' && bin.consumable_units_stock_as_at)
      return {source:'Sales Stock',description:'consumable units from Sales Stock',at:bin.consumable_units_stock_as_at};
    return null;
  }

  // Only a source that ends within this bucket needs an early cutoff label.
  // Completing an earlier half hour must not give it the latest export time.
  function partialReadingLimits(bin,series) {
    if (!bin || bin.day) return null;
    const limits=series.map(([field,label])=>{
      const ranges=(salesField(field)?bin.consumableCovered:bin.covered) || [];
      const extra=supplementaryReading(bin,field);
      const at=extra?.at || (ranges.length ? local(millis(ranges.at(-1).end)-1000) : '');
      const early=at>=bin.start && millis(at)+1000<millis(bin.end);
      const source=extra?.source || 'Transactions';
      const summary=early ? source+' through '+time(at)
        : !numeric(bin[field]) ? 'No reading' : extra || seriesCoverage(bin,field)==='full'
          ? source+' to interval end' : 'Partial coverage';
      return {label,summary,early};
    });
    return limits.some(limit=>limit.early)?limits:null;
  }

  // Require adjacent observed sources at a boundary. An intervening
  // unobserved bucket is a data gap and does not earn a source-change marker.
  function movementSourceChanges(bins,series) {
    const changes=new Map();
    for (const [i,b] of bins.entries()) {
      const previous=bins[i-1];
      for (const [field,label] of series) {
        if (!numeric(b[field])) continue;
        const ranges=salesField(field)?b.consumableCovered:b.covered;
        const extra=supplementaryReading(b,field);
        let at,description;
        if (extra) {
          const end=ranges?.at(-1)?.end;
          const lastReading=b.stock_evidence?.['last_'+field] || extra.at;
          if (end && end>b.start && end<b.end && lastReading>=end) at=end;
          else if (!ranges?.length && previous?.end===b.start && numeric(previous[field])) {
            const before=salesField(field)?previous.consumableCovered:previous.covered;
            if (before?.at(-1)?.end===b.start) at=b.start;
          }
          description=extra.description;
        } else if (previous?.end===b.start && numeric(previous[field]) && supplementaryReading(previous,field) &&
                   ranges?.[0]?.start===b.start) {
          at=b.start; description=label.toLowerCase()+' from Transactions';
        }
        if (at) {
          if (!changes.has(at)) changes.set(at,new Set());
          changes.get(at).add(description);
        }
      }
    }
    return [...changes].sort(([a],[b])=>a.localeCompare(b)).map(([at,descriptions])=>({
      at,text:'Source change at '+time(at)+' AEST · '+[...descriptions].join(', ')
    }));
  }

  function counterTransactions(bin) {
    if (!bin || !movementFields.every(field=>numeric(bin[field]))) return null;
    const rental = bin.covered_intervals || [], sales = bin.consumable_covered_intervals || [];
    if (!rental.length || rental.length !== sales.length || !rental.every((r,i) =>
      millis(r.start) === millis(sales[i].start) && millis(r.end) === millis(sales[i].end))) return null;
    return bin.issued + bin.returned + bin.consumable_issues;
  }

  function comparableTotal(records) {
    const measured = records.filter(movementObserved);
    return measured.length && measured.every(b=>numeric(b.counter)) ? total(measured.map(b=>b.counter)) : null;
  }

  function windowStatus(start, end, cutoff, ranges, observed) {
    if (observed) return ranges.length===1 && millis(ranges[0].start)<=millis(start) &&
      millis(ranges[0].end)>=millis(end) ? 'full' : 'partial';
    return cutoff && millis(start)>millis(cutoff) ? 'future' : 'unknown';
  }

  function commonWindows(rental,sales) {
    const common = [];
    for (const r of rental) for (const s of sales) {
      const start = r.start > s.start ? r.start : s.start, end = r.end < s.end ? r.end : s.end;
      if (start < end) common.push({start,end});
    }
    return common;
  }

  function movementProfile(day, selectedShift, asat, consumableAsat, returnWindow, stockSources) {
    const selected = day.shifts.filter(s => !selectedShift || s.shift === selectedShift).sort((a,b) => a.start.localeCompare(b.start));
    if (!selected.length) return null;
    const events = selected.flatMap(s => s.events || []).sort((a,b) => a.at.localeCompare(b.at));
    const bins = [];
    for (const shift of selected) {
      for (const raw of shift.bins) {
        const start = raw.start, end = raw.end || local(millis(start) + 1800000);
        const covered = raw.covered_intervals || [], consumableCovered = raw.consumable_covered_intervals || [];
        const coverage = windowStatus(start,end,asat,covered,numeric(raw.issued) || numeric(raw.returned));
        const consumableCoverage = windowStatus(start,end,consumableAsat,consumableCovered,numeric(raw.consumable_issues) || raw.consumable_units>0);
        const chartCovered = commonWindows(covered,consumableCovered);
        const chartCoverage = windowStatus(start,end,[asat,consumableAsat].filter(Boolean).sort().at(-1),chartCovered,
          movementObserved(raw));
        const observed = raw.stock_evidence || {};
        const bin = {...raw, end, coverage, covered, consumableCoverage, consumableCovered, chartCoverage, chartCovered,
          counter:counterTransactions(raw), events:events.filter(ev => ev.at >= start && ev.at < end)};
        if (returnWindow && start<returnWindow.end && end>returnWindow.start && coverage!=='full') {
          bin.returnSubset=true;
          bin.returnSubsetEnd=returnWindow.end;
          bin.returned=raw.returned ?? 0;
        }
        // Timed stock observations are outside the ledger's measured window.
        // Ledger events there can overlap them, so only add the disjoint in-window count.
        for (const field of ['issued','consumable_units']) {
          if (numeric(observed[field]) && seriesCoverage(bin,field) !== 'full') {
            const ranges = salesField(field)?consumableCovered:covered;
            const inside = bin.events.reduce((n,ev)=>n+(ranges.some(r=>r.start<=ev.at && ev.at<r.end) ? ev[field] || 0 : 0),0);
            bin[field] = inside + Math.max(observed[field], (raw[field] || 0)-inside);
            bin[field+'_stock_as_at'] = salesField(field)?stockSources?.sales_as_at:stockSources?.rental_as_at;
          }
        }
        // These are totals for a half hour. All observed series share the same
        // x coordinate, including the part of the current bin seen by all sources.
        const cutoffs = [bin.issued_stock_as_at, bin.consumable_units_stock_as_at,
          bin.returnSubset && local(millis(bin.returnSubsetEnd)-1000)].filter(t=>t && t>=start);
        if (cutoffs.length) bin.observationMidpoint = (millis(start)+Math.min(millis(end),...cutoffs.map(millis)))/2;
        if ((bin.returnSubset || numeric(observed.issued) || numeric(observed.consumable_units)) && chartCoverage!=='full') bin.chartCoverage='partial';
        bins.push(bin);
      }
    }
    const times = [events[0]?.at,events.at(-1)?.at,...bins.flatMap(b=>[b.stock_evidence?.first,b.stock_evidence?.last])].filter(Boolean).sort();
    return {start:bins[0]?.start, end:bins.at(-1)?.end, bins, counter:comparableTotal(bins),
      ...Object.fromEntries([...movementFields,'consumable_units'].map(field=>[field,total(bins.map(b=>b[field]))])),
      stockIssues:bins.some(b=>numeric(b.stock_evidence?.issued)), stockUnits:bins.some(b=>numeric(b.stock_evidence?.consumable_units)),
      returnSubset:bins.some(b=>b.returnSubset),
      first:times[0], last:times.at(-1)};
  }

  function dailyCoverage(bins, status, hasValue) {
    if (bins.length && bins.every(b=>status(b)==='full')) return 'full';
    if (bins.some(hasValue)) return 'partial';
    return bins.length && bins.every(b=>status(b)==='future') ? 'future' : 'unknown';
  }

  function dayProfile(days, getProfile, names) {
    const bins = days.slice().reverse().map(day => {
      const p = getProfile(day), pieces = p?.bins || [];
      const observed = pieces.some(b=>names.some(f=>numeric(b[f])));
      const start = day.date+'T06:00:00', end = local(millis(start)+86400000);
      const bucket={day:day.date,start,end,coverage:dailyCoverage(pieces,b=>b.coverage,b=>numeric(b.issued) || numeric(b.returned) || numeric(b.count_events)),
        first:p?.first,last:p?.last,tools:p?.tools,cons:p?.cons,unattributed_counts:p?.unattributed_counts || 0,unconfirmed_counts:p?.unconfirmed_counts || 0};
      if (names.includes('count_events') && !p) bucket.noStocktakeProfile=true;
      if (names.includes('consumable_issues')) {
        bucket.consumableCoverage = dailyCoverage(pieces,b=>b.consumableCoverage,b=>numeric(b.consumable_issues) || b.consumable_units>0);
        bucket.chartCoverage = dailyCoverage(pieces,b=>b.chartCoverage,movementObserved);
        bucket.consumable_units = p?.consumable_units;
        bucket.counter = p?.counter;
        bucket.stockIssues = p?.stockIssues;
        bucket.stockUnits = p?.stockUnits;
        bucket.returnSubset = p?.returnSubset;
      }
      for(const f of names) bucket[f]=observed && numeric(p?.[f]) ? p[f] : null;
      return bucket;
    });
    const at = k=>bins.map(b=>b[k]).filter(Boolean).sort();
    return {daily:true,bins,start:bins[0].start,end:bins.at(-1).end,first:at('first')[0],last:at('last').at(-1),
      consumable_units:total(bins.map(b=>b.consumable_units)),counter:comparableTotal(bins),
      stockIssues:bins.some(b=>b.stockIssues),stockUnits:bins.some(b=>b.stockUnits),
      returnSubset:bins.some(b=>b.returnSubset),
      daysWithActivity:bins.filter(b=>names.some(f=>b[f]>0)).length,
      unattributed_counts:total(bins.map(b=>b.unattributed_counts)),unconfirmed_counts:total(bins.map(b=>b.unconfirmed_counts)),...Object.fromEntries(names.map(f=>[f,total(bins.map(b=>b[f]))]))};
  }

  function limitAndTicks(maximum) {
    const base = Math.pow(10, Math.floor(Math.log10(Math.max(maximum,1))));
    const step = [0.2,0.25,0.5,1,2].map(n => n*base).find(n => Number.isInteger(n) && maximum <= n*4) || Math.max(1, base);
    const count = Math.max(1, Math.ceil(maximum / step));
    return Array.from({length:count+1}, (_, i) => i*step);
  }

  // Join adjacent measured intervals or adjacent stock observations. An unknown
  // half hour breaks the trace, even when the bins on either side have values.
  function seriesGeometry(bins, field, x, y) {
    const segments = [], observedSegments = [], points = [];
    let previous = null, active = null, activeObserved = null;
    for (const [i,b] of bins.entries()) {
      const value = b[field];
      if (!numeric(value)) { previous = active = activeObserved = null; continue; }
      const coverage = seriesCoverage(b, field);
      const covered = (salesField(field) ? b.consumableCovered : b.covered) || [];
      let at = (millis(b.start)+millis(b.end))/2;
      if (coverage !== 'full' && !b.day) {
        const observedSeries = numeric(b.stock_evidence?.[field]) || (field==='returned' && b.returnSubset);
        const recorded = b.events?.filter(ev=>ev[field]>0).at(-1)?.at || b.last;
        if (observedSeries && numeric(b.observationMidpoint)) at = b.observationMidpoint;
        else if (recorded) at = millis(recorded);
        else if (covered.length) at = (millis(covered[0].start) + millis(covered[0].end))/2;
        else if (b.elapsed_end) at = (millis(b.start)+millis(b.elapsed_end))/2;
      }
      const span = covered.find(r=>millis(r.start)<=at && at<millis(r.end));
      const point = {x:x(at), y:y(value), value, i, span, full:coverage==='full',
        observedOnly:coverage!=='full' && !covered.length &&
          (numeric(b.stock_evidence?.[field]) || (field==='returned' && b.returnSubset) || (field==='count_events' && value>0))};
      points.push(point);
      const adjacent = previous && bins[previous.i].end===b.start;
      const leftCovered = previous && (previous.full || previous.span?.end===b.start);
      const rightCovered = point.full || point.span?.start===b.start;
      if (adjacent && ((leftCovered && rightCovered) || (b.day && field==='count_events'))) {
        active.push(point);
      } else {
        active = [point]; segments.push(active);
      }
      if (adjacent && point.observedOnly && previous.observedOnly && !b.day) {
        if (!activeObserved) {activeObserved=[previous];observedSegments.push(activeObserved);}
        activeObserved.push(point);
      } else activeObserved=null;
      previous=point;
    }
    return {points, segments, observedSegments};
  }

  function movementCurve(points) {
    if (!points.length) return {full:'',pathTo:()=>''};
    const coords = (x,y)=>x.toFixed(2)+' '+y.toFixed(2);
    const first=points[0], last=points.at(-1);
    let full='M '+coords(first.x,first.y);
    if (points.length===1) return {full,pathTo:x=>x>=first.x ? full : ''};
    const straight=points.length===2;
    const slopes = points.slice(1).map((p,i)=>(p.y-points[i].y)/(p.x-points[i].x));
    // Bound the tangents by both neighbouring slopes. Peaks and plateaus have
    // horizontal tangents, and the curve stays inside each measured y range.
    const tangent = i=>{
      if (i===0) return slopes[0];
      if (i===slopes.length) return slopes[i-1];
      const before=slopes[i-1], after=slopes[i];
      return before*after>0 ? Math.sign(after)*Math.min(Math.abs(before),Math.abs(after)) : 0;
    };
    const pieces=[];
    for (let i=1;i<points.length;i++) {
      const a=points[i-1], b=points[i], step=(b.x-a.x)/3;
      const left=a.y+step*tangent(i-1), right=b.y-step*tangent(i);
      pieces.push({a,b,left,right,prefixEnd:full.length});
      full+=straight ? ' L '+coords(b.x,b.y)
        : ' C '+coords(a.x+step,left)+' '+coords(b.x-step,right)+' '+coords(b.x,b.y);
    }
    function pathTo(x) {
      if (!(x>=first.x)) return '';
      if (x>=last.x) return full;
      const {a,b,left,right,prefixEnd}=pieces.find(piece=>x<piece.b.x);
      const prefix=full.slice(0,prefixEnd);
      if (x===a.x) return prefix;
      const t=(x-a.x)/(b.x-a.x), mix=(v,w)=>v+(w-v)*t;
      if (straight) return prefix+' L '+coords(x,mix(a.y,b.y));
      // The cubic x controls are evenly spaced, so t is the fraction of elapsed
      // time. Split the last cubic at t (de Casteljau), keeping its actual bend.
      const y1=mix(a.y,left), middle=mix(left,right), y2=mix(y1,middle);
      const y=mix(y2,mix(middle,mix(right,b.y)));
      const step=(x-a.x)/3;
      return prefix+' C '+coords(a.x+step,y1)+' '+coords(x-step,y2)+' '+coords(x,y);
    }
    return {full,pathTo};
  }

  function movementPath(points) {
    return movementCurve(points).full;
  }

  // Grow the measured paths on a single clock. Pausing the clock also freezes
  // every material layer, since they all reference the same piece of glass.
  function tubePlayback(plot, motion, tubes, points, paused, onPause) {
    const duration=2800;
    const xs=points.map(point=>point.x), first=Math.min(...xs), last=Math.max(...xs);
    const markers=Array.from(plot.querySelectorAll('.stx-dot[data-x],.stx-peak[data-x]'),
      node=>({node,x:Number(node.dataset.x)})).sort((a,b)=>a.x-b.x);
    const picker=plot.querySelector('.stx-picker');
    const still=window.matchMedia('(prefers-reduced-motion: reduce), (forced-colors: active)');
    let elapsed=0, previousFrame=null, frame=null, visible=false, destroyed=false, shown=markers.length;
    const canPlay=()=>first<last && !still.matches;
    function paint() {
      const complete=elapsed===duration;
      const head=complete?Infinity:first+(last-first)*elapsed/duration;
      for (const {node,curve} of tubes) {
        const d=complete?curve.full:curve.pathTo(head);
        if (node.getAttribute('d')!==d) node.setAttribute('d',d);
      }
      while (shown>0 && markers[shown-1].x>head) markers[--shown].node.style.visibility='hidden';
      while (shown<markers.length && markers[shown].x<=head) markers[shown++].node.style.removeProperty('visibility');
      picker.classList.toggle('stx-current-picker-hidden',!complete);
    }
    function button() {
      motion.hidden=!canPlay();
      const replay=elapsed===duration;
      const label=(replay?'Replay':paused?'Resume':'Pause')+' chart animation';
      const icon=replay?'<path d="M3 6a5.4 5.4 0 1 1-.15 4M3 2.8V6h3.3" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>':
        paused?'<path d="M4 2.5v11l9-5.5z"/>':'<path d="M3.5 3h3.2v10H3.5zm5.8 0h3.2v10H9.3z"/>';
      motion.setAttribute('aria-label',label);
      motion.title=label;
      motion.innerHTML='<svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">'+icon+'</svg>';
    }
    function stopFrame() {
      if (frame!==null) cancelAnimationFrame(frame);
      frame=previousFrame=null;
    }
    function tick(now) {
      frame=null;
      if (destroyed) return;
      if (previousFrame!==null) elapsed=Math.min(duration,elapsed+now-previousFrame);
      previousFrame=now;
      paint();
      if (elapsed<duration) frame=requestAnimationFrame(tick);
      else button();
    }
    function sync() {
      if (destroyed || !visible || document.hidden || paused || elapsed===duration) stopFrame();
      else if (frame===null) frame=requestAnimationFrame(tick);
    }
    function finish() {
      if (destroyed || elapsed===duration) return;
      stopFrame();
      elapsed=duration;
      paint();
      button();
    }
    motion.onclick=()=>{
      if (!canPlay()) return;
      if (elapsed===duration) {
        elapsed=0;
        previousFrame=null;
        paused=false;
        plot.classList.remove('is-inspecting');
        paint();
      } else paused=!paused;
      onPause(paused);
      button();
      sync();
    };
    function preferenceChanged() {
      if (still.matches && elapsed<duration) finish();
      else button();
    }
    if (paused || !canPlay()) finish();
    else {paint();button();}
    still.addEventListener('change',preferenceChanged);
    document.addEventListener('visibilitychange',sync);
    return {
      setVisible(value) {visible=value;sync();},
      finish,
      destroy() {
        destroyed=true;
        stopFrame();
        still.removeEventListener('change',preferenceChanged);
        document.removeEventListener('visibilitychange',sync);
        motion.onclick=null;
      }
    };
  }

  function quietPeriod(bins, fields) {
    let running, best;
    for (const b of bins) {
      if ((b.chartCoverage || b.coverage) !== 'full' || b.unattributed_counts > 0 || b.unconfirmed_counts > 0 || b.consumable_units > 0 || fields.some(f => b[f] !== 0)) { running = null; continue; }
      if (running && running.end === b.start) running.end = b.end;
      else running = {start:b.start, end:b.end};
      if (!best || millis(running.end)-millis(running.start) > millis(best.end)-millis(best.start)) best = {...running};
    }
    return best;
  }

  function shiftAtReport(data) {
    const at = millis(data?.report_at || data?.as_at);
    return (data?.shifts || []).find(shift => millis(shift.start) <= at && at < millis(shift.end)) || null;
  }

  function issueCoverageEnd(data, sales) {
    let latest = '';
    const key = sales ? 'consumable_covered_intervals' : 'covered_intervals';
    for (const shift of data?.shifts || []) {
      const ranges = shift[key] || (shift.bins || []).flatMap(b=>b[key] || []);
      for (const range of ranges) if (range.end > latest) latest = range.end;
    }
    // Exports store an exclusive upper bound, one second after the last covered clock.
    return latest ? local(millis(latest)-1000) : '';
  }

  function priorCoveredShift(data, before) {
    const candidates = (data?.shifts || []).filter(s=>s.end<=before).sort((a,b)=>b.end.localeCompare(a.end));
    return candidates.find(s=>s.bins?.length===24 && s.bins.every(b=>{
      const end = b.end || local(millis(b.start)+1800000);
      return movementFields.every(field=>numeric(b[field])) &&
        [b.covered_intervals,b.consumable_covered_intervals].every(r=>r?.some(i=>i.start<=b.start && i.end>=end));
    }));
  }

  function mount(host, mode, data, overview = false) {
    if (!host || !controls[mode]) return;
    host.hidden=false;
    const previous = mounts.get(host);
    previous?.observer?.disconnect();
    previous?.playback?.destroy();
    const old = previous?.mode === mode && previous.overview === overview ? previous : null;
    const model = controls[mode], isCount = mode === 'stocktake';
    const teamOnly = isCount && data?.team_only === true;
    const locked = overview ? shiftAtReport(data) : null;
    const reportAt = data?.report_at || data?.as_at;
    const sourceAt = data?.asat || data?.as_at || '';
    const asat = overview && millis(reportAt) < millis(sourceAt) ? reportAt : sourceAt;
    const consumableAsat = data?.consumable_as_at && overview && millis(reportAt) < millis(data.consumable_as_at)
      ? reportAt : data?.consumable_as_at || '';
    const chartAsat = [asat,consumableAsat,data?.stock_evidence?.rental_as_at,data?.stock_evidence?.sales_as_at].filter(Boolean).sort().at(-1);
    const days = (isCount ? data?.days || [] : movementDays(data || {})).slice().sort((a,b) => b.date.localeCompare(a.date));
    const uid = 'mmg-trend-' + (++nextId);
    let series = model.series;
    let names = series.map(([field]) => field);
    const state = {mode, overview, day:old?.day, shift:old?.shift || '', person:teamOnly ? '' : old?.person || '', paused:old?.paused || false, activeBin:old?.activeBin ?? null};
    if (overview) {
      state.day = locked?.day;
      state.shift = locked?.shift || '';
      state.person = '';
      if (state.day !== old?.day || state.shift !== old?.shift) state.activeBin = null;
    }
    mounts.set(host,state);
    host.classList.add('shift-trend');
    host.classList.toggle('is-count', isCount);
    host.classList.toggle('stx-overview', overview);
    host.classList.toggle('is-paused', state.paused);
    host.setAttribute('aria-labelledby',uid+'-title');
    const source = isCount ? model.source+(asat?' · Data to '+stamp(asat)+' AEST':'')
      : sourceAt ? 'Transactions exported '+stamp(sourceAt)+' AEST' : 'Transaction export time unavailable';
    const gearEnd = !isCount && issueCoverageEnd(data,false), salesEnd = !isCount && issueCoverageEnd(data,true);
    const through = at => at ? 'through '+stamp(at)+' AEST' : 'unavailable';
    const issueDates = isCount?'':gearEnd && gearEnd===salesEnd ? 'Tool and consumable issue dates covered '+through(gearEnd)
      : 'Tool issue dates '+through(gearEnd)+' · Consumable issue dates '+through(salesEnd);
    host.innerHTML = '<header class="sth"><div class="sth-title"><span class="sth-icon">'+svgLine+'</span><div><h3 id="'+uid+'-title">'+esc(model.title)+'</h3>'+
      '<p>'+esc(source)+'</p>'+(issueDates?'<p>'+esc(issueDates)+'</p>':'')+'</div></div></header>';
    if (!days.length || (overview && !locked)) {
      const message = overview ? 'No transaction coverage is available for the shift at this report time.' : 'Recorded shift data is unavailable for this report.';
      host.insertAdjacentHTML('beforeend','<p class="stx-unavailable">'+esc(overview ? message : data?.reason || message)+'</p>');
      return;
    }
    const hasEntries = d => isCount ? d.profiles?.some(p => p.count_events > 0) : d.shifts.some(s => movementFields.some(field=>s[field]>0) || s.consumable_units>0 || s.bins?.some(b=>b.stock_evidence?.issued>0 || b.stock_evidence?.consumable_units>0));
    if (state.day!=='all' && !days.some(d => d.date === state.day)) state.day = (days.find(hasEntries) || days[0]).date;
    if (!overview) host.insertAdjacentHTML('beforeend','<div class="stx-filters">'+
      '<label class="stx-field"><span>Operating day</span><select data-day><option value="all">All dates · daily totals</option>'+days.map(d => '<option value="'+esc(d.date)+'">'+esc(date(d.date))+'</option>').join('')+'</select></label>'+
      '<fieldset class="stx-shift"><legend>Shift</legend><div>'+[['','Full day'],['Day','Day'],['Night','Night']].map(([v,t])=>'<button type="button" aria-pressed="false" data-shift="'+v+'">'+t+'</button>').join('')+'</div></fieldset>'+
      (isCount && !teamOnly?'<label class="stx-field"><span>Stocktaker</span><select data-person></select></label>':'')+
      '</div>');
    host.insertAdjacentHTML('beforeend','<div data-content></div>');
    const find = s => host.querySelector(s);
    const weekdays = find('[data-day]'), people = find('[data-person]'), content = find('[data-content]');
    if (weekdays) {
      weekdays.value = state.day;
      weekdays.onchange = () => {state.day = weekdays.value; state.activeBin = null; state.returnSelection=null; render();};
    }
    for (const btn of host.querySelectorAll('[data-shift]')) btn.onclick = () => {state.shift = btn.dataset.shift; state.activeBin = null; state.returnSelection=null; render();};
    if (people) people.onchange = () => {state.person = people.value; state.activeBin = null; render();};
    function render() {
      state.observer?.disconnect();
      state.playback?.destroy();
      const day = days.find(d => d.date === state.day);
      const daily = state.day === 'all';
      const scopeDays=daily?days:[day], shifts=scopeDays.flatMap(d=>d.shifts||[]);
      if (weekdays) weekdays.value=state.day;
      if (state.shift && !shifts.some(s => s.shift===state.shift)) state.shift = '';
      for (const btn of host.querySelectorAll('[data-shift]')) {
        btn.disabled = !!btn.dataset.shift && !shifts.some(s => s.shift === btn.dataset.shift);
        btn.setAttribute('aria-pressed',String(btn.dataset.shift === state.shift));
      }
      const group=d=>state.shift?d.shifts.find(s=>s.shift===state.shift):d;
      let countContext='';
      if(isCount){
        if (people) {
          const available = new Set(['',state.person,...scopeDays.flatMap(d=>(group(d)?.profiles||[]).map(p=>p.name || ''))]);
          people.replaceChildren(...[...available].sort().map(name=>new Option(name || 'All stocktakers',name)));
          people.value=state.person;
        }
        let period;
        if (daily) {
          period=date(scopeDays.at(-1).date)+' – '+date(scopeDays[0].date);
        } else {
          const start=day.date+(state.shift==='Night'?'T18:00:00':'T06:00:00');
          const end=local(millis(start)+(state.shift?12:24)*3600000);
          period=stamp(start)+' – '+(end.slice(0,10)===day.date?time(end):stamp(end))+' AEST';
        }
        countContext=(state.shift?state.shift+' shift':daily?'All shifts':'Full operating day')+' · '+period+' · '+(state.person || 'All stocktakers');
      }
      const entry=d=>isCount?(group(d)?.profiles||[]).find(p=>(p.name||'')===state.person):movementProfile(d,state.shift,asat,consumableAsat,data.return_observation_window,data.stock_evidence);
      const profile = daily ? dayProfile(scopeDays,entry,model.series.map(([field])=>field)) : entry(day);
      if (!profile?.bins?.length || (daily && isCount && profile.bins.every(b=>b.noStocktakeProfile))) {
        const message=isCount && state.person?'No stocktake records for '+state.person+' in this selection.':'No recorded intervals are available for this selection.';
        content.innerHTML='<p class="stx-unavailable">'+esc(message)+'</p>'+(countContext?'<p class="stx-evidence">'+esc(countContext)+'</p>':'');
        return;
      }
      const allBins = profile.bins;
      const elapsed = !daily && chartAsat>=profile.start && chartAsat<profile.end ?
        allBins.filter(b=>b.start<=chartAsat) : allBins;
      const bins = elapsed;
      const zoomed = bins.length<allBins.length;
      const plotted = {...profile,bins};
      series = !isCount && profile.stockUnits ? [model.series[0],model.series[1],['consumable_units','Consumable units issued','sale']] : model.series;
      names = series.map(([field])=>field);
      if (overview) {
        const selected = shifts.find(s=>s.shift===state.shift);
        if (selected) {
          const end = selected.start.slice(0,10) === selected.end.slice(0,10) ? time(selected.end) : stamp(selected.end);
          find('h3').textContent=selected.shift+' shift · '+model.title;
          find('.sth p').textContent=stamp(selected.start)+' – '+end+' AEST · '+source;
        }
      }
      const covered = bins.some(b => b.coverage==='full' || b.coverage==='partial' || names.some(f => numeric(b[f])));
      const distinct = numeric(profile.tools) && numeric(profile.cons) && covered ? profile.tools + profile.cons : null;
      const metrics = isCount ? [
        ['Count entries',covered ? fmt(profile.count_events) : '—','Recorded checks','count'],
        [daily?'Days with counts':'Distinct items',daily?(covered?fmt(profile.daysWithActivity):'—'):fmt(distinct),
          daily?'Operating dates':numeric(distinct)?fmt(profile.tools)+' tool assets · '+fmt(profile.cons)+' consumable lines':'','neutral']
      ] : [
        ['Gear issued',fmt(profile.issued),profile.stockIssues?'Recorded issues':'Rental gear','issue'],
        ['Gear returned',fmt(profile.returned),profile.returnSubset?'Recorded returns':'Rental gear','return'],
        profile.stockUnits ? ['Consumable units issued',fmt(profile.consumable_units),'Recorded units','sale']
          : ['Consumable issues',fmt(profile.consumable_issues),numeric(profile.consumable_units) ? fmt(profile.consumable_units)+' units issued' : 'Units unavailable','sale']
      ];
      const latestLimits=!isCount && !daily && partialReadingLimits(bins.at(-1),series);
      if (latestLimits) latestLimits.forEach((limit,i)=>{metrics[i][2]=limit.summary+(limit.early?' AEST':'');});
      const firstLast = profile.first && profile.last ? [profile.first,profile.last] : [];
      content.innerHTML = '<div class="stx-metrics">'+metrics.map(([label,value,sub,tone])=>'<div class="stx-metric tone-'+tone+'"><span>'+esc(label)+'</span><strong>'+esc(value)+'</strong>'+(overview && sub==='Rental gear'?'':'<small>'+esc(sub)+'</small>')+'</div>').join('')+
        '<div class="stx-timing">'+(firstLast.length ?
          firstLast.map((at,i)=>'<span><i class="stx-signal"></i>'+(i?'Last':'First')+(isCount?' count':' activity')+' <b title="'+esc(stamp(at))+' AEST">'+esc(at.slice(0,10)!==state.day?at.slice(8,10)+' '+new Intl.DateTimeFormat('en-AU',{month:'short',timeZone:'UTC'}).format(new Date(millis(at)))+' · ':'')+esc(time(at))+'</b></span>').join('')
          : '<span>'+(teamOnly && profile.count_events>0 ? (daily?'Counts grouped by operating day':'Counts grouped by half hour') :
            covered?'No timed '+(isCount?'counts':'movements')+' recorded':'No timed records available')+'</span>')+'</div></div>'+
        '<div class="stx-chart"><div class="stx-charthead"><div><h4>'+(isCount?'Count entries':profile.stockUnits?'Gear movements and consumable units':'Counter activity')+(daily?' by operating day':' per half hour')+'</h4>'+
        (isCount?'<p>'+esc(countContext+(zoomed?' · Readings through '+stamp(chartAsat)+' AEST':''))+'</p>':
          (overview && !zoomed)?'':'<p>'+esc(zoomed?'Elapsed activity · '+time(profile.start)+'–'+time(chartAsat)+' AEST':(state.shift ? state.shift+' shift' : daily?'All shifts':'Full operating day')+' · '+(daily?date(bins[0].day)+' – '+date(bins.at(-1).day):time(profile.start)+'–'+time(profile.end)+' AEST'))+'</p>')+'</div>'+
        '<button type="button" class="stx-motion" data-motion></button></div>'+
        '<div class="stx-legend">'+series.map(([,label,tone])=>'<span class="tone-'+tone+'"><i></i>'+label+'</span>').join('')+'</div>'+
        '<div class="stx-coordinate"><div class="stx-y" aria-hidden="true"></div><div><div class="stx-plot"></div><div class="stx-x" aria-hidden="true"></div></div></div>'+
        '<div class="stx-inspector"><div class="stx-selected" data-bucket></div><label class="stx-slider"><span>'+(daily?'Explore dates':'Explore time')+'</span><input type="range" min="0" max="'+(bins.length-1)+'" step="1"></label></div>'+
        (isCount?'<p class="stx-evidence" data-notes></p>':'')+
        '<details class="stx-detail"><summary>'+(daily?'Selected day details':'Half-hour detail')+'</summary><div data-detail></div>'+
        (isCount?'':'<p class="stx-evidence" data-notes></p>')+'</details></div>';
      const notes = [];
      if (!isCount) {
        const workload = document.createElement('p');
        workload.className = 'stx-workload';
        const strong = document.createElement('strong');
        strong.textContent = numeric(profile.counter) ? fmt(profile.counter)+' recorded counter transactions' : 'Recorded activity';
        let evidenceText = ' · Issue and return records cover different periods.';
        if (profile.stockIssues || profile.stockUnits) {
          const sources=[];
          if (profile.stockIssues) sources.push('gear issues from Rental Stock');
          if (profile.stockUnits) sources.push('consumable units from Sales Stock');
          if (profile.returnSubset) sources.push('returns from earlier hires');
          evidenceText = ' · '+sources.join(' · ')+'.';
        }
        workload.append(strong, document.createTextNode(numeric(profile.counter) ?
          ' · One per tool issued, tool returned or consumable issue.' : evidenceText));
        if ((!daily && bins.some(b=>b.chartCoverage==='unknown' || (b.chartCoverage==='partial' && !b.chartCovered?.length))) || state.returnSelection) {
          const target=state.returnSelection || priorCoveredShift(data,profile.start);
          if (target) {
            const button=document.createElement('button');
            button.type='button';button.className='stx-open-day stx-prior';
            button.textContent=state.returnSelection?'Back to selected '+(target.shift?'shift':'day'):'View fully covered shift · '+date(target.day)+' · '+target.shift;
            button.onclick=()=>{
              state.returnSelection=state.returnSelection?null:{day:state.day,shift:state.shift};
              state.day=target.day;state.shift=target.shift;state.activeBin=null;render();
              (find('.stx-prior') || find('.stx-motion'))?.focus({preventScroll:true});
            };
            workload.append(button);
          }
        }
        find('.stx-metrics').after(workload);
      }
      if(!isCount && !overview) notes.push('SiteIQ selects hires by issue date. Their returns appear at the recorded return time.');
      if(profile.returnSubset) notes.push('After the issue-date cutoff, gear returns count earlier hires in the export. A zero means no return was recorded for those hires in that interval.');
      const stockTimes=[];
      if (profile.stockIssues && data.stock_evidence?.rental_as_at) stockTimes.push('Rental Stock at '+stamp(data.stock_evidence.rental_as_at)+' AEST');
      if (profile.stockUnits && data.stock_evidence?.sales_as_at) stockTimes.push('Sales Stock at '+stamp(data.stock_evidence.sales_as_at)+' AEST');
      if (stockTimes.length) notes.push(stockTimes.join(' · ')+'.');
      if (isCount && profile.unattributed_counts) notes.push(fmt(profile.unattributed_counts)+' additional '+(profile.unattributed_counts===1?'check has':'checks have')+' no recorded operator.');
      if(isCount && profile.unconfirmed_counts) notes.push(fmt(profile.unconfirmed_counts)+' additional records have an unconfirmed quantity.');
      if(!isCount && data.reason) notes.push(data.reason);
      if(!isCount && data.consumable_excluded) notes.push(fmt(data.consumable_excluded)+' consumable issue records excluded due to incomplete or conflicting evidence.');
      if(!isCount && data.consumable_partial_source) notes.push('The latest export omits a transaction sheet. Consumable figures show the issues identified so far.');
      if(!isCount && !overview && data.excluded) notes.push(fmt(data.excluded)+' rental records excluded due to incomplete or conflicting evidence.');
      if (bins.some(b=>['unknown','partial'].includes(b.chartCoverage || b.coverage))) notes.push(isCount ?
        (daily?'Hatched days have partial or unavailable source coverage.':'Hatching marks gaps in source coverage.') :
        'The chart breaks a line when its source changes or the records leave a gap.');
      if (bins.some(b=>(b.chartCoverage || b.coverage)==='future')) notes.push('Shading marks time after the data cutoff.');
      const quiet = quietPeriod(bins,names);
      if (!overview && !daily && quiet) notes.push('Longest covered run of half hours with no recorded '+(isCount?'counts':'movements')+' · '+interval(quiet)+' AEST.');
      find('[data-notes]').textContent = notes.join(' ');
      draw(plotted);
    }

    function draw(profile) {
      const daily=profile.daily, bins = profile.bins, origin=millis(bins[0].start), finish=millis(bins.at(-1).end);
      const x = at => 1000 * (at-origin) / (finish-origin);
      const peak = Math.max(0,...bins.flatMap(b=>names.map(f=>numeric(b[f])?b[f]:0)));
      const ticks = limitAndTicks(peak), y = n => 194-186*n/ticks.at(-1);
      const plot=find('.stx-plot'), axis=find('.stx-x');
      find('.stx-y').innerHTML=ticks.map(n=>'<span style="top:'+y(n)/2+'%">'+fmt(n)+'</span>').join('');
      const tickCount = bins.length > 24 ? 6 : Math.min(bins.length,4);
      if(daily){
        const step=Math.max(1,Math.ceil(bins.length/5)), short=at=>new Intl.DateTimeFormat('en-AU',{day:'numeric',month:'short',timeZone:'UTC'}).format(new Date(at));
        axis.innerHTML=bins.map((b,i)=>i%step===0 || i===bins.length-1?'<span class="stx-day-label" style="left:'+x((millis(b.start)+millis(b.end))/2)/10+'%">'+esc(short(millis(b.start)))+'</span>':'').join('');
      }else{
        const axisTicks=Array.from({length:tickCount+1},(_,i)=>origin+(finish-origin)*i/tickCount);
        axis.innerHTML=axisTicks.map((at,i)=>'<span style="left:'+(100*i/tickCount)+'%">'+time(local(at))+'</span>').join('');
      }
      let shapes='<defs><pattern id="'+uid+'-hatch" width="8" height="8" patternUnits="userSpaceOnUse"><path d="M-1 1L1 -1M0 8L8 0M7 9L9 7" vector-effect="non-scaling-stroke" stroke="currentColor" opacity=".35" stroke-width=".8"/></pattern></defs>';
      // Light the upper-left glass wall and the opposing lower lip. Subtracting
      // an offset copy of the stroke keeps the reflection on the inside of
      // each bend. A fixed filter region also lights horizontal runs.
      const region=' filterUnits="userSpaceOnUse" x="-35" y="-25" width="1070" height="250"';
      const edge=(id,dx,dy)=>'<filter id="'+uid+'-'+id+'"'+region+'><feOffset in="SourceAlpha" dx="'+dx+'" dy="'+dy+'" result="inner"/>'+
        '<feComposite in="SourceGraphic" in2="inner" operator="out"/></filter>';
      shapes+='<defs>'+edge('tube-upper',0.8,1.3)+edge('tube-lower',-0.6,-0.95)+
        '<filter id="'+uid+'-tube-shadow"'+region+'><feOffset dx=".7" dy="2.1"/></filter></defs>';
      const rect=(a,b,style)=> b>a ? '<rect x="'+x(a)+'" y="0" width="'+(x(b)-x(a))+'" height="200" '+style+'/>' : '';
      const hatch='fill="url(#'+uid+'-hatch)"';
      for (const b of bins) {
        const low=millis(b.start),high=millis(b.end);
        const coverage = b.chartCoverage || b.coverage;
        if (coverage==='future') shapes+=rect(low,high,'class="stx-future"');
        if (coverage==='unknown' || (daily && coverage==='partial')) {
          const cap=!daily && chartAsat?Math.max(low,Math.min(high,millis(chartAsat))):high;
          shapes+=rect(low,cap,hatch)+rect(cap,high,'class="stx-future"');
        }
        if (!daily && coverage==='partial') {
          const cap=chartAsat?Math.min(high,Math.max(low,millis(chartAsat))):high;
          // The source is identified in the card. Keep the plot clear wherever
          // a register or a return record supplies an observed value.
          if (!isCount && (b.stock_evidence || b.returnSubset)) {
            shapes+=rect(cap,high,'class="stx-future"');
            continue;
          }
          let at=low;
          for(const band of b.chartCovered || b.covered || []) {
            const start=Math.max(low,millis(band.start)),end=Math.min(high,millis(band.end));
            shapes+=rect(at,Math.min(cap,start),hatch);at=Math.max(at,end);
          }
          shapes+=rect(at,cap,hatch)+rect(cap,high,'class="stx-future"');
        }
      }
      for(const n of ticks) shapes+='<path class="stx-guide" d="M0 '+y(n)+'H1000"/>';
      if (!isCount && !daily) {
        const changes=movementSourceChanges(bins,series);
        for (const change of changes) {
          const at=x(millis(change.at));
          shapes+='<path class="stx-source-divider" d="M'+at+' 0V200"><title>'+esc(change.text)+'</title></path>';
        }
        if (changes.length) find('.stx-coordinate').insertAdjacentHTML('afterend',
          '<div class="stx-source-changes">'+changes.map(change=>'<p>'+esc(change.text)+'</p>').join('')+'</div>');
      }
      if(!daily && !state.shift && origin < millis(state.day+'T18:00:00') && finish > millis(state.day+'T18:00:00')){
        const pivot=x(millis(state.day+'T18:00:00'));
        shapes+='<path class="stx-handover" d="M'+pivot+' 0V200"/>';
      }
      const allGeometry=series.map(([field])=>seriesGeometry(bins,field,x,y));
      const dots=[];
      const traces=[], tubeShapes=[], curves=[];
      series.forEach(([field,,tone],s)=>{
        const {points,segments,observedSegments}=allGeometry[s];
        const col='tone-'+tone;
        for(const seg of [...segments,...observedSegments]){
          if(seg.length>1){
            const curve=movementCurve(seg);
            const id=uid+'-tube-'+tubeShapes.length;
            curves.push(curve);
            // Every visible layer references the same growing section of glass.
            tubeShapes.push('<path id="'+id+'" data-tube-shape vector-effect="non-scaling-stroke"/>');
            const layer=(name,filter='')=>'<use href="#'+id+'" class="'+name+' '+col+'"'+
              (filter?' filter="url(#'+uid+'-'+filter+')"':'')+'/>';
            traces.push(layer('stx-aura stx-tube-shadow','tube-shadow'),layer('stx-tube-rim'),
              layer('stx-tube-body'),layer('stx-line'),layer('stx-tube-light','tube-upper'),layer('stx-tube-glint','tube-lower'),
              '<path class="stx-print-line '+col+'" d="'+curve.full+'"/>');
          }
        }
        const high=points.reduce((best,p)=>p.value>0 && (!best || p.value>best.value)?p:best,null);
        if(high) dots.push('<i class="stx-peak '+col+'" data-x="'+high.x+'" style="left:'+high.x/10+'%;top:'+high.y/2+'%"></i>');
        for(const p of points){
          if(p.value>0 || seriesCoverage(bins[p.i],field)!=='full' || segments.some(seg=>seg.length===1 && seg[0]===p))
            dots.push('<i class="stx-dot '+col+'" data-x="'+p.x+'" style="left:'+p.x/10+'%;top:'+p.y/2+'%"></i>');
        }
      });
      shapes+=(tubeShapes.length?'<defs>'+tubeShapes.join('')+'</defs>':'')+traces.join('');
      for (const [,,tone] of series) dots.push('<i class="stx-focus-dot tone-'+tone+'" hidden></i>');
      plot.innerHTML='<svg role="img" aria-labelledby="'+uid+'-graph-title" viewBox="0 0 1000 200" preserveAspectRatio="none"><title id="'+uid+'-graph-title">'+
        esc(model.title+(daily?' by operating day · ':' per half hour · ')+(daily?'All dates':date(state.day))+(state.shift?' · '+state.shift+' shift':' · Full day')+(state.person?' · '+state.person:''))+
        '</title>'+shapes+'</svg><div class="stx-marks" aria-hidden="true">'+dots.join('')+'</div><div class="stx-picker" aria-hidden="true"><i></i></div>';
      const motion=find('[data-motion]');
      const tubes=Array.from(plot.querySelectorAll('[data-tube-shape]'),(node,i)=>({node,curve:curves[i]}));
      const playback=tubePlayback(plot,motion,tubes,allGeometry.flatMap(g=>g.points),state.paused,paused=>{
        state.paused=paused;
        host.classList.toggle('is-paused',paused);
      });
      state.playback=playback;
      if ('IntersectionObserver' in window) {
        state.observer=new IntersectionObserver(entries=>playback.setVisible(entries.at(-1).isIntersecting));
        state.observer.observe(plot);
      } else playback.setVisible(true);
      const slider=find('.stx-slider input'),bucket=find('[data-bucket]'),pick=find('.stx-picker'),detail=find('[data-detail]');
      const focusDots = plot.querySelectorAll('.stx-focus-dot');
      const lastEvent = bins.reduce((last,b,i)=>(names.some(f=>b[f]>0) || (!isCount && b.consumable_units>0))?i:last,-1);
      const lastMeasured = bins.reduce((last,b,i)=>names.some(f=>numeric(b[f]))?i:last,-1);
      let displayed = -1;
      const select = i => {
        i=Math.max(0,Math.min(bins.length-1,i));
        if(displayed===i)return;
        displayed=i;
        const b=bins[i];
        const period=daily?date(b.day):interval(b)+' AEST', afterMidnight=!daily && b.start.slice(0,10)!==state.day;
        const dateStamp=(afterMidnight?date(b.start)+' · ':'')+period;
        const isolated=!daily && !isCount && !b.covered?.length && b.events?.some(ev=>ev.issued || ev.returned);
        const status = b.chartCoverage || b.coverage;
        const condition = b.noStocktakeProfile?'No stocktake records for '+(state.person || 'this selection'):b.stock_evidence?'Stock register observations':(isolated || b.returnSubset)?'Returns from earlier hires':({full:'',partial:'Partial coverage',future:'After data cutoff',unknown:'No export coverage'}[status] || '');
        const labels=series.map(([field,label])=>fmt(b[field])+' '+label.toLowerCase());
        const extraUnits = !isCount && !profile.stockUnits && b.consumable_units>0 && !(b.consumable_issues>0) ?
          fmt(b.consumable_units)+' additional '+(b.consumable_units===1?'unit':'units')+' on earlier issues' : '';
        if (extraUnits) labels.push(extraUnits);
        state.activeBin=i;
        slider.value=String(i);
        slider.setAttribute('aria-valuetext',dateStamp+' · '+labels.join(' · ')+(condition?' · '+condition:''));
        pick.style.left=x(millis(b.start))/10+'%';
        pick.style.width=(x(millis(b.end))-x(millis(b.start)))/10+'%';
        if (numeric(b.observationMidpoint)) {
          pick.firstElementChild.style.left=100*(b.observationMidpoint-millis(b.start))/(millis(b.end)-millis(b.start))+'%';
        } else pick.firstElementChild.style.removeProperty('left');
        focusDots.forEach((dot,s)=>{
          const point=allGeometry[s].points.find(p=>p.i===i);
          dot.hidden=!point;
          if (point) {
            dot.style.left=point.x/10+'%';
            dot.style.top=point.y/2+'%';
          }
        });
        bucket.innerHTML='<div class="stx-bucket-time"><strong>'+esc(period)+'</strong><small>'+esc(daily?(state.shift?state.shift+' shift':'All shifts'):afterMidnight?date(b.start):date(state.day))+(condition?' · '+esc(condition):'')+'</small></div>'+
          '<div class="stx-bucket-values">'+series.map(([field,label,tone])=>'<span class="tone-'+tone+'"><i></i><b>'+fmt(b[field])+'</b> '+label.toLowerCase()+'</span>').join('')+(extraUnits?'<span class="stx-extra-units">'+esc(extraUnits)+'</span>':'')+'</div>';
        const limits=!isCount && !daily && partialReadingLimits(b,series);
        if (limits) {
          const through=limits.map(limit=>limit.label+' · '+limit.summary).join(' / ');
          const note=i===bins.length-1?'Partial half-hour · source cutoffs shown above':'Partial half-hour (AEST) · '+through;
          bucket.insertAdjacentHTML('beforeend','<small class="stx-reading-limits">'+esc(note)+'</small>');
          slider.setAttribute('aria-valuetext',slider.getAttribute('aria-valuetext')+' · Partial half-hour (AEST) · '+through);
        }
        const row=(value,label)=>'<tr><th scope="row">'+esc(value)+'</th><td>'+esc(label)+'</td></tr>';
        let entries='', detailTotals='';
        if(isCount){
          const lineCount=numeric(b.tools)&&numeric(b.cons)?fmt(b.tools+b.cons):'—';
          detailTotals='<p>'+lineCount+' distinct items · '+fmt(b.tools)+' tool assets · '+fmt(b.cons)+' consumable lines'+
            (b.unattributed_counts?' · '+fmt(b.unattributed_counts)+' checks with no recorded operator':'')+
            (b.unconfirmed_counts?' · '+fmt(b.unconfirmed_counts)+' unconfirmed quantities':'')+'</p>';
          entries=(b.minutes||[]).map(([at,qty])=>row(at,fmt(qty)+' count '+(qty===1?'entry':'entries'))).join('');
          if(b.count_events>0 && b.first && !entries) entries=row(time(b.first),'First count')+(b.last && b.last!==b.first ? row(time(b.last),'Last count'):'');
        }else{
          const units = numeric(b.consumable_units) ? fmt(b.consumable_units)+' consumable units issued' : 'Consumable units unavailable';
          detailTotals='<p>'+esc(units)+'</p>';
          if (profile.stockUnits) detailTotals+='<p>'+esc(numeric(b.consumable_issues)?fmt(b.consumable_issues)+' consumable issue transactions recorded':'Consumable transaction count unavailable')+'</p>';
          if (b.stock_evidence) {
            const stock=b.stock_evidence;
            if (numeric(stock.issued)) detailTotals+='<p>'+esc(fmt(stock.issued)+' latest asset issues in Rental Stock')+'</p>';
            if (numeric(stock.consumable_units)) detailTotals+='<p>'+esc(fmt(stock.consumable_units)+' units issued in Sales Stock')+'</p>';
          }
          if (b.coverage !== b.consumableCoverage) {
            const label = {full:'covered',partial:'partly covered',future:'after cutoff',unknown:'unavailable'};
            detailTotals+='<p>'+esc('Gear coverage · '+label[b.coverage]+' / Consumable coverage · '+label[b.consumableCoverage])+'</p>';
          }
          entries=(b.events||[]).map(ev=>{
            let sales = '';
            if (ev.consumable_issues>0) {
              sales=fmt(ev.consumable_issues)+(ev.consumable_issues===1?' consumable issue':' consumable issues');
              if (numeric(ev.consumable_units)) sales+=' · '+fmt(ev.consumable_units)+(ev.consumable_units===1?' unit issued':' units issued');
            } else if (ev.consumable_units>0) {
              sales=fmt(ev.consumable_units)+(ev.consumable_units===1?' additional unit':' additional units')+' on earlier issues';
            }
            return row(ev.at.slice(11,19),[ev.issued?fmt(ev.issued)+' gear issued':'',ev.returned?fmt(ev.returned)+' gear returned':'',sales].filter(Boolean).join(' · '));
          }).join('');
        }
        if(daily){
          const first=b.first?'First '+(isCount?'count':'activity')+' '+time(b.first)+' AEST':'';
          const last=b.last?'Last '+(isCount?'count':'activity')+' '+time(b.last)+' AEST':'';
          detail.innerHTML=detailTotals+'<p>'+esc([first,last].filter(Boolean).join(' · ')||'No timed activity recorded for this selection.')+'</p>'+
            '<button type="button" class="stx-open-day">Explore half hours for this day</button>';
          detail.querySelector('button').onclick=()=>{state.day=b.day;state.activeBin=null;weekdays.value=state.day;render();weekdays.focus();};
          return;
        }
        if(entries) entries='<table><thead><tr><th scope="col">Time (AEST)</th><th scope="col">Recorded activity</th></tr></thead><tbody>'+entries+'</tbody></table>';
        else entries='<p>'+esc(b.stock_evidence || b.returnSubset ? 'No individual transaction times to show for this interval.' : status==='future'?'This interval follows the data cutoff.':status==='unknown'?'Export coverage is unavailable for this interval.':status==='partial'?'No timed entries in the observed part of this interval.':'No timed entries were recorded in this interval.')+'</p>';
        detail.innerHTML=detailTotals+entries;
      };
      const legend=find('.stx-legend');
      legend.innerHTML=series.map(([field,label,tone])=>{
        const peakBin=bins.reduce((best,b,i)=>b[field]>0 && (best<0 || b[field]>bins[best][field])?i:best,-1);
        if(peakBin<0) return '<span class="tone-'+tone+'"><i></i>'+label+'</span>';
        const bin=bins[peakBin], period=daily?date(bin.day):interval(bin)+' AEST';
        return '<button class="stx-peak-jump tone-'+tone+'" type="button" data-peak="'+peakBin+'" title="'+esc('Inspect '+label.toLowerCase()+' peak · '+period)+'"><i></i>'+label+' <small>Peak '+fmt(bin[field])+'</small></button>';
      }).join('');
      const inspect = i=>{state.playback?.finish();plot.classList.add('is-inspecting');select(i);};
      for(const btn of legend.querySelectorAll('[data-peak]'))btn.onclick=()=>{inspect(Number(btn.dataset.peak));slider.focus({preventScroll:true});};
      slider.oninput=()=>inspect(Number(slider.value));
      function pointer(event){
        const box=plot.getBoundingClientRect();
        if(!box.width)return;
        const at=origin+Math.max(0,Math.min(1,(event.clientX-box.left)/box.width))*(finish-origin);
        const pos=bins.findIndex(b=>at<millis(b.end));
        inspect(pos<0?bins.length-1:pos);
      }
      plot.onpointerdown=pointer;
      plot.onpointermove=e=>{if(e.pointerType==='mouse' || e.buttons===1)pointer(e);};
      select(state.activeBin ?? Math.max(0,lastEvent>=0?lastEvent:lastMeasured));
    }
    render();
  }

  function unmount(host) {
    if(!host)return;
    mounts.get(host)?.observer?.disconnect();
    mounts.get(host)?.playback?.destroy();
    mounts.delete(host);
    host.replaceChildren();
    host.hidden=true;
    host.removeAttribute('aria-labelledby');
    host.classList.remove('shift-trend','is-count','stx-visible','is-paused','stx-overview');
  }
  const mountOverview = (host, movements) => mount(host, 'movement', movements, true);
  window.MMGShiftTrends={mount,unmount,mountOverview,shiftAtReport,counterTransactions,movementProfile,seriesGeometry,movementPath,movementCurve,priorCoveredShift,issueCoverageEnd};
})();
