"use strict";

(() => {
  const dayMs = 86400000;
  const inserted = [];
  const cleanups = [];
  let ratingText = null;
  let observer = null;
  const motionTargets = [];
  let arrivalTimer = 0;

  function node(tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    return el;
  }

  function svg(tag, attrs) {
    const el = document.createElementNS("http://www.w3.org/2000/svg",tag);
    for (const [k,v] of Object.entries(attrs)) el.setAttribute(k,v);
    return el;
  }

  function count(value) { return Number.isSafeInteger(value) && value >= 0; }
  function assets(n) { return n.toLocaleString("en-AU") + (n === 1 ? " asset" : " assets"); }

  // SiteIQ stores local Queensland times without an offset. Use a fixed calendar
  // for plotting and date labels, so the viewer's phone timezone cannot shift a bucket.
  function stamp(value) {
    if (typeof value !== "string") return null;
    const match = /^(\d{4}-\d\d-\d\d)(?:T([01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d{1,6})?)?(Z|[+-]\d\d:\d\d)?)?$/.exec(value);
    if (!match) return null;
    const day = Date.parse(match[1]+"T00:00:00Z");
    if (!Number.isFinite(day) || new Date(day).toISOString().slice(0,10) !== match[1]) return null;
    if (value.length === 10) return day;
    const ms = Date.parse(match[3] ? value : value+"Z");
    return Number.isFinite(ms) ? ms+(match[3] ? 10*3600000 : 0) : null;

  }

  function displayStamp(value, clock = true) {
    const ms = stamp(value);
    if (ms === null) return "";
    const date = new Date(ms).toLocaleDateString("en-AU",{day:"numeric",month:"short",timeZone:"UTC"});
    return clock && value.length > 10 ? date+" · "+new Date(ms).toISOString().slice(11,16)+" AEST" : date;
  }

  function earnedProof(report, personal, tools) {
    const receipt = tools && report.handover?.latest_return;
    const receiptDate = receipt && displayStamp(receipt.returned_at,receipt.precision !== "date");
    const receiptLine = receiptDate && count(receipt.count) && receipt.count
      ? "Latest return · "+assets(receipt.count)+" · "+receiptDate : "";
    const timing = personal ? report.returns : report.return_rating;
    const same = timing?.same_shift, eligible = timing?.rating_eligible;
    const returned = personal ? timing?.returned : report.story?.find(c=>c.current)?.returned;
    const cohort = returned === eligible ? "completed hire" : "completed hire with recorded times";
    if (tools && count(eligible) && count(same) && same > 0 && same <= eligible) {
      const plural = cohort === "completed hire" ? "completed hires" : "timed hires";
      const subject = eligible === 1 ? (personal ? "Your " : "The ")+cohort :
        (same === eligible ? "All "+eligible : same+" of "+eligible)+" "+plural;
      return {title:subject+" came back in the same shift.",
        meta:receiptLine || "SiteIQ rental transactions · completed hires with recorded times"};
    }
    if (receiptLine) return {title:assets(receipt.count)+" returned",meta:"Latest recorded return · "+receiptDate};
    const activity = report.store_activity;
    if (activity?.has_coverage && displayStamp(activity.last_at)) {
      return {title:"Latest recorded store activity",meta:displayStamp(activity.last_at)};
    }
    if ((report.asat || report.coverage?.rental_asat) && report.hire_count === 0) {
      return {title:personal ? "Your card is clear" : "No gear currently on hire",meta:"At the rental stock snapshot"};
    }
    return null;
  }

  function workerFeature(report) {
    const rows = report.hires.flatMap(group=>(group.items || []).map(asset=>({group,asset})));
    if (!rows.length) return null;
    // Prioritise an identifiable, pictured asset. Only the scoped, signed media
    // renderer may attach a reference photograph to the highlighted tool.
    const weight = asset => (report.product_art?.[asset.item] ? 2 : 0) + (asset.mmg_barcode ? 1 : 0);
    rows.sort((a,b)=>weight(b.asset)-weight(a.asset) ||
      String(a.asset.date || "9999").localeCompare(String(b.asset.date || "9999")) ||
      String(a.group.name).localeCompare(String(b.group.name),"en-AU"));
    const {group,asset} = rows[0];
    const name = asset.name || group.name || "Equipment";
    const feature = node("section","sp-feature sp-gear");
    const art = window.QRHandover?.artwork(report,{item:asset.item,name});
    if (art) {
      art.classList.add("sp-product");
      art.querySelector("img")?.setAttribute("loading","eager");
      feature.append(art);
    }
    const copy = node("div","sp-gear-copy");
    copy.append(node("p","sp-kicker","On your card"),node("h2","sp-feature-title",name));
    const ref = asset.mmg_barcode || (!asset.mmg_owned && asset.item);
    if (ref || asset.mmg_owned) {
      const label = node("p","sp-asset-ref");
      label.append(node("span","sp-ref-label",asset.mmg_owned || asset.mmg_barcode ? "MMG asset reference " : "Asset "),
        node("strong","sp-ref-value",ref || "Not recorded"));
      copy.append(label);
      art?.querySelector("button")?.addEventListener("click",()=>{
        const stage=document.querySelector("#product-photo-dialog[open] .product-photo-stage");
        if (!stage) return;
        // This slot is also cleared by the original gallery on close or when
        // another asset opens, so its reference can never survive the selection.
        const plate=label.cloneNode(true);
        plate.classList.add("sp-photo-reference");
        if (ref && window.isSecureContext && navigator.clipboard?.writeText) {
          const copyButton=node("button","sp-copy-reference","Copy reference");
          copyButton.type="button";
          copyButton.addEventListener("click",async ()=>{
            try {await navigator.clipboard.writeText(ref); if (copyButton.isConnected) copyButton.textContent="Copied";}
            catch (_) {
              if (copyButton.isConnected) {
                const range=document.createRange();
                range.selectNodeContents(plate.querySelector(".sp-ref-value"));
                const selection=window.getSelection();
                selection?.removeAllRanges();selection?.addRange(range);
                copyButton.textContent="Reference selected";
              }
            }
          });
          plate.append(copyButton);
        }
        stage.append(plate);
      });
    }
    if (asset.date && displayStamp(asset.date)) {
      copy.append(node("p","sp-issue-date","Issued "+displayStamp(asset.date+(asset.time ? "T"+asset.time : ""))));
    }
    feature.append(copy);
    return feature;
  }

  function crewFeature(report) {
    const groups = (report.return_groups || []).filter(g=>Array.isArray(g.items) && g.items.length);
    if (!groups.length) return null;
    const destinations = new Map();
    for (const details of document.querySelectorAll("#current-holders > details")) {
      const name = details.querySelector("summary .summary-name")?.textContent;
      if (name && !details.classList.contains("holder-unconfirmed")) destinations.set(name, details);
    }
    function viewHolder(holder) {
      const details = destinations.get(holder);
      if (!details) return;
      const query = document.getElementById("gear-query");
      if (query?.value) {
        query.value = "";
        query.dispatchEvent(new Event("input", {bubbles:true}));
      }
      details.open = true;
      const heading = details.querySelector("summary");
      heading.classList.add("sp-crew-arrival");
      heading.focus({preventScroll:true});
      heading.scrollIntoView({block:"start", behavior:"instant"});
    }
    const total = groups.reduce((n,g)=>n+g.items.length,0);
    const feature = node("section","sp-feature sp-crew");
    const named = groups.filter(g=>g.holder).sort((a,b)=>b.items.length-a.items.length ||
      a.holder.localeCompare(b.holder,"en-AU"));
    feature.append(node("h2","sp-feature-title","Crew handover"));
    if (named.length > 2) feature.append(node("p","sp-kicker","Largest current gear holdings"));
    const list = node("ul","sp-holder-list");
    for (const g of (named.length ? named : groups).slice(0,2)) {
      const row = node("li","sp-holder");
      let content = row;
      if (destinations.has(g.holder)) {
        content = node("button","sp-holder-open");
        content.type = "button";
        content.setAttribute("aria-label","View gear held by "+g.holder);
        content.addEventListener("click",()=>viewHolder(g.holder));
        row.append(content);
      }
      content.append(node("span","sp-holder-name",g.holder || "Holder unconfirmed"),
        node("span","sp-holder-count",assets(g.items.length)));
      if (total === report.hire_count && total > 0) {
        row.style.setProperty("--sp-share",(100*g.items.length/total).toFixed(2)+"%");
        row.dataset.measured = "true";
      }
      list.append(row);
    }
    feature.append(list);
    if (destinations.size > 2) {
      const form = node("form","sp-crew-finder");
      const select = node("select","sp-crew-select");
      select.id = "sp-crew-select";
      select.setAttribute("aria-label","Choose a crew member");
      select.required = true;
      select.add(new Option("Choose worker",""));
      const names = Array.from(destinations.keys()).sort((a,b)=>a.localeCompare(b,"en-AU",{sensitivity:"base"}));
      for (const holder of names) select.add(new Option(holder,holder));
      const submit = node("button","sp-crew-go","View gear");
      submit.type = "submit";
      form.addEventListener("submit", event=>{
        event.preventDefault();
        viewHolder(select.value);
      });
      form.append(select,submit);
      feature.append(form);
    }
    return feature;
  }

  function handback(report, personal, plan) {
    if (!plan || !count(report.hire_count) || !report.hire_count) return null;
    const policy = report.return_instruction;
    if (!policy || policy.timezone !== "AEST") return null;
    const clock = /^(?:[01]\d|2[0-3]):[0-5]\d$/;
    const day = stamp(policy.day_shift_date), night = stamp(policy.night_shift_date), finish = stamp(policy.night_finish_date);
    if (day === null || night === null || finish === null || finish-night !== dayMs ||
        !clock.test(policy.day_store_finish) || !clock.test(policy.night_store_finish)) return null;
    const dates = {day:{label:"Day",at:day,clock:policy.day_store_finish},
      night:{label:"Night",at:finish,clock:policy.night_store_finish}};
    const assignment = personal && report.shift_evidence;
    const shift = assignment?.shift;
    const confirmed = assignment?.source === "roster" && ["day","night"].includes(shift) &&
      assignment.shift_date === policy[shift+"_shift_date"];
    const format = (d,full)=>new Date(d.at).toLocaleDateString("en-AU",{
      weekday:"short",...(full ? {day:"numeric",month:"short"} : {}),timeZone:"UTC"
    }).replace(",","")+" "+d.clock;
    const details = node("details",confirmed ? "sp-handback sp-confirmed" : "sp-handback");
    const nightStart=new Date(night).toLocaleDateString("en-AU",{weekday:"short",timeZone:"UTC"});
    const summary = node("summary","",confirmed ? "Your final "+(shift === "night" ? nightStart+" night" : "day")+" shift" : "Final handback · AEST");
    summary.append(node("span","sp-handback-times",confirmed ? "Return by "+format(dates[shift],true)+" AEST" :
      "Day "+format(dates.day,false)+" · "+nightStart+" night ends "+format(dates.night,false)));
    details.append(summary,node("p","",plan.departure));
    details.append(node("p","",(confirmed ? plan.shifts[shift === "day" ? 0 : 1] : plan.shifts.join(". "))+"."));
    if (plan.collection) details.append(node("p","",plan.collection));
    return details;
  }

  function fullDays(report, chapter, coverage) {
    const activity = chapter?.activity || report.activity;
    const pull = stamp(coverage.transactions_asat);
    if (pull === null || !Array.isArray(activity)) return [];
    const periods = coverage.transaction_periods || [{start:coverage.period_start,end:coverage.period_end}];
    const windows = periods.map(p=>[stamp(p.start),stamp(p.end)])
      .filter(([a,b])=>a !== null && b !== null && b >= a)
      .sort((a,b)=>a[0]-b[0]);
    const merged = [];
    for (const [a,b] of windows) {
      const end = Math.min(b+1000,pull);
      const prev = merged.at(-1);
      if (prev && a <= prev[1]) prev[1] = Math.max(prev[1],end);
      else merged.push([a,end]);
    }
    const byDay = new Map(activity.map(d=>[d.date,d]));
    // Keep a contiguous run within one reporting interval: joining distant
    // shutdown dates across a gap would imply movement we did not observe.
    for (const [start,end] of merged.reverse()) {
      const first = Math.ceil(start/dayMs)*dayMs, last = Math.floor(end/dayMs)*dayMs-dayMs;
      if (last-first < dayMs) continue;
      const points = [];
      for (let t=Math.max(first,last-6*dayMs);t<=last;t+=dayMs) {
        const day = new Date(t).toISOString().slice(0,10);
        const value = byDay.get(day) || {issued:0,returned:0};
        if (!count(value.issued) || !count(value.returned)) {points.length=0;continue;}
        points.push({label:displayStamp(day),issued:value.issued,returned:value.returned});
      }
      if (points.length >= 2) return points;
    }
    return [];
  }

  function traceData(report, personal) {
    const current = report.story?.find(p=>p.current);
    const coverage = current?.coverage || report.coverage || {};
    if (!coverage.transactions_asat) return null;
    if (!personal) {
      const shift = report.handover?.shift;
      const from = stamp(shift?.start), to = stamp(shift?.end);
      const hours = shift?.hourly;
      if (from !== null && to !== null && to-from === dayMs/2 && Array.isArray(hours) && hours.length === 12 &&
          hours.every((h,i)=>stamp(h.start)===from+i*3600000 && count(h.issued) && count(h.returned)) &&
          hours.some(h=>h.issued || h.returned)) {
        return {title:"Crew gear by hour",sub:shift.name+" shift · "+displayStamp(shift.start)+" to "+displayStamp(shift.end),
          points:hours.map(h=>({label:new Date(stamp(h.start)).toISOString().slice(11,16),issued:h.issued,returned:h.returned})),
          source:"SiteIQ rental transactions · hourly records"};
      }
    }
    const points = fullDays(report,current,coverage);
    return points.length >= 2 ? {title:personal ? "Your gear by day" : "Crew gear by day",
      sub:"Issues and returns on fully covered dates",points,source:"SiteIQ rental transactions · calendar days in AEST"} : null;
  }

  // Interpolate only between consecutive recorded buckets. Harmonic tangents
  // round changes in direction without adding peaks above either measurement.
  function glassPath(coords) {
    const slopes = coords.slice(1).map((p,i)=>p[1]-coords[i][1]);
    const tangents = coords.map((_,i)=>{
      if (!i) return slopes[0];
      if (i === slopes.length) return slopes[i-1];
      const a=slopes[i-1], b=slopes[i];
      return a*b <= 0 ? 0 : 2*a*b/(a+b);
    });
    const lengths=[0];
    let path="M"+coords[0].join(" ");
    for (let i=1;i<coords.length;i++) {
      const [x0,y0]=coords[i-1], [x1,y1]=coords[i], dx=x1-x0;
      const ay=y0+tangents[i-1]/3, by=y1-tangents[i]/3;
      path+=" C"+(x0+dx/3).toFixed(2)+" "+ay.toFixed(2)+" "+(x1-dx/3).toFixed(2)+" "+by.toFixed(2)+" "+x1.toFixed(2)+" "+y1.toFixed(2);
      let distance=0, previousY=y0;
      for (let step=1;step<=8;step++) {
        const t=step/8, u=1-t, y=u**3*y0+3*u*u*t*ay+3*u*t*t*by+t**3*y1;
        distance+=Math.hypot(dx/8,y-previousY);
        previousY=y;
      }
      lengths.push(lengths[i-1]+distance);
    }
    return {path,positions:lengths.map(v=>v/lengths.at(-1))};
  }

  function trend(report, personal) {
    const data = traceData(report,personal);
    if (!data || !data.points.some(p=>p.issued || p.returned)) return null;
    const {points} = data;
    const fig = node("figure","sp-trace");
    fig.id="sp-gear-activity";fig.tabIndex=-1;fig.setAttribute("aria-label",data.title);
    const head = node("figcaption","sp-trace-head");
    head.append(node("h2","sp-feature-title",data.title),node("p","sp-trace-sub",data.sub));
    const legend = node("div","sp-trace-legend");
    const svgChart = svg("svg",{viewBox:"0 0 480 88",class:"sp-trace-chart","aria-hidden":"true",focusable:"false"});
    const max = Math.max(...points.flatMap(p=>[p.issued,p.returned]));
    const left=15, width=450, baseline=77, height=62;
    for (const level of [0,.5,1]) {
      svgChart.append(svg("path",{d:"M"+left+" "+(baseline-level*height)+"h"+width,class:"sp-grid",stroke:"currentColor","stroke-opacity":".14",fill:"none"}));
    }
    for (const [series,label,light,dark] of [["issued","Issued","#ff904f","#ae410d"],["returned","Returned","#77e2cb","#156f67"]]) {
      const key = node("span","sp-legend-key",label);
      key.dataset.series=series;legend.append(key);
      const coords = points.map((p,i)=>[left+width*i/(points.length-1),baseline-height*p[series]/max]);
      const {path,positions}=glassPath(coords);
      const group = svg("g",{class:"sp-series sp-"+series,fill:"none","stroke-linecap":"round","stroke-linejoin":"round"});
      for (const [cls,color,weight,dy] of [["sp-tube-shadow","#05090b",6.4,1.7],["sp-tube-base",dark,6,0],["sp-tube-core",light,3.5,-.65],["sp-tube-glint","#fff",1,-1.55]]) {
        group.append(svg("path",{d:path,class:cls,pathLength:1,stroke:color,"stroke-width":weight,
          "stroke-opacity":cls==="sp-tube-glint" ? .7 : 1,transform:"translate(0 "+dy+")"}));
      }
      coords.forEach(([x,y],i)=>{
        const dot=svg("circle",{class:"sp-point",cx:x,cy:y,r:2.9,fill:light,stroke:dark,"stroke-width":1.2});
        dot.style.setProperty("--sp-point-position",positions[i].toFixed(4));
        group.append(dot);
      });
      svgChart.append(group);
    }
    const axis=node("div","sp-trace-axis");
    axis.append(node("span","",points[0].label),node("span","","Scale 0–"+max+" movements"),node("span","",points.at(-1).label));
    const rows=node("details","sp-trace-values");
    rows.append(node("summary","","View recorded counts"));
    const table=node("table","paper");
    const cols=table.createTHead().insertRow();
    for (const label of [data.title.endsWith("hour") ? "Hour (AEST)" : "Date","Issued","Returned"]) {
      const th=node("th","",label);th.scope="col";cols.append(th);
    }
    const body=table.createTBody();
    for (const p of points) {
      const row=body.insertRow(), key=node("th","",p.label); key.scope="row";row.append(key);
      row.insertCell().textContent=p.issued; row.insertCell().textContent=p.returned;
    }
    rows.append(table);
    fig.append(head,legend,svgChart,axis,node("p","sp-source",data.source),rows);
    const cleanup=window.MMGStoryPlayback?.attach(fig,svgChart,points,{left,width,baseline,height,max});
    if (typeof cleanup === "function") cleanups.push(cleanup);
    return fig;
  }

  function revealWhenVisible(el, cls) {
    if (!el || !("IntersectionObserver" in window) || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    if (!observer) {
      observer=new IntersectionObserver(entries=>{
        for (const {target,isIntersecting} of entries) {
          if (!isIntersecting || !target.isConnected || !target.dataset.spReveal) continue;
          target.classList.remove("sp-motion-pending");
          target.classList.add(target.dataset.spReveal);
          observer?.unobserve(target);
        }
      }, {threshold:0.08});
    }
    el.dataset.spReveal=cls;
    el.classList.add("sp-motion-pending");
    motionTargets.push(el);
    observer.observe(el);
  }

  function reset() {
    for (const cleanup of cleanups.splice(0)) cleanup();
    observer?.disconnect();observer=null;
    for (const el of motionTargets.splice(0)) {
      el.classList.remove("sp-motion-pending",el.dataset.spReveal);
      delete el.dataset.spReveal;
    }
    document.querySelector("#product-photo-dialog .sp-photo-reference")?.remove();
    clearTimeout(arrivalTimer);
    document.getElementById("current-gear")?.classList.remove("sp-arrived");
    for (const el of inserted.splice(0)) el.remove();
    if (ratingText) {
      ratingText.node.textContent=ratingText.text;
      ratingText=null;
    }
  }

  function mount(report, {personal,stars,tools,earned,returnPlan} = {}) {
    reset();
    if (!document.documentElement.classList.contains("qr-story-preview") ||
        !report || !Array.isArray(report.hires) || (personal ? report.kind !== "person" : report.kind !== "company")) return;
    const header=document.querySelector("#report .report-head"), gear=document.getElementById("current-gear");
    if (!header || !gear) return;
    const rating=document.getElementById("name-rating");
    if (rating && typeof stars==="function" && !earned && !rating.querySelector("svg")) {
      const outlines=stars(0,"sp-building");
      rating.prepend(outlines);inserted.push(outlines);
      const text=rating.querySelector(".rating-status");
      const n=(personal ? report.returns : report.return_rating)?.rating_eligible;
      if (text) {
        ratingText={node:text,text:text.textContent};
        text.textContent=tools && count(n) && n<5 ? n+" of 5 completed hires towards a rating" : "Same-shift rating awaiting timed returns";
      }
    }
    rating?.querySelectorAll(".rating-face").forEach((face,i)=>face.style.setProperty("--sp-star-step",i));
    revealWhenVisible(rating,"sp-star-reveal");
    const feature=personal ? workerFeature(report) : crewFeature(report);
    if (feature) {
      const gearLabel = count(report.hire_count) && report.hire_count > 1 ? "View all "+assets(report.hire_count) : "View asset details";
      const next=node("a","sp-anchor",personal ? gearLabel : "Open crew return list");
      next.href="#current-gear";
      next.addEventListener("click",()=>{
        gear.classList.add("sp-arrived");
        clearTimeout(arrivalTimer);
        arrivalTimer=setTimeout(()=>gear.classList.remove("sp-arrived"),1250);
      });
      feature.append(next);
      const finalShift=handback(report,personal,returnPlan);
      if (finalShift) feature.append(finalShift);
      header.append(feature);inserted.push(feature);
      revealWhenVisible(feature,"sp-feature-lit");
    }
    const proof=earnedProof(report,personal,tools);
    const copy=header.querySelector(".hero-copy");
    if (proof && copy) {
      const line=node("div","sp-proof"),mark=node("span","sp-proof-mark","✓"), text=node("div","sp-proof-copy");
      mark.setAttribute("aria-hidden","true");
      text.append(node("strong","sp-proof-title",proof.title),node("span","sp-proof-meta",proof.meta));
      line.append(mark,text);copy.append(line);inserted.push(line);
    }
    const chart=trend(report,personal);
    if (chart) {
      gear.after(chart);inserted.push(chart);
      revealWhenVisible(chart,"sp-animating");
      const shortcut=node("a","sp-activity-link","Store activity");
      shortcut.href="#sp-gear-activity";
      (copy?.querySelector(".sp-proof-copy") || copy || header).append(shortcut);
      inserted.push(shortcut);
    }
  }

  window.MMGStoryPreview=Object.freeze({mount,reset});
})();
