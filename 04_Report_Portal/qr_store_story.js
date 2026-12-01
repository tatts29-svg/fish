/* Clock times in the exports are already Queensland local time. */
(() => {
  "use strict";
  const number = new Intl.NumberFormat("en-AU");
  const dates = new Intl.DateTimeFormat("en-AU", {day:"numeric", month:"short", year:"numeric", timeZone:"UTC"});
  const measured = n => Number.isSafeInteger(n) && n >= 0;
  const reading = n => measured(n) ? number.format(n) : "Unavailable";
  const count = n => measured(n) ? n : 0;
  const units = (n, singular, plural = singular + "s") => number.format(n) + " " + (n === 1 ? singular : plural);
  const hourLabel = n => String(n).padStart(2,"0") + ":00";
  const hourRange = n => hourLabel(n) + "–" + hourLabel(n + 1);

  function element(tag, className, text) {
    const n = document.createElement(tag);
    if (className) n.className = className;
    if (text !== undefined) n.textContent = text;
    return n;
  }

  function stamp(value) {
    const match = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}:\d{2}))?/.exec(value || "");
    if (!match) return null;
    const d = new Date(Date.UTC(+match[1], +match[2]-1, +match[3]));
    return {day:dates.format(d), clock:match[4] || null};
  }

  function point(label, value) {
    const el = element("div","store-point");
    const dt = stamp(value);
    el.append(element("dt","",label), element("dd","",dt ? dt.day : "Unavailable"));
    if (dt) el.append(element("dd","store-time",dt.clock ? dt.clock + " AEST" : "Time unavailable"));
    return el;
  }

  function clockChart(hours) {
    const figure = element("figure","store-clock");
    const caption = element("figcaption","store-clock-title","Recorded interactions by hour");
    caption.append(element("span","","Across recorded dates · AEST"));
    figure.append(caption);
    const bins = Array(24).fill(null);
    const seen = new Set();
    for (const row of hours) {
      bins[row.hour] = measured(row.interactions) && !seen.has(row.hour) ? row.interactions : null;
      seen.add(row.hour);
    }
    const max = Math.max(0,...bins.filter(measured));
    const peaks = max ? bins.flatMap((n,hour)=>n===max ? [hour] : []) : [];
    const partial = bins.some(n=>n===null);
    const graph = element("div","store-clock-graph");
    graph.setAttribute("aria-hidden","true");
    for (let hour=0; hour<24; hour++) {
      const bin = element("span","store-hour");
      const total = bins[hour];
      bin.title = hourRange(hour) + " AEST · " + (total===null ? "Count unavailable" : units(total,"recorded interaction"));
      if (total===null) bin.classList.add("store-hour-unknown");
      if (total && max) {
        const bar = element("i","store-hour-bar");
        bar.style.height = total / max * 100 + "%";
        if (peaks.includes(hour)) bar.classList.add("store-peak-hour");
        bin.append(bar);
      }
      graph.append(bin);
    }
    const scale = element("div","store-clock-scale");
    scale.setAttribute("aria-hidden","true");
    for (const h of [0,6,12,18,24]) {
      const tick=element("span","",hourLabel(h));
      tick.style.left = h / 24 * 100 + "%";
      scale.append(tick);
    }
    figure.append(graph,scale);
    if (partial) figure.append(element("p","store-caveat","A dash marks an hour with an unavailable count. Peaks use the recorded hours."));
    if (max && peaks.length) {
      let peakTimes;
      if (peaks.length === 24) {
        peakTimes = "All 24 hours shared the peak";
      } else if (peaks.length <= 3) {
        peakTimes = (peaks.length === 1 ? "Peak hour " : "Joint peak hours ") + peaks.map(hourRange).join(", ") + " AEST";
      } else {
        peakTimes = units(peaks.length,"hour") + " shared the peak";
      }
      const readout=element("p","store-peak-readout",peakTimes + " · ");
      readout.append(element("span","store-peak-value",units(max,"interaction") + (peaks.length>1 ? " in each hour" : "")));
      figure.append(readout);
    }
    return figure;
  }

  function readings(parent, caption, headers, rows) {
    if (!rows.length) return;
    const wrap = element("div","store-table-wrap");
    const table = element("table","store-table");
    table.append(element("caption","",caption));
    const thead = table.createTHead().insertRow();
    headers.forEach(label=>{
      const th=element("th","",label);
      th.scope="col"; thead.append(th);
    });
    const body=table.createTBody();
    rows.forEach(cells=>{
      const tr=body.insertRow();
      cells.forEach((val,i)=>{
        const cell=element(i ? "td":"th","",val);
        if (!i) cell.scope="row";
        tr.append(cell);
      });
    });
    wrap.append(table);parent.append(wrap);
  }

  function timedRange(day) {
    const first = stamp(day.first_timed_at)?.clock, last = stamp(day.last_timed_at)?.clock;
    if (first && last && first !== last) return first + "–" + last;
    return first || last || "Time unavailable";
  }

  function breakdown(days, hours, minutes) {
    const detail = element("details","store-breakdown");
    detail.append(element("summary","",minutes.length ? "View dates, hours and recorded activity times" : "View activity by date and hour"));
    // Personal detail belongs to this report node and is discarded with it when the session clears.
    function loadRows() {
      detail.removeEventListener("toggle",whenOpen);
      detail.removeEventListener("mmg-print-store",loadRows);
      readings(detail,"Recorded dates",["Date","Known times (AEST)","Interactions","Timed records","Date only"],days.map(d=>[
        stamp(d.date)?.day || "Unavailable", timedRange(d), reading(d.interactions),
        reading(d.timed_events), reading(d.date_only_events)
      ]));
      readings(detail,"Recorded hours across these dates",["Hour (AEST)","Interactions","Timed records"],
        hours.filter(h=>h.events || h.interactions).map(h=>[hourRange(h.hour),reading(h.interactions),reading(h.events)]));
      readings(detail,"Recorded activity times · newest first",["Date and minute (AEST)","Activity records"],
        minutes.map(row=>{
          const dt=stamp(row.at);
          return [dt?.clock ? dt.day + ", " + dt.clock : "Time unavailable",reading(row.events)];
        }));
    }
    function whenOpen() { if (detail.open) loadRows(); }
    detail.addEventListener("toggle",whenOpen);
    detail.addEventListener("mmg-print-store",loadRows);
    return detail;
  }

  // The normal print flow opens the current report's details. Build deferred rows
  // synchronously before browser pagination; a queued toggle can arrive afterwards.
  window.addEventListener("beforeprint",()=>{
    const report=document.getElementById("report");
    if (!report || report.hidden) return;
    for (const detail of report.querySelectorAll(".store-breakdown")) {
      detail.dispatchEvent(new Event("mmg-print-store"));
    }
  });

  const timingMeasures = [
    ["shift", "Same shift", "before the next shift began"],
    ["calendar_day", "Same calendar day", "on the date of issue"]
  ];
  const usablePair = pair => pair && measured(pair.same) && measured(pair.eligible) && pair.same <= pair.eligible && pair.eligible > 0;
  const ratio = pair => reading(pair.same) + " of " + reading(pair.eligible);
  const percent = value => new Intl.NumberFormat("en-AU", {maximumFractionDigits:1, style:"percent"}).format(value);

  function timelinePlot(entries, mode, onSelect) {
    const chart = element("div","timing-visual");
    const axis = element("div","timing-axis");
    for (const tick of ["100%", "50%", "0%"]) axis.append(element("span","",tick));
    const grid = element("div","timing-grid");
    const plot = element("div","timing-plot");
    const svg = document.createElementNS("http://www.w3.org/2000/svg","svg");
    svg.setAttribute("viewBox","0 0 100 100");
    svg.setAttribute("preserveAspectRatio","none");
    const line = document.createElementNS(svg.namespaceURI,"path");
    line.setAttribute("vector-effect","non-scaling-stroke");
    const start=entries[0].day, end=entries.at(-1).day;
    const xOf = day => start === end ? 50 : (day-start)/(end-start)*100;
    const points = [];
    let last = null, path = "";
    entries.forEach(({day,row}, index)=>{
      const pair = row[mode];
      if (!usablePair(pair)) { last=null; return; }
      const x=xOf(day), y=100-100*pair.same/pair.eligible;
      // A gap in observations has no evidence of the intervening return rate.
      path += (last!==null && day-last===1 ? "L" : "M") + x + " " + y + " ";
      last=day;
      const point=element("i","timing-point");
      point.style.left=x+"%"; point.style.top=y+"%";
      points[index]=point;
      plot.append(point);
    });
    line.setAttribute("d",path);
    svg.append(line); plot.prepend(svg); grid.append(plot);
    const scale=element("div","timing-dates");
    for (const label of start===end ? [entries[0]] : [entries[0], entries.at(-1)]) {
      scale.append(element("span","",stamp(label.row.date).day));
    }
    if (start===end) scale.classList.add("single");
    chart.append(axis,grid,scale);
    chart.setAttribute("aria-hidden","true");
    grid.addEventListener("click",event=>{
      const box=plot.getBoundingClientRect();
      const near=start+(event.clientX-box.left)/box.width*(end-start);
      const nearest=entries.reduce((best,entry,i)=>Math.abs(entry.day-near)<Math.abs(entries[best].day-near)?i:best,0);
      onSelect(nearest);
    });
    const select = index => {
      for (const point of points) point?.classList.remove("is-selected");
      points[index]?.classList.add("is-selected");
    };
    return {chart, select};
  }

  function returnTiming(parent, patterns, personal, compact=false) {
    if (!patterns) return;
    const wrap=element("section","return-timing");
    const title=personal ? "When you returned gear" : "When the crew returned gear";
    wrap.setAttribute("aria-label",title);
    wrap.append(element("h3","",title));
    parent.append(wrap);
    if (!timingMeasures.some(([key])=>usablePair(patterns[key]))) {
      wrap.append(element("p","timing-caption",patterns.as_at ?
        "Return timing will appear when the records include a completed hire with both its issue and return dates." :
        "Dated issue and return records are unavailable for this shutdown."));
      return;
    }
    const controls=element("div","timing-measures");
    const buttons=new Map();
    const intro=personal ? "Completed hires on your card" : "Completed hires for this crew";
    const date=stamp(patterns.as_at);
    const asAt=date ? " · Transaction export "+date.day+(date.clock ? ", "+date.clock+" AEST" : "") : "";
    const scope=element("p","timing-caption",intro+asAt+".");
    wrap.append(scope,controls);
    let mode=usablePair(patterns.shift) ? "shift" : "calendar_day";
    for (const [key,label,qualifier] of timingMeasures) {
      const pair=patterns[key];
      const control=element(compact ? "div" : "button","timing-measure");
      if (!compact) {
        control.type="button";
        control.setAttribute("aria-pressed",String(key===mode));
        control.addEventListener("click",()=>{ if (mode!==key) { mode=key; draw(); } });
      }
      control.append(element("span","timing-label",label),
        element("strong","",usablePair(pair) ? ratio(pair) : "Awaiting records"),
        element("span","timing-description",usablePair(pair) ? "returned "+qualifier : key==="shift" ? "Issue and return times needed" : "Issue and return dates needed"));
      buttons.set(key,control);
      controls.append(control);
    }
    if (compact) return;
    controls.setAttribute("role","group");
    controls.setAttribute("aria-label","Choose a return timing measure");
    const data=(Array.isArray(patterns.by_issue_date) ? patterns.by_issue_date : [])
      .filter(row=>/^\d{4}-\d{2}-\d{2}$/.test(row?.date))
      .map(row=>({row,day:Date.parse(row.date+"T00:00:00Z")/86400000}))
      .filter(entry=>Number.isInteger(entry.day)).sort((a,b)=>a.day-b.day);
    const figure=element("figure","timing-trend");
    const definitions=element("p","timing-caption",
      "Shift changes are at 06:00 and 18:00 AEST. A return after midnight can still be in the same night shift. The shift figure uses hires with both times recorded.");
    wrap.append(figure,definitions);
    if (data.length) {
      const detail=element("details","timing-table store-breakdown");
      detail.append(element("summary","","See all issue dates"));
      readings(detail,"Paired returns by issue date",["Issue date","Same shift","Same calendar day"],
        data.map(({row})=>[stamp(row.date).day, ...timingMeasures.map(([key])=>usablePair(row[key]) ? ratio(row[key]) : "Unavailable")]));
      wrap.append(detail);
    }
    let activeDate=null;
    function draw() {
      for (const [key,button] of buttons) button.setAttribute("aria-pressed",String(key===mode));
      const caption=element("figcaption","","Returns by issue date");
      figure.replaceChildren(caption);
      const entries=data.filter(entry=>usablePair(entry.row[mode]));
      if (!entries.length) {
        figure.append(element("p","timing-empty","No issue dates with paired "+(mode==="shift"?"issue and return times":"issue and return dates")+" are available for this view."));
        return;
      }
      const field=element("label","timing-inspect","Issue date");
      const picker=element("select","timing-picker");
      entries.forEach(({row},i)=>{
        const option=element("option","",stamp(row.date).day);
        option.value=String(i);
        picker.append(option);
      });
      const index=entries.findIndex(entry=>entry.row.date===activeDate);
      const readout=element("p","timing-readout");
      readout.setAttribute("aria-live","polite");
      readout.setAttribute("aria-atomic","true");
      const chart=timelinePlot(entries,mode,show);
      function show(i) {
        const row=entries[i].row, pair=row[mode];
        activeDate=row.date;
        picker.value=String(i);
        chart.select(i);
        readout.replaceChildren();
        if (pair.eligible>=5) readout.append(element("strong","",percent(pair.same/pair.eligible)),document.createTextNode(" · "));
        readout.append(document.createTextNode(ratio(pair)+" completed hires returned "+timingMeasures.find(([key])=>key===mode)[2]+"."));
      }
      picker.addEventListener("change",()=>show(Number(picker.value)));
      field.append(picker);
      const foot=element("div","timing-footer");
      foot.append(field,readout);
      figure.append(chart.chart,foot);
      show(index<0 ? entries.length-1 : index);
    }
    draw();
  }

  function append(panel, report) {
    const personal = report.kind === "person";
    const s = report.store_activity;
    const area = element("section","store-pattern");
    const title = personal ? "When you used the tool store" : "When the crew used the tool store";
    area.setAttribute("aria-label",title);
    area.append(element("h3","store-pattern-heading",title));
    panel.append(area);
    if (!s || s.has_coverage === false) {
      area.append(element("p","store-caveat","A dated sales or tool transaction export is needed to show store activity."));
      return;
    }
    const days = Array.isArray(s.daily) ? s.daily.slice().sort((a,b)=>String(b.date).localeCompare(String(a.date))) : [];
    const hours = Array.isArray(s.hourly) ? s.hourly.filter(h=>Number.isInteger(h?.hour) && h.hour>=0 && h.hour<24).sort((a,b)=>a.hour-b.hour) : [];
    if (s.active_days===0 && s.undated_events===0 && s.timed_events===0) {
      area.append(element("p","store-caveat","No store activity is recorded in the available exports for this shutdown."));
      return;
    }
    const stats=element("dl","store-frequency");
    const interaction=element("div","store-frequency-main");
    const minuteLabel = personal ? "Minutes with activity" : "Worker check-ins by minute";
    interaction.append(element("dt","",minuteLabel),element("dd","",reading(s.interactions)));
    const active=element("div","store-frequency-main");
    active.append(element("dt","","Dates with activity"),element("dd","",reading(s.active_days)));
    stats.append(interaction,active,point("First record",s.first_at),point("Latest record",s.last_at));
    area.append(stats);
    const definition=element("p","store-definition", personal ?
      "Each minute containing one or more recorded issues, returns or consumable draws on your card counts once. These records do not measure site attendance." :
      "Each worker with recorded issues, returns or consumable draws in a minute counts once for that minute. These records do not measure site attendance.");
    if (count(s.interactions)>0) {
      if (hours.some(h=>measured(h.interactions))) area.append(clockChart(hours));
      else area.append(element("p","store-caveat","Hourly interaction counts are unavailable."));
    }
    const notes=[];
    const dateOnly=count(s.date_only_events), undated=count(s.undated_events), unattributed=count(s.unattributed_timed_events);
    if (dateOnly) notes.push(units(dateOnly,"record") + (dateOnly===1 ? " has a date only." : " have dates only."));
    if (undated) notes.push(units(undated,"record") + (undated===1 ? " has no recorded date." : " have no recorded date."));
    if (unattributed) notes.push(units(unattributed,"timed record") + (unattributed===1 ? " has no identified worker." : " have no identified worker."));
    if (dateOnly || undated || unattributed) notes.push("The hourly interaction counts use timed records with an identified worker.");
    // If either boundary has only a date, preserve any actual timed endpoints inside it.
    for (const [boundary, timed, label] of [[s.first_at,s.first_timed_at,"Earliest timed record"],[s.last_at,s.last_timed_at,"Latest timed record"]]) {
      const outer=stamp(boundary), inner=stamp(timed);
      if (outer && !outer.clock && inner?.clock) notes.push(label + " · " + inner.day + ", " + inner.clock + " AEST.");
    }
    if (notes.length) area.append(element("p","store-caveat",notes.join(" ")));
    const minutes=personal && Array.isArray(s.timed_minutes) ? s.timed_minutes : [];
    if (days.length || minutes.length || hours.some(h=>h.events || h.interactions)) {
      const detail=breakdown(days,hours,minutes);
      detail.append(definition);area.append(detail);
    } else area.append(definition);
  }
  window.MMGStoreStory=Object.freeze({append, returnTiming});
})();
