"use strict";
(() => {
  const $ = id => document.getElementById(id);
  if (document.body.dataset.setup === "1") {
    $("refresh").addEventListener("click",() => location.reload());
    return;
  }
  const personal = document.body.dataset.scope === "personal";
  const form = $("lookup-form");
  const identity = $("identity");
  const dialog = $("send-dialog");
  const number = new Intl.NumberFormat("en-AU", {maximumFractionDigits: 2});
  const months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
  let selection = "";
  let transaction = null;
  const pdfRequests = new Map();
  const pdfFiles = new Map();
  const motionVisibility = "IntersectionObserver" in window ? new IntersectionObserver(entries => {
    for (const entry of entries) entry.target.classList.toggle("report-in-view",entry.isIntersecting);
  }) : null;
  let holderRatingId=0;
  let handbackTimer = 0, handbackPhase;
  let dialogDocument = "report";
  let snapshot = null;
  let revision = "", subjectBinding = "", pendingRevision = "";
  let updateTimer = 0, lastCheck = 0, failures = 0, updateRequest = null, updatesChannel = null;
  let defaultDisclosure = new WeakMap();
  let restoring = false;
  let media = null;
  let scanTimer = 0;
  let scanGeneration = 0;
  let dialogGeneration = 0;
  let decoderRequest;
  let sectionLinks=[], pinnedSection=null;
  let sectionFrame=0;
  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }
  const finite = value => typeof value === "number" && Number.isFinite(value);
  const fmt = value => finite(value) ? number.format(value) : "—";
  function when(value, time = "") {
    if (!value) return "";
    // These are SiteIQ project-local dates. Do not convert them to the phone's timezone.
    const s = String(value);
    const date = s.match(/^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}:\d{2}))?/);
    if (!date) return s;
    const clock = date[4] || String(time || "").slice(0, 5);
    return [Number(date[3]), months[Number(date[2]) - 1], date[1]].join(" ") + (clock ? ", " + clock : "");
  }
  function status(text = "", error = false, state = "") {
    const message = $("message");
    const host = $("lookup").hidden ? $("report-feedback") : $("lookup-feedback");
    if (message.parentElement !== host) {
      message.textContent = "";
      host.append(message);
    }
    message.classList.toggle("error", error);
    message.dataset.state = state;
    message.textContent = text;
  }
  function buttonIcon(id, path) {
    const btn = $(id);
    if (!btn) return;
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const shape = document.createElementNS(svg.namespaceURI, "path");
    for (const [key, value] of Object.entries({viewBox:"0 0 16 16", fill:"none", stroke:"currentColor", "stroke-width":"1.8", "stroke-linecap":"round", "stroke-linejoin":"round", "aria-hidden":"true"})) svg.setAttribute(key,value);
    shape.setAttribute("d",path);
    svg.append(shape); btn.prepend(svg);
  }
  // MyGear HQ's 16-unit print, download and navigation glyphs.
  const icons = {
    print:"M5 5V2h6v3M4 12H2V6h12v6h-2M4 9h8v5H4zM11.5 7h.01",
    save:"M8 1.5v9M4.5 7L8 10.5 11.5 7M2.5 12.5v2h11v-2",
    reset:"M13.5 8H3M7 4L3 8l4 4",
    "close-dialog":"M3.8 3.8l8.4 8.4M12.2 3.8l-8.4 8.4",
    share:"M8 10V2M5.2 4.8 8 2l2.8 2.8M4.5 6.6H2.5v7.5h11V6.6h-2",
    email:"M1.5 3.5h13v9h-13zM2 4l6 4.6L14 4",
    camera:"M1.5 5h3l1.3-2h4.4l1.3 2h3v8.2h-13zM10.5 8.8a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0"
  };
  for (const [id,path] of Object.entries(icons)) buttonIcon(id,path);
  // Use an absolute deadline so a backgrounded or suspended tab still expires.
  const idleDialog = $("idle-dialog");
  const minute = 60_000;
  let expiresAt = 0;
  let idleTimer = 0;
  let printing = false;
  function syncDeadline() {
    clearTimeout(idleTimer);
    if (!expiresAt || printing) return;
    const left = expiresAt - Date.now();
    if (left <= 0) {
      endLookup("Screen cleared after 5 minutes without activity.");
    } else if (left <= minute) {
      if (!document.hidden && !idleDialog.open) idleDialog.showModal();
      idleTimer = setTimeout(syncDeadline, left);
    } else {
      idleTimer = setTimeout(syncDeadline, left - minute);
    }
  }
  function renewDeadline() {
    expiresAt = Date.now() + 5 * minute;
    $("clear-entry").hidden = false;
    syncDeadline();
  }
  function activity(event) {
    if (!expiresAt || printing || document.hidden || restoring) return;
    if (Date.now() >= expiresAt) {
      syncDeadline();
      if (event.cancelable) event.preventDefault();
      event.stopImmediatePropagation();
    } else if (!idleDialog.open) {
      renewDeadline();
    }
  }
  for (const type of ["pointerdown", "keydown", "input", "click", "wheel", "touchmove"]) {
    document.addEventListener(type, activity, {capture:true, passive:false});
  }
  function changedIdentity() {
    delete form.dataset.scan;
    identity.removeAttribute("aria-invalid");
    if (!form.hasAttribute("aria-busy")) {
      if (!personal) form.querySelector("[type=submit]").disabled = !identity.value;
      status();
    }
    if (identity.value) renewDeadline();
  }
  identity.addEventListener("input", changedIdentity);
  identity.addEventListener("change", changedIdentity);
  $("keep-open").addEventListener("click", () => {
    if (Date.now() >= expiresAt) {syncDeadline(); return;}
    idleDialog.close();
    renewDeadline();
  });
  idleDialog.addEventListener("cancel", event => {
    event.preventDefault();
    endLookup("Screen cleared.");
  });
  function endLookup(message = "") {
    stopUpdates();
    clearTimeout(idleTimer);
    expiresAt = 0;
    printing = false;
    if (idleDialog.open) idleDialog.close();
    sectionLinks=[]; pinnedSection=null;
    if (transaction) transaction.abort();
    transaction = null;
    selection = ""; pdfRequests.clear(); pdfFiles.clear(); snapshot = null;
    document.body.classList.remove("printing-onhire");
    $("onhire-print")?.remove();
    dialogGeneration++;
    if (dialog.open) dialog.close();
    $("send-status").textContent = "";
    $("email-draft").removeAttribute("href");
    $("dialog-save").disabled = true;
    $("native-share").hidden = true;
    $("email-draft").hidden = true;
    stopCamera();
    $("report").hidden = true;
    $("report-body").replaceChildren();
    $("section-nav").replaceChildren();
    $("trail-current").textContent = "Lookup";
    clearIdentity();
    $("hero-count").textContent = "";
    $("hero-label").textContent = personal ? "Assets on hire to you" : "Assets on hire now";
    $("report-subtitle").textContent = "";
    $("pull").textContent = "SiteIQ pull time available with the report.";
    $("lookup").hidden = false;
    identity.value = "";
    identity.removeAttribute("aria-invalid");
    delete form.dataset.scan;
    $("clear-entry").hidden = true;
    form.querySelector("[type=submit]").disabled = !personal;
    form.removeAttribute("aria-busy");
    if (location.hash) history.replaceState(null, "", location.pathname + location.search);
    status(message);
    if (message && !document.hidden) {
      $("lookup-title").focus({preventScroll:true});
      window.scrollTo(0, 0);
    }
  }
  for (const id of ["reset","finish-report","clear-entry","finish-idle"]) {
    $(id).addEventListener("click", () => endLookup("Screen cleared."));
  }
  // Section navigation does not put report sections in the browser Back list.
  document.addEventListener("click", event => {
    if (event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest('a[href^="#"]');
    const target = link && $(link.hash.slice(1));
    if (target) {
      event.preventDefault();
      history.replaceState(null, "", link.hash);
      if (target.closest("#story-drawer")) $("story-drawer").open=true;
      target.focus({preventScroll:true});
      target.scrollIntoView({block:"start",behavior:"instant"});
      const selected=sectionLinks.find(entry=>entry.section===target);
      pinnedSection=selected ? {entry:selected,scrollY:window.scrollY} : null;
      if (!sectionFrame && !$("report").hidden) sectionFrame=requestAnimationFrame(syncSection);
    }
  });
  async function json(response) {
    let data;
    try { data = await response.json(); } catch (_) { /* A session may have expired. */ }
    if (!response.ok || !data) {
      const error = new Error(data?.error || "The report could not be opened. Scan the access QR again or try another network connection.");
      error.status = response.status;
      error.code = data?.code;
      throw error;
    }
    return data;
  }
  const requestOptions = () => ({credentials:"same-origin", cache:"no-store", referrerPolicy:"no-referrer"});
  async function companies() {
    $("retry-companies").hidden = true;
    try {
      const data = await json(await fetch("companies",requestOptions()));
      if (!Array.isArray(data.companies)) throw new Error("The company list could not be read.");
      identity.replaceChildren(new Option("Choose a company",""));
      for (const row of data.companies) identity.add(new Option(row.name, row.id));
      identity.disabled = !data.companies.length;
      form.querySelector("[type=submit]").disabled = !identity.value;
      status(identity.disabled ? "There are no companies in the available MMG exports." : "");
    } catch (err) {
      identity.replaceChildren(new Option("Company list unavailable",""));
      identity.disabled = true;
      form.querySelector("[type=submit]").disabled = true;
      $("retry-companies").hidden = false;
      status(err.message, true);
    }
  }
  function endpoint(pdfFile, documentType = "report") {
    const path = pdfFile ? (documentType === "returns" ? "returns.pdf" : "report.pdf") : "report";
    const headers={"X-QR-Refresh":"1"};
    if (subjectBinding) headers["X-QR-Subject"]=subjectBinding;
    if (pdfFile && revision) headers["X-QR-Publication"]=revision;
    const options = {...requestOptions(), headers, signal:transaction.signal};
    if (personal) {
      options.method = "POST";
      Object.assign(headers,{"Content-Type":"application/json", "X-Portal":"1"});
      options.body = JSON.stringify({barcode:selection});
      return [path,options];
    }
    if (documentType === "returns" && snapshot?.return_list_revision) {
      headers["If-Match"] = '"' + snapshot.return_list_revision + '"';
    }
    return [path + "?" + new URLSearchParams({company:selection}),options];
  }
  function section(parent, heading, note, full = false) {
    const panel = el("section",full ? "panel readout full" : "panel readout");
    panel.append(el("h2","",heading));
    if (note) panel.append(el("p","note",note));
    parent.append(panel);
    return panel;
  }
  function factList(pairs) {
    const list = el("ul","data-list");
    for (const [title,value,role] of pairs) {
      const row = el("li");
      const metric = el("span","metric",value);
      if (role && value !== "Unavailable" && value !== "—") metric.dataset.stockRole = role;
      row.append(el("span","label",title),metric);
      list.append(row);
    }
    return list;
  }
  function stats(parent, pairs) {
    const group = el("div","stats kpis");
    for (const [title,value,role] of pairs) {
      const card = el("div","stat kpi ro");
      const total=el("strong","stat-value kv",value==="Unavailable" ? value : fmt(value));
      if (role && finite(value)) total.dataset.stockRole = role;
      if (finite(value) && value>=0 && value<=Number.MAX_SAFE_INTEGER) total.dataset.countTo=String(value);
      card.append(total,el("span","stat-label kl",title));
      group.append(card);
    }
    parent.append(group);
  }
  function table(parent, headings, rows, numeric = []) {
    const wrap = el("div","table-wrap table-scroll");
    const tbl = el("table","paper");
    const thRow = tbl.createTHead().insertRow();
    for (const [i,title] of headings.entries()) {
      const th = el("th",numeric.includes(i) ? "num" : "",title);
      th.scope = "col"; thRow.append(th);
    }
    const body = tbl.createTBody();
    for (const row of rows) {
      const tr = body.insertRow();
      for (const [i,val] of row.entries()) tr.append(el("td",numeric.includes(i) ? "num" : "",val));
    }
    wrap.append(tbl); parent.append(wrap);
    return tbl;
  }
  function group(name, count) {
    const d = el("details","tool-group readout-group");
    const header = el("summary");
    header.append(el("span","summary-name",name));
    if (count !== null) header.append(el("span","badge",fmt(count)));
    d.append(header); return d;
  }
  function rentalSnapshot(r) {
    const stamp = r.asat || r.coverage?.rental_asat;
    return stamp ? "Rental stock snapshot · " + when(stamp) + " AEST" : "Rental stock snapshot time unavailable";
  }
  function finalReturnPlan(r,compact=false) {
    const policy=r?.return_instruction;
    if (!policy) return null;
    const day=value=>{
      if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return "";
      const date=new Date(value+"T12:00:00Z");
      return Number.isNaN(date.getTime()) || date.toISOString().slice(0,10)!==value ? "" : date.toLocaleDateString("en-AU",
        {weekday:compact ? "short" : "long",month:"short",day:"numeric",timeZone:"UTC"}).replace(",","");
    };
    const start=day(policy.day_shift_date),night=day(policy.night_shift_date),finish=day(policy.night_finish_date);
    if (!start || !night || !finish) return null;
    const clock = value => /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(value) && policy.timezone
      ? ", "+value+(compact ? "" : " "+policy.timezone) : "";
    const collectionDate=policy.late_return_collection_date;
    const collection=collectionDate===policy.night_finish_date && day(collectionDate)
      ? "On "+day(collectionDate)+", the day crew will collect late returns while demobilising. The shift deadlines still apply." : "";
    return {
      heading:"Final shift returns"+(policy.timezone ? " · "+policy.timezone : ""),
      departure:personal ? "Return all hire gear by the end of your final shift, or before you leave site if you leave early. Your company must check it is back." :
        "Each worker must return all hire gear by the end of their final shift, or before they leave site if they leave early. Your company must check it is back.",
      shifts:["Day shift ends "+start+clock(policy.day_store_finish),night+" night shift ends "+finish+clock(policy.night_store_finish)],
      collection,
      clear:r.hire_count===0 && (r.asat || r.coverage?.rental_asat)
        ? "The rental snapshot shows no outstanding gear. Check any gear issued since that snapshot." : ""
    };
  }
  function finalReturnMessage(r) {
    const plan=finalReturnPlan(r);
    return plan ? [plan.departure,...plan.shifts,plan.collection,plan.clear].filter(Boolean) : [];
  }
  function finalReturnNotice(panel,r) {
    const plan=finalReturnPlan(r,true);
    if (!plan) return;
    const note=el("aside","final-return-note final-return-window");
    note.setAttribute("aria-label","Final shift returns");
    note.append(el("strong","final-return-rule",plan.heading));
    const shifts=el("div","return-window-shifts");
    for (const line of plan.shifts) shifts.append(el("span","",line));
    note.append(shifts);
    if (plan.collection) {
      const details=el("details","return-site-instructions");
      details.append(el("summary","",personal ? "Return all gear before leaving site" : "Check all gear before each worker leaves site"),
        el("p","",plan.departure),el("p","",plan.collection));
      note.append(details);
    } else note.append(el("p","",plan.departure));
    if (plan.clear) note.append(el("p","",plan.clear));
    const list=panel.querySelector(".gear-list");
    if (list) list.before(note);
    else panel.append(note);
  }
  function updateHandback() {
    clearTimeout(handbackTimer);
    const policy = snapshot?.return_instruction;
    const helper = window.MMGFinalHandback;
    const panel = $("current-gear");
    if (!policy || !helper || !panel || $("report").hidden || document.hidden) return;
    const now = Date.now();
    const state = helper.state(policy, snapshot.coverage?.rental_asat || snapshot.asat, now);
    const next = helper.nextChange(policy, now);
    if (next > now) handbackTimer = setTimeout(updateHandback, Math.min(next - now + 1, 86400000));
    const phase = state?.phase || null;
    if (phase === handbackPhase) return;
    if (handbackPhase !== undefined) {
      pdfFiles.clear(); pdfRequests.clear();
      if (dialog.open) {
        dialog.close();
        status("The shift has changed. Open Email or Share again for the latest return instructions.");
      }
    }
    handbackPhase = phase;
    panel.querySelector(".handback-summary")?.remove();
    if (state?.stale) {
      const source = state.snapshotLabel ? "Last rental list "+state.snapshotLabel+"." : "Rental stock time unavailable.";
      panel.querySelector(".final-return-rule")?.after(el("p","handback-summary",source+" Confirm the current balance with the tool store."));
    }
  }
  function issueKey(asset) {
    return asset.date ? "0 " + asset.date + " " + (asset.time || "24:00") : "1";
  }
  function issueStamp(asset) {
    return asset.date ? when(asset.date,asset.time)+(asset.time ? "" : " · time unavailable") : "Issue date unavailable";
  }
  function heldBeyondDay(r,asset) {
    return window.MMGFinalHandback?.heldOver24Hours?.(r.coverage?.rental_asat || r.asat,asset.date,asset.time,asset.held_over_24h) === true;
  }
  function flagHeldGear(frame,label,count) {
    if (!count) return;
    frame.classList.add("qr-hold-frame");
    const note=el("small","qr-hold-note",units(count,"asset")+" held over 24 hours");
    note.title="At the rental stock snapshot";
    label.append(note);
    if (motionVisibility) motionVisibility.observe(frame);
    else frame.classList.add("report-in-view");
    return note;
  }
  function orderedHoldings(r) {
    const hires = r.hires.map(tool => ({...tool, items:[...tool.items].sort((a,b) =>
      issueKey(a).localeCompare(issueKey(b)) || String(a.item).localeCompare(String(b.item)))}));
    hires.sort((a,b) => issueKey(a.items[0] || {}).localeCompare(issueKey(b.items[0] || {})) || a.name.localeCompare(b.name));
    return {...r, hires};
  }
  function gearTable(parent,tool,r,byHolder=false,holderProduct=false) {
    // A description may span several variants. A single group reference is safe only
    // when every asset in the group maps to the very same published image.
    const media=tool.items.map(asset=>r.product_art?.[asset.item]);
    const sharedPhoto=!byHolder && media[0] && media.every(url=>url===media[0]);
    if (sharedPhoto) {
      const ref=window.QRHandover.artwork(r,{item:tool.items[0].item,name:tool.items[0].name || tool.name});
      if (ref) {
        const head = el("div","holding-heading-with-photo");
        const heading = parent.querySelector("h3");
        heading.replaceWith(head);
        head.append(ref,heading);
      }
    }
    const headings=["Asset number","Issued (AEST)"];
    if (byHolder) headings.unshift("Equipment");
    else if (!personal && !holderProduct) headings.push("Held by");
    headings.push("Item query");
    const rows=tool.items.map(asset => {
      const row=[asset.item || "Number unavailable",issueStamp(asset)];
      if (byHolder) row.unshift(asset.name || "Equipment");
      else if (!personal && !holderProduct) row.push(asset.holder || "Individual holder unconfirmed");
      return [...row,""];
    });
    const tbl=table(parent,headings,rows);
    tbl.classList.add("holding-assets");
    tbl.tHead.rows[0].lastElementChild.classList.add("screen-only");
    for (const [index,asset] of tool.items.entries()) {
      const row=tbl.tBodies[0].rows[index];
      const numbers=window.QRHandover.assetNumbers(asset);
      if (numbers) {
        const assetCell=row.cells[byHolder ? 1 : 0];
        assetCell.classList.add("has-mmg-barcode");
        assetCell.replaceChildren(numbers);
      }
      const issued=row.cells[byHolder ? 2 : 1];
      if (!asset.date) issued.classList.add("issue-undated");
      const measured=validCount(asset.on_hire_days) && Boolean(asset.hire_age_label);
      const age=el("span","holding-age",measured ? asset.hire_age_label+" on hire" : "Age unavailable");
      if (measured && ["recent","extended","long"].includes(asset.hire_age_band)) age.dataset.band=asset.hire_age_band;
      if (heldBeyondDay(r,asset)) {
        row.classList.add("qr-hold-item");
        age.textContent=measured && asset.on_hire_days>1 ? age.textContent+" · over 24h" : "Held over 24 hours";
        age.title="At the rental stock snapshot";
      }
      issued.append(age);
      if (!sharedPhoto && media[index]) {
        const ref=window.QRHandover.artwork(r,{item:asset.item,name:asset.name || tool.name});
        if (ref) {
          ref.classList.add("holder-item-photo");
          const equipment=el("div","equipment-with-photo");
          const caption=el("span");
          caption.append(...Array.from(row.cells[0].childNodes));
          equipment.append(ref,caption);
          row.cells[0].replaceChildren(equipment);
        }
      }
      Array.from(row.cells).forEach((td,i)=>td.dataset.label=headings[i]);
      const cell=row.lastElementChild;
      cell.classList.add("screen-only");
      cell.append(window.QRItemQuery.button({scope:personal ? "personal" : "company", subject:r.name,
        company:personal ? r.company : "", assetName:asset.name||tool.name,assetId:asset.item,
        mmgOwned:asset.mmg_owned,mmgBarcode:asset.mmg_barcode,
        snapshot:r.asat ? when(r.asat)+" AEST" : ""}));
    }
  }
  function gearList(panel,r) {
    const list=el("div","gear-list");
    const groups=r.hires;
    if (groups.some(group=>group.items.some(asset=>asset.mmg_barcode))) {
      panel.append(el("p","note","Match the MMG asset reference to the barcode or engraving on the tool."));
    }
    if (groups.length>6 || groups.reduce((sum,g)=>sum+g.items.length,0)>=12) {
      const heading=panel.querySelector("h2");
      const head=el("div","gear-heading");
      heading.replaceWith(head);
      const toggle=el("button","gear-find-toggle screen-only","Find gear");
      toggle.type="button";
      toggle.setAttribute("aria-controls","gear-find");
      toggle.setAttribute("aria-expanded","false");
      head.append(heading,toggle);
      const form=el("div","gear-find screen-only");
      form.id="gear-find";form.hidden=true;
      const field=el("input");
      field.id="gear-query";field.type="search";field.autocomplete="off";field.spellcheck=false;
      field.placeholder=personal ? "Equipment or asset number" : "Equipment, asset number or holder";
      field.setAttribute("aria-label","Filter by "+field.placeholder.toLowerCase());
      const result=el("span","gear-find-result");
      result.setAttribute("role","status");
      form.append(field,result);
      panel.append(form);
      let beforeSearch=null;
      function filter() {
        const words=field.value.toLocaleLowerCase().trim().split(/\s+/).filter(Boolean);
        const entries=list.querySelectorAll(".gear-entry");
        if (words.length && !beforeSearch) {
          beforeSearch=new Map(Array.from(list.querySelectorAll("details"),d=>[d,d.open]));
        }
        let matches=0,matchedHeld=0;
        function updateHeldCount(frame,count) {
          if (!frame.classList.contains("qr-hold-frame")) return;
          frame.classList.toggle("qr-hold-filtered",count===0);
          frame.querySelector(".qr-hold-note").textContent=units(count,"asset")+" held over 24 hours";
        }
        entries.forEach((entry,i)=>{
          const tool=groups[i];
          let visible=0,visibleHeld=0;
          entry.querySelectorAll("tbody tr").forEach((tr,j)=>{
            const asset=tool.items[j];
            const terms=([tool.name,asset.name,asset.item,asset.mmg_barcode,asset.holder].filter(Boolean).join(" ")).toLocaleLowerCase();
            const match=words.every(word=>terms.includes(word));
            tr.classList.toggle("gear-omit",!match);
            if (match) visible++;
            if (match && tr.classList.contains("qr-hold-item")) visibleHeld++;
          });
          matches+=visible;
          matchedHeld+=visibleHeld;
          updateHeldCount(entry,visibleHeld);
          entry.classList.toggle("gear-omit",Boolean(words.length) && !visible);
          if (words.length && visible && entry.tagName==="DETAILS") entry.open=true;
        });
        const more=list.querySelector(".more-tools");
        if (more && words.length) more.open=true;
        list.classList.toggle("gear-searching",Boolean(words.length));
        if (personal) updateHeldCount(panel,matchedHeld);
        if (!words.length && beforeSearch) {
          beforeSearch.forEach((open,d)=>{d.open=open;});
          beforeSearch=null;
        }
        result.textContent=words.length ? (matches ? units(matches,"matching asset") : "No matching assets") : "";
      }
      field.addEventListener("input",filter);
      toggle.addEventListener("click",()=>{
        form.hidden=!form.hidden;
        toggle.setAttribute("aria-expanded",String(!form.hidden));
        toggle.textContent=form.hidden ? "Find gear" : "Close search";
        if (form.hidden) {field.value="";filter();} else field.focus();
      });
      field.addEventListener("keydown",event=>{
        if(event.key==="Escape"){event.preventDefault();toggle.click();toggle.focus();}
      });
    }
    panel.append(list);
    return list;
  }
  function personalHires(parent,r) {
    const panel=section(parent,"On hire to you",null,true);
    panel.id="current-gear";panel.tabIndex=-1;panel.classList.add("personal-hires");
    if (!r.hires.length) {
      const stamp = r.asat || r.coverage?.rental_asat;
      panel.append(el("p","no-holdings",stamp && r.hire_count === 0 ?
        "Nothing still to return as of " + when(stamp) + " AEST. Your card has no outstanding equipment in this snapshot." :
        "Your return balance is unavailable. Ask the tool store for the latest rental stock record."));
      return;
    }
    const list=gearList(panel,r);
    const heldCount=r.hires.reduce((n,tool)=>n+tool.items.filter(asset=>heldBeyondDay(r,asset)).length,0);
    flagHeldGear(panel,panel.querySelector("h2"),heldCount);
    const identity=$("report-heading").parentElement;
    flagHeldGear(identity,identity,heldCount);
    for (const tool of r.hires) {
      const group=el("section","holding-group readout gear-entry");
      const title=el("h3","",tool.name);
      title.append(el("span","badge",units(tool.count,"asset")));
      group.append(title);
      gearTable(group,tool,r);
      list.append(group);
    }
  }
  function storeFrequency(record,display="screen") {
    const days=record?.active_days;
    if (!Number.isSafeInteger(days) || days<1) {
      return display==="screen" ? el("small","store-use-days","Store use frequency unconfirmed") : null;
    }
    const compact=display==="holder-print";
    const gap=record.mean_gap_days, hasGap=days>1 && finite(gap) && gap>=1;
    const label=compact ? "Store use · "+units(days,"day") : "Store use recorded on "+units(days,"operating day")+" this shutdown";
    const cadence=hasGap ? (compact ? " · avg gap "+units(gap,"day") : " · "+units(gap,"day")+" apart on average") : "";
    const note=el("small","store-use-days",label+cadence);
    const last=record.last_at;
    note.title="The operating day starts at 06:00 AEST."+
      (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(last) ? " Latest recorded activity "+when(last)+" AEST." : "");
    return note;
  }
  function holderGroups(r) {
    // Older report projections may predate holder grouping.
    let holders=r.return_groups;
    if (!Array.isArray(holders)) {
      const groups=new Map();
      for (const tool of r.hires) for (const item of tool.items) {
        const key=item.holder || "";
        if (!groups.has(key)) groups.set(key,{holder:key,items:[]});
        groups.get(key).items.push({...item,name:tool.name});
      }
      const names=new Intl.Collator("en-AU",{sensitivity:"base",numeric:true});
      holders=[...groups.values()].sort((a,b)=>
        Number(!a.holder)-Number(!b.holder) || names.compare(a.holder,b.holder));
    }
    return holders.map(g=>({name:g.holder || "Individual holder unconfirmed",unconfirmed:!g.holder,
      count:g.items.length,items:g.items,shiftEvidence:g.shift_evidence,returnRating:g.return_rating,storeFrequency:g.store_frequency}));
  }
  function hires(parent,r) {
    const panel=section(parent,"On hire to your crew",null,true);
    panel.id="current-gear";panel.tabIndex=-1;
    const controls=el("div","return-list-actions screen-only");
    for (const [id,title,action] of [
      ["print-returns","Print list",()=>window.print()],
      ["save-returns","Save list to phone",()=>saveFile("returns")],
      ["email-returns","Email list",()=>sendDialog(true,"returns")]
    ]) {
      const b=el("button","",title);b.type="button";b.id=id;
      b.addEventListener("click",action);controls.append(b);
    }
    if (!r.hires.length) {
      panel.append(controls);
      panel.append(el("p","empty",(r.asat || r.coverage?.rental_asat) && r.hire_count===0 ?
        "No equipment is listed against this company at the dated stock snapshot." :
        "The current balance needs a dated rental stock export."));
      return;
    }
    const groups=holderGroups(r);
    const list=gearList(panel,{...r,hires:groups});
    list.id="current-holders";
    if (groups.length>1) {
      const toggle=el("button","holder-toggle screen-only","Expand all holders");
      toggle.type="button";toggle.setAttribute("aria-controls",list.id);
      list.after(toggle);
      const sync=()=>{
        const allOpen=Array.from(list.children).every(d=>d.open);
        toggle.textContent=allOpen ? "Collapse all holders" : "Expand all holders";
        toggle.setAttribute("aria-expanded",String(allOpen));
      };
      toggle.textContent="Collapse all holders";
      toggle.setAttribute("aria-expanded","true");
      toggle.addEventListener("click",()=>{
        const open=Array.from(list.children).some(d=>!d.open);
        for(const d of list.children)d.open=open;
        sync();
      });
      list.addEventListener("toggle",sync,true);
    }
    const covered=coveredTransactions(r.coverage);
    for (const g of groups) {
      const d=group(g.name,null);
      d.classList.add("gear-entry");
      if (g.unconfirmed) d.classList.add("holder-unconfirmed");
      d.open=true;
      const heading=d.querySelector("summary");
      if(!g.unconfirmed) {
        const name=heading.querySelector(".summary-name");
        const identity=el("span","holder-identity");
        name.replaceWith(identity);
        identity.append(name,holderRating(g.returnRating,covered));
        const use=storeFrequency(g.storeFrequency);
        if (use) identity.append(use);
        heading.append(shiftBadge(g.shiftEvidence,g.name));
      }
      heading.append(el("span","badge",units(g.count,"asset")));
      flagHeldGear(d,heading,g.items.filter(asset=>heldBeyondDay(r,asset)).length);
      if (window.QRStoryEquipment) window.QRStoryEquipment.mount(d,g,r,gearTable);
      else gearTable(d,g,r,true);
      list.append(d);
    }
    panel.append(controls);
  }
  function handoverPanel(parent,r) {
    const label=personal ? "Before you leave" : "Before your crew leaves";
    const panel=section(parent,label,null,true);
    if (r.asat || r.coverage?.rental_asat) {
      const link=el("a","handover-current",r.hire_count ? "Review "+units(r.hire_count,"asset")+" still on hire" : "View the clear on-hire list");
      link.href="#current-gear";
      panel.append(link);
    }
    panel.id="handover";
    const list=el("ul","handover-actions");
    const plan=finalReturnPlan(r);
    const instructions=plan ? [
      ["During earlier shifts",personal ? "Return gear you no longer need to the tool store." :
        "Ask the crew to return gear they no longer need."],
      ["Before leaving site",plan.departure],
      ...(plan.collection ? [["Late returns",plan.collection]] : [])
    ] : personal ? [
      ["At shift end","Return any gear you no longer need to the tool store."],
      ["Before you leave site","Return all gear on your card."]
    ] : [
      ["At shift end","Ask your crew to return any unneeded gear to the tool store."],
      ["Before anyone leaves site","Check that all gear on their card has been returned."]
    ];
    for (const [heading,body] of instructions) {
      const item=el("li");
      item.append(el("strong","",heading),el("p","",body));
      list.append(item);
    }
    panel.append(list,el("p","handover-updates note","The tool store updates reports throughout the day and night. Gear returned after the stock snapshot can still appear on this list. Speak to the tool store controller at any time for a fresh copy or if anything looks wrong."));
  }
  const validCount = n => Number.isSafeInteger(n) && n >= 0;
  function earnedRating(record) {
    return validCount(record?.rating_eligible) && record.rating_eligible >= 5 &&
      validCount(record.same_shift) && record.same_shift <= record.rating_eligible && finite(record.score) &&
      record.score >= 1 && record.score <= 5;
  }
  const buildingRatingLabel="Building return rating";
  function holderRating(record,covered) {
    const score=covered && earnedRating(record) ? record.score : null;
    const mark=el("span","holder-rating");
    mark.id="holder-rating-"+(++holderRatingId);
    const label=score===null ? buildingRatingLabel : fmt(score)+" / 5";
    const progress=score===null && covered && validCount(record?.rating_eligible) && record.rating_eligible<5
      ? fmt(record.rating_eligible)+" of 5 timed hires" : "";
    mark.title=score===null ? [label,progress].filter(Boolean).join(" · ") : label+" · Same-shift return rating";
    mark.setAttribute("role","img");
    mark.setAttribute("aria-label",mark.title);
    const copy=el("span","holder-rating-copy",label);
    if (progress) copy.append(el("small","",progress));
    mark.append(stars(score,mark.id),copy);
    return mark;
  }
  function stars(value, prefix="rating") {
    const building=value===null;
    const chart=svgNode("svg",{viewBox:"0 0 278 54",
      class:building ? "rating-stars rating-building" : "rating-stars","aria-hidden":"true",focusable:"false"});
    const defs=svgNode("defs"),path="M24 3.1 30.3 16.3 45.1 18.4 34.4 28.9 37 43.7 24 36.7 11 43.7 13.6 28.9 2.9 18.4 17.7 16.3Z";
    const clip=svgNode("clipPath",{id:prefix+"-star-cut"});
    clip.append(svgNode("path",{d:path}));defs.append(clip);
    chart.append(defs);
    const glow=svgNode("g",{class:"rating-glow"});
    for(let i=0;i<5;i++){
      const amount=building ? 0 : Math.max(0,Math.min(1,value-i));
      const position="translate("+(i*56+2)+" 3)";
      const anchor=svgNode("g",{transform:position});
      const face=svgNode("g",{class:amount>0 ? "rating-face rated" : "rating-face"});
      const outline=svgNode("path",{d:path,fill:"none",stroke:"var(--on-3)","stroke-width":"1.45","stroke-linejoin":"round"});
      face.append(outline);
      if (building) {
        outline.id=prefix+"-outline-"+i;
        glow.append(svgNode("use",{href:"#"+outline.id,transform:position}));
      }
      if(amount>0){
        if(prefix==="identity") face.style.setProperty("--star-order",i);
        const id=prefix+"-lit-"+i;
        const cut=svgNode("g",{id,"clip-path":"url(#"+prefix+"-star-cut)"});
        // The symmetric star spans x=2.9..45.1. A half rating ends at the centre point.
        const w=2.9+(45.1-2.9)*amount;
        cut.append(svgNode("rect",{x:0,y:0,width:w,height:48,fill:"var(--coates)",class:"rating-fill"}));
        face.append(cut);
        glow.append(svgNode("use",{href:"#"+id,transform:position}));
      }
      anchor.append(face);chart.append(anchor);
    }
    if (glow.hasChildNodes()) {
      chart.append(glow);
      if (motionVisibility) motionVisibility.observe(chart);
      else chart.classList.add("report-in-view");
    }
    return chart;
  }
  function coveredTransactions(cov) {
    if (!cov?.transactions_asat) return false;
    const periods=cov.transaction_periods ?? [{start:cov.period_start,end:cov.period_end}];
    return periods.some(p=>p.start && p.end);
  }
  function coveredActivity(days,cov) {
    const tools=coveredTransactions(cov), sales=Boolean(cov?.sales_asat);
    if (tools && sales) return days;
    return days.map(d=>({...d,issued:tools ? d.issued : null,returned:tools ? d.returned : null,
      consumable_units:sales || (tools && cov.consumable_issues_asat && d.date<=cov.consumable_issues_asat.slice(0,10)) ? d.consumable_units : null}))
      .filter(d=>dailyWords(d));
  }
  function returnsPanel(parent,r) {
    const ret=(personal ? r.returns : r.return_rating) || {};
    const panel=section(parent,personal ? "Your return record" : "Crew return record",null,true);
    panel.id="return-rating";panel.tabIndex=-1;panel.classList.add("return-panel");
    if (!coveredTransactions(r.coverage)) {
      panel.append(el("strong","qualifying-label",buildingRatingLabel),stars(null),
        el("p","empty","A tool transaction export with a dated reporting period is needed to show your return record."));return;
    }
    panel.append(el("p","note","Tool transaction export · "+when(r.coverage.transactions_asat)+" AEST"));
    const earned=earnedRating(ret), qualifying=validCount(ret.rating_eligible) && ret.rating_eligible<5;
    const stage=el("div","rating-stage");
    const art=el("div","rating-display");
    if(earned){
      const score=el("strong","rating-value",fmt(ret.score));
      score.append(el("span",""," / 5"));
      art.append(el("p","rating-label","Same-shift return rating"),score,stars(ret.score));
    } else {
      art.append(el("strong","qualifying-label",buildingRatingLabel),stars(null));
      if (qualifying) art.append(el("p","rating-status",fmt(ret.rating_eligible)+" of 5 timed hires"));
    }
    stage.append(art);
    const evidence=el("div","rating-evidence");
    if(earned){
      evidence.append(el("strong","",fmt(ret.same_shift)+" of "+fmt(ret.rating_eligible)+" timed hires"),el("p","","returned in the shift they were issued."));
    } else if(qualifying) {
      const n=ret.rating_eligible, count=ret.same_shift;
      const subject=personal ? "your" : "the crew’s";
      let message="Awaiting a completed hire with both times recorded.";
      if (n===2 && count===2) message="Both of "+subject+" completed hires came back during the shift they were issued.";
      else if (n>0) message=fmt(count)+" of "+subject+" "+units(n,"completed hire")+" came back during the issuing shift.";
      evidence.append(el("strong","",message),el("p","","The same-shift rating starts after five completed hires with issue and return times."));

    }
    stage.append(evidence);panel.append(stage);
    panel.append(el("p","note","Day shift runs from 06:00 to 18:00 AEST. Night shift runs from 18:00 to 06:00 the following morning. A return at either handover belongs to the new shift. Due dates are assessed separately when recorded."));
    const calendar=ret.eligible>0 && validCount(ret.same_day) ? fmt(ret.same_day)+" of "+units(ret.eligible,"completed hire") : "Awaiting dated returns";
    let onTime="SiteIQ recorded no agreed due dates for these hires.";
    if (ret.due_assessed>0) onTime=fmt(ret.returned_by_due)+" of "+units(ret.due_assessed,"completed hire")+" with agreed due dates";
    else if (ret.due_dates_available) onTime="Awaiting a completed return with an agreed due date.";
    panel.append(factList([["Returned on the same calendar day",calendar],["On-time returns · by the agreed due date",onTime]]));
    const comparison=r.shift_comparison;
    if (comparison?.earlier?.eligible) {
      const percent=new Intl.NumberFormat("en-AU",{style:"percent",maximumFractionDigits:1});
      function format(pair) {
        if (!pair.eligible) return "Awaiting timed returns";
        const count=fmt(pair.same)+" of "+fmt(pair.eligible);
        return pair.eligible<5 ? count : count+" ("+percent.format(pair.same/pair.eligible)+")";
      }
      panel.append(el("h3","",personal ? "Your same-shift returns across shutdowns" : "Crew same-shift returns across shutdowns"));
      table(panel,["Shutdown","Returned in the issue shift"],[
        ["This shutdown",format(comparison.current)],
        [units(comparison.shutdowns,"earlier shutdown"),format(comparison.earlier)]
      ]);
      panel.append(el("p","note","Each completed hire with issue and return times counts once in its shutdown."));
    }
    if (!personal) {
      panel.append(el("p","explain","The crew score combines eligible completed hires for this company. It uses one plus four times the share returned in the shift of issue, rounded to the nearest half star."));
      return;
    }
    const details=group("How your return record is calculated",null);
    details.append(factList([["Tool issues in the records",fmt(ret.issues),"issued"],["Tool returns in the records",fmt(ret.returned),"returned"]]));
    if(validCount(ret.rating_eligible) && ret.method)details.append(el("p","explain",ret.method));
    panel.append(details);
  }
  function consumablesPanel(parent, r) {
    const c = r.consumable_summary;
    const panel = section(parent,"Your consumable use","Quantities issued to your card in the sales records.");
    panel.id="personal-consumables";
    if (!r.coverage?.sales_asat) {panel.append(el("p","empty","A dated sales export is unavailable."));return;}
    panel.append(factList([["Units issued",fmt(c.units),"issued"],["Dates with a recorded draw",fmt(c.active_days)],["Units per recorded draw date",fmt(c.units_per_draw_day),"issued"]]));
    if (finite(c.previous_units_per_draw_day) && finite(c.recent_units_per_draw_day)) {
      const comparison=factList([
        ["Units per draw date, "+when(c.previous_start)+" to "+when(c.previous_end),fmt(c.previous_units_per_draw_day),"issued"],
        ["Units per draw date, "+when(c.recent_start)+" to "+when(c.recent_end),fmt(c.recent_units_per_draw_day),"issued"]
      ]);
      comparison.classList.add("period-comparison");
      panel.append(comparison);
    }
    if (finite(c.dated_units) && c.dated_units !== c.units) {
      panel.append(el("p","sub",fmt(c.dated_units)+" of "+fmt(c.units)+" issued units have usable dates for the daily rate."));
    }
    if (c.benchmark) {
      const b=c.benchmark;
      const label={high:"High-volume consumable use",within_range:"Within the comparison range",insufficient:"Insufficient comparison data"}[b.status];
      if (label) {
        const d=group("Your draw volume · "+label,null);
        const dates=when(b.period_start)+" to "+when(b.period_end);
        if (b.period_start && b.period_end) d.append(el("p","explain",dates+" · "+fmt(b.own_units)+" units recorded on your card."));
        d.append(el("p","explain",b.status==="insufficient" ? "This comparison requires at least ten other borrowers with dated draws and records from at least two dates." : "High volume means the number of units drawn exceeded the anonymous 90th-percentile benchmark for the same period. The reference uses at least ten other borrowers and two dates with dated draws. Different jobs can require different quantities."));
        panel.append(d);
      }
    }
    if (r.consumables.length) {
      const d = group("Consumable lines",r.consumables.length);
      table(d,["Consumable","Issued"],r.consumables.map(c => [c.name,fmt(c.quantity)]),[1]); panel.append(d);
    } else {panel.append(el("p","empty","No consumable lines were found for your card in this export."));}
  }
  const units = (value, one, many = one + "s") => fmt(value) + " " + (value === 1 ? one : many);
  const shortDay = value => when(value).split(" ").slice(0,2).join(" ");
  function spanOf(first, last) {
    if (!first || !last) return "";
    if (first === last) return when(first);
    return (first.slice(0,4) === last.slice(0,4) ? shortDay(first) : when(first)) + " – " + when(last);
  }
  function dailyWords(d) {
    return [[d.issued,"tool issue"],[d.returned,"tool return"],[d.consumable_units,"consumable unit issued","consumable units issued"]]
      .filter(([n])=>finite(n) && n>0).map(([n,one,many])=>units(n,one,many)).join(" · ");
  }
  function svgNode(tag,attrs={}) {
    const g=document.createElementNS("http://www.w3.org/2000/svg",tag);
    for(const [k,v] of Object.entries(attrs)) g.setAttribute(k,v);
    return g;
  }
  function movementChart(parent, activity) {
    const days=[...activity].sort((a,b)=>a.date.localeCompare(b.date)).slice(-7);
    if (!days.length) return;
    const toolDays=days.some(d=>[d.issued,d.returned].some(n=>validCount(n) && n>0));
    const series=toolDays ? ["issued","returned"] : ["consumable_units"];
    const observed=toolDays ? validCount : n=>finite(n) && n>=0 && n<=Number.MAX_SAFE_INTEGER;
    const maximum=Math.max(0,...days.flatMap(d=>series.map(k=>d[k]).filter(observed)));
    if (!(maximum>0)) return;
    const power=10**Math.floor(Math.log10(maximum));
    const step=Math.min(Number.MAX_SAFE_INTEGER,[1,2,5,10].map(n=>n*power).find(n=>n>=maximum) || maximum);
    const top=16, bottom=111, left=30, right=424, band=(right-left)/days.length;
    const figure=el("figure","movement-figure");
    const cap=el("figcaption");
    cap.append(el("strong","",toolDays ? "Tool movements" : "Consumables issued"),el("span","",days.length===1 ? "One recorded date" : "Latest "+units(days.length,"recorded date")));
    figure.append(cap);
    const reading=n=>observed(n) ? fmt(n) : "unavailable";
    const description=days.map(d=>shortDay(d.date)+", issued "+reading(d[series[0]])+(toolDays ? ", returned "+reading(d.returned) : "")).join(". ");
    const chart=svgNode("svg",{viewBox:"0 0 434 140",role:"img","aria-label":(toolDays ? "Tool issues and returns" : "Consumable issues")+" by date. "+description});
    const defs=svgNode("defs");
    window.MMGReportInstruments.movementPaint(defs,0,"issued");
    if (toolDays) window.MMGReportInstruments.movementPaint(defs,1,"returned");
    chart.append(defs);
    for (const tick of [0, ...(step%2===0?[step/2]:[]), step]) {
      const y=bottom-(bottom-top)*tick/step;
      chart.append(svgNode("line",{x1:left,y1:y,x2:right,y2:y,class:"chart-rule"}));
      const label=svgNode("text",{x:left-5,y:y+4,"text-anchor":"end",class:"axis-value"});
      label.textContent=tick>=1000 ? new Intl.NumberFormat("en-AU",{notation:"compact",maximumFractionDigits:1}).format(tick) : fmt(tick);
      chart.append(label);
    }
    days.forEach((day,i)=>{
      const mid=left+band*(i+.5),w=Math.min(band*.25,18);
      series.forEach((key,j)=>{
        const n=day[key], x=toolDays ? mid+(j===0 ? -w-1.2 : 1.2) : mid-w/2;
        if (!observed(n)) {
          chart.append(svgNode("line",{class:"chart-unavailable",x1:x+w*.25,x2:x+w*.75,y1:bottom-2,y2:bottom-2,stroke:"currentColor"}));
          return;
        }
        const height=(bottom-top)*(n/step);
        chart.append(window.MMGReportInstruments.movementVessel(defs,j,x,w,top,bottom,height,i));
      });
      const l=svgNode("text",{x:mid,y:131,"text-anchor":"middle",class:"axis-date"});
      l.textContent=shortDay(day.date);chart.append(l);
    });
    figure.append(chart);
    const legend=el("div","movement-legend");
    legend.append(el("span","key-issue","Issued"));
    if (toolDays) legend.append(el("span","key-return","Returned"));
    if (days.some(d=>series.some(k=>!observed(d[k])))) legend.append(el("span","key-unknown","Unavailable"));
    figure.append(legend);
    parent.append(figure);
  }
  function itemMix(parent,summary) {
    if (summary.equipment?.length) {
      const detail=group("Tool issues and returns by description",summary.equipment.length);
      table(detail,["Description","Issued","Returned"],summary.equipment.map(t=>[t.name,fmt(t.issued),fmt(t.returned)]),[1,2]);
      parent.append(detail);
    }
    if (summary.consumables?.length) {
      const detail=group("Consumables issued",summary.consumables.length);
      table(detail,["Description","Issued"],summary.consumables.map(t=>[t.name,fmt(t.quantity)]),[1]);
      parent.append(detail);
    }
  }
  function activityTable(parent,days) {
    if (!days.length) return;
    const d=group("Daily tool-store record",days.length);
    const events=el("ol","timeline");
    for(const day of [...days].sort((a,b)=>b.date.localeCompare(a.date))) {
      const li=el("li");
      li.append(el("strong","",when(day.date)),el("p","sub",dailyWords(day)||"Transaction recorded"));
      events.append(li);
    }
    d.append(events);parent.append(d);
  }
  function recordedPeriod(parent,cov) {
    if (!cov) return;
    const dates=(cov.transaction_periods ?? [{start:cov.period_start,end:cov.period_end}]).filter(p=>p.start && p.end);
    const facts=dates.map(p=>["Tool transaction period",when(p.start)+" – "+when(p.end)]);
    for(const [key,label] of [["rental_asat","Rental stock pull"],["transactions_asat","Tool transaction pull"],["sales_asat","Sales pull"]]) {
      if(cov[key]) facts.push([label,when(cov[key])]);
    }
    if (cov.consumable_issues_asat && !cov.sales_asat) facts.push(["Consumable issues from Transactions",when(cov.consumable_issues_asat)]);
    if (!facts.length) return;
    const details=group("Source dates and export times (AEST)",null);details.append(factList(facts));parent.append(details);
  }
  function currentStory(parent,r,chapter) {
    const coverage=chapter?.coverage || r.coverage || {};
    const days=coveredActivity(chapter?.activity || r.activity || [],coverage);
    const panel=section(parent,personal ? "Your shutdown at the tool store" : "The shutdown at the tool store",null,true);
    panel.classList.add("record-panel");panel.id="shutdown-story";
    const head=panel.querySelector("h2");
    const dates=days.map(day=>day.date).sort();
    const span=spanOf(r.store_activity?.first_at?.slice(0,10) || dates[0],r.store_activity?.last_at?.slice(0,10) || dates.at(-1));
    if (span) head.before(el("p","section-date",span));
    window.MMGStoreStory.returnTiming(panel, r.return_patterns || chapter?.return_patterns, personal);
    window.MMGStoreStory.append(panel,r);
    if ((!coveredTransactions(coverage) && !coverage.sales_asat) || (!chapter && !days.length)) {
      if (!r.store_activity?.has_coverage) panel.append(el("p","empty","Dated activity for this shutdown is unavailable in these exports."));
      return;
    }
    const spread=el("div","story-spread");panel.append(spread);
    const copy=el("div","story-copy");spread.append(copy);
    if (days.length) {
      const transactions=coveredTransactions(coverage);
      const issues=chapter?.issues ?? r.returns?.issues, returns=chapter?.returned ?? r.returns?.returned;
      const drew=chapter?.consumable_units ?? r.consumable_summary?.units;
      const lines=[];
      if (transactions && finite(issues) && finite(returns)) lines.push(units(issues,"tool issue")+" and "+units(returns,"tool return"));
      if (!lines.length && coverage.sales_asat && finite(drew)) lines.push(units(drew,"consumable unit issued","consumable units issued"));
      copy.append(el("p","story-lede",lines.length ? "The records show "+lines.join(", ")+" in the available exports." : "The tool store recorded activity on "+units(days.length,"date")+"."));
      const latest=days.reduce((a,b)=>a.date>b.date?a:b);
      copy.append(el("p","latest","Latest recorded date · "+when(latest.date)),el("p","latest-events",dailyWords(latest)||"Recorded tool-store transaction"));
      movementChart(spread,days);
    } else if (!r.store_activity?.active_days) {
      copy.append(el("p","empty",personal?"No dated transactions are linked to your card for this shutdown.":"No dated transactions are linked to this company for this shutdown."));
    }
    panel.append(el("p","note",personal?"Dates reflect recorded tool-store activity. Attendance and hours worked are not supplied.":"Tool and consumable transactions describe the store activity recorded for this company."));
    const favourites=[];
    for (const [label,lines,key,unit] of [
      ["Most-issued tool", coveredTransactions(coverage) ? (chapter?.equipment || r.equipment || []) : [], "issued","issue"],
      ["Most-issued consumable", coverage.sales_asat ? (chapter?.consumables || r.consumables || []) : [], "quantity","unit"]
    ]) {
      const high=lines.reduce((n,row)=>Math.max(n,Number(row[key]) || 0),0);
      if (!high) continue;
      const leaders=lines.filter(row=>row[key]===high).map(row=>row.name).filter(Boolean);
      if (leaders.length) favourites.push([label+(leaders.length>1 ? " (tied)" : ""),leaders.join(" · ")+" — "+units(high,unit)+(leaders.length>1 ? " each" : "")]);
    }
    if (favourites.length) {
      const mix=group("Equipment and supplies used most",null);
      mix.append(factList(favourites));panel.append(mix);
    }
    activityTable(panel,days);
    if (!personal && chapter) itemMix(panel,{equipment:coveredTransactions(coverage) ? chapter.equipment : [],consumables:coverage.sales_asat ? chapter.consumables : []});
    recordedPeriod(panel,coverage);
  }
  function earlierChapters(parent,r) {
    const prior=(r.story||[]).filter(c=>!c.current);
    const chapters=prior.length ? prior : r.history || [];
    const panel=section(parent,"Earlier shutdowns",null,true);
    panel.id="past-chapters";
    if (!chapters.length) {
      panel.append(el("p","empty",personal?"No verified earlier MMG shutdown is linked to your card.":"No verified earlier MMG shutdown is linked to this company."));
      return;
    }
    const list=el("div","chapter-list");panel.append(list);
    for (const ch of chapters) {
      const chapter=group(ch.schedule,null);list.append(chapter);
      const cov=ch.coverage || {};
      const metric=(value,stamp)=>stamp && finite(value) ? fmt(value) : "Unavailable";
      const tools=coveredTransactions(cov);
      const gross=cov.sales_asat || cov.consumable_issues_asat;
      const days=coveredActivity(ch.activity || [],cov);
      const dates=days.map(day=>day.date).sort();
      const span=spanOf(ch.first_date || dates[0],ch.last_date || dates.at(-1));
      if(span)chapter.append(el("p","section-date",span));
      const sameDay=tools && finite(ch.same_day) && finite(ch.eligible)
        ? fmt(ch.same_day)+" of "+fmt(ch.eligible)+" eligible completed hires" : "Unavailable";
      const pairs=[
        ["Recorded activity dates",metric(ch.activity ? days.length : ch.activity_days,tools || gross)],
        ["Tool issues",metric(ch.issues,tools),"issued"],
        ["Tool returns",metric(ch.returned,tools),"returned"],
        ...(!ch.return_patterns ? [["Same-day returns",sameDay]] : []),
        ["Consumable units issued",metric(ch.consumable_units,gross),"issued"]
      ];
      if(cov.rental_asat) pairs.push(["Assets on hire at "+when(cov.rental_asat)+" AEST",metric(ch.hire_count,cov.rental_asat),"issued"]);
      chapter.append(factList(pairs));
      window.MMGStoreStory.returnTiming(chapter, ch.return_patterns, personal, true);
      activityTable(chapter,days);
      itemMix(chapter,{equipment:tools ? ch.equipment : [],consumables:gross ? ch.consumables : []});
      recordedPeriod(chapter,cov);
    }
  }
  function historyPanel(parent,r) {
    if (!r.rental_history?.length) return;
    const panel=section(parent,"Individual hire records","Issue and return times recorded against the assets on your card.",true);
    panel.id="personal-history";
    if(r.coverage?.transactions_asat) panel.append(el("p","note","Tool transaction export · "+when(r.coverage.transactions_asat)+" AEST. Check the current gear list for the rental stock position."));
    const d=group("View individual hires",r.rental_history.length);
    const tbl=table(d,["Tool / asset","Issued (AEST)","Returned (AEST)"],r.rental_history.map(t=>[
      t.name || "",when(t.issued_at)||"Issue date unavailable",when(t.returned_at)||"No return in this export"
    ]));
    r.rental_history.forEach((asset,i)=>{
      const cell=tbl.tBodies[0].rows[i].cells[0];
      const numbers=window.QRHandover.assetNumbers(asset);
      if (numbers) cell.append(numbers);
      else cell.textContent=[asset.name,asset.item].filter(Boolean).join(" · ");
    });
    panel.append(d);
  }
  function companyMilestones(parent,r) {
    const panel=section(parent,"Company work milestones","Work updates contributed by the company and reviewed by the tool store.",true);
    panel.id="work-milestones";
    const notes=r.work_notes||[];
    if(notes.length) {
      const list=el("ol","milestone-list");
      for (const note of notes) {
        const li=el("li"), time=el("time","",when(note.date));
        time.dateTime=note.date;
        li.append(time,el("h3","",note.title),el("p","",note.description));list.append(li);
      }
      panel.append(list);
    } else {panel.append(el("p","empty","There are no approved work milestones for this company yet."));}
    const d=group("Add a work milestone",null);d.classList.add("work-contribution");
    const form=el("form","work-form");
    form.append(el("p","","Describe the work completed. Leave out names and personal details."));
    for(const [key,label,max] of [["date","Work date",0],["title","Title",90],["description","Work completed",600]]) {
      const input=el(key==="description"?"textarea":"input");input.id="work-"+key;input.name=key;input.required=true;
      if(key==="date") input.type="date";else input.maxLength=max;
      if(key==="description")input.rows=3;
      const tag=el("label","",label);tag.htmlFor=input.id;form.append(tag,input);
    }
    const submit=el("button","primary","Submit for review");submit.type="submit";
    const feedback=el("p","message");feedback.setAttribute("role","status");
    form.append(submit,feedback);d.append(form);panel.append(d);
    form.addEventListener("submit",async e=>{
      e.preventDefault();
      if(!form.reportValidity() || submit.disabled || !transaction) return;
      const mine=transaction;
      const body=Object.fromEntries(new FormData(form));body.company=selection;
      if(!body.title.trim() || !body.description.trim()){feedback.textContent="Enter a title and description for the milestone.";return;}
      submit.disabled=true;feedback.textContent="Sending milestone…";
      try {
        const result=await json(await fetch("work-note",{...requestOptions(),signal:mine.signal,method:"POST",headers:{"Content-Type":"application/json","X-Portal":"1"},body:JSON.stringify(body)}));
        if(mine!==transaction) return;
        if(result.ok!==true)throw new Error("The milestone could not be submitted. Try again.");
        form.reset();feedback.textContent="Sent to the tool store for review.";
      } catch(err){if(mine===transaction && err.name!=="AbortError")feedback.textContent=err.message;}
      finally{if(mine===transaction)submit.disabled=false;}
    });
  }
  const shiftDialog=$("worker-shift-dialog");
  $("close-worker-shift").addEventListener("click",()=>shiftDialog.close());
  function clearShiftDetail() {
    $("worker-shift-title").textContent="Shift details";
    $("worker-shift-evidence").replaceChildren();
  }
  shiftDialog.addEventListener("close",clearShiftDetail);
  function shiftBadge(evidence,name) {
    const shift=evidence?.shift;
    const validShift=shift==="day" || shift==="night";
    const source=validShift ? evidence.source : "unconfirmed";
    const named=shift==="night" ? "Night shift" : "Day shift";
    let label="Shift unconfirmed";
    let explanation="The current shutdown records have no confirmed roster entry or timed equipment issue for this worker.";
    if(source==="roster" && evidence.shift_date){
      label=named;
      explanation="The site roster records "+named.toLowerCase()+" starting "+when(evidence.shift_date)+".";
    } else if(source==="pattern" && validCount(evidence.sample) && evidence.sample>=3) {
      const count=shift==="night" ? evidence.night_shifts : evidence.day_shifts;
      if(validCount(count) && count<=evidence.sample) {
        label=named;
        explanation=fmt(count)+" of "+fmt(evidence.sample)+" recent shifts with a recorded equipment issue were "+shift+" shifts. The latest issue also falls in this pickup window.";
      }
    } else if(source==="last_issue" && evidence.issued_at) {
      label=named;
      explanation="The most recent equipment issue was recorded on "+when(evidence.issued_at)+" AEST.";
    }
    const button=el("button","worker-shift-badge",label);
    button.type="button";
    button.dataset.shift=label==="Shift unconfirmed" ? "unconfirmed" : shift;
    button.setAttribute("aria-haspopup","dialog");button.setAttribute("aria-controls","worker-shift-dialog");
    button.addEventListener("click",event=>{
      // A badge in a crew heading opens its evidence without changing the holder list.
      event.preventDefault();event.stopPropagation();
      $("worker-shift-title").textContent=name+" · "+label;
      const body=$("worker-shift-evidence");
      body.replaceChildren(el("p","",explanation));
      if(source==="pattern" && evidence.issued_at) body.append(el("p","", "Latest equipment issue · "+when(evidence.issued_at)+" AEST."));
      if(source==="pattern" || source==="last_issue") body.append(el("p","note","Pickup windows run from 05:30 to 17:30 for day shift and from 17:30 to 05:30 the next morning for night shift, AEST. These labels describe equipment issues. Rostered shifts and return timing use 06:00 and 18:00."));
      if(!shiftDialog.open) shiftDialog.showModal();
    });
    return button;
  }
  function clearIdentity() {
    motionVisibility?.disconnect();
    holderRatingId=0;
    clearTimeout(handbackTimer);
    handbackPhase = undefined;
    window.MMGStoryPreview?.reset();
    if(shiftDialog.open)shiftDialog.close();
    clearShiftDetail();
    $("person-shift").replaceChildren();
    window.QRItemQuery?.reset();
    window.QRHandover?.closePhoto?.();
    $("report-heading").textContent="";
    if (personal) {
      const identity=$("report-heading").parentElement;
      identity.classList.remove("qr-hold-frame","report-in-view");
      identity.querySelector(".qr-hold-note")?.remove();
      identity.querySelector(".store-use-days")?.remove();
      $("assigned-number").textContent = "";
      $("assigned-number").hidden = true;
    }
    $("name-rating").replaceChildren();
    $("story-drawer").open=false;
    $("story-body").replaceChildren();
    $("direction-strap").replaceChildren();
    $("direction-instrument").replaceChildren();
  }
  function render(r,background=false) {
    if (r.kind !== (personal ? "person" : "company") || !Array.isArray(r.hires)) throw new Error("The selected report is unavailable.");
    clearIdentity();
    const holdings=$("report-body");holdings.replaceChildren();
    const body=$("story-body");
    const chapter=(r.story||[]).find(c=>c.current);
    $("report-heading").textContent=r.name;
    if (personal && r.assigned_number) {
      $("assigned-number").textContent = "Badge no. " + r.assigned_number;
      $("assigned-number").hidden = false;
    }
    if(personal) {
      $("person-shift").append(shiftBadge(r.shift_evidence,r.name));
      const use=storeFrequency(r.store_frequency);
      if (use) $("report-heading").parentElement.append(use);
    }
    const who=personal && r.company ? r.company+" · " : "";
    $("report-subtitle").textContent=who+rentalSnapshot(r);
    const cov=chapter?.coverage || r.coverage || {};
    const tools=coveredTransactions(cov);
    const holdingsAvailable=validCount(r.hire_count) && Boolean(r.asat || cov.rental_asat || r.hires.length);
    const count=$("hero-count");
    const balance=el("span","",fmt(holdingsAvailable ? r.hire_count : null));
    if (holdingsAvailable) balance.dataset.countTo=String(r.hire_count);
    count.replaceChildren(balance);
    count.parentElement.dataset.balance=!holdingsAvailable ? "unknown" : r.hire_count===0 ? "clear" : "out";
    const handover=r.handover || {};
    const shift=handover.shift;
    $("hero-label").textContent=!holdingsAvailable ? "Rental balance unavailable" : !r.hire_count ? "Nothing outstanding at this snapshot" :
      personal ? (r.hire_count===1 ? "asset" : "assets") + " on your card" :
      (r.hire_count===1 ? "asset on hire" : "assets on hire")+
        (finite(handover.current_holders) ? " · "+units(handover.current_holders,"identified holder") : "");
    const eligible=personal ? r.returns?.rating_eligible : r.return_rating?.rating_eligible;
    const score=personal ? r.returns?.score : r.return_rating?.score;
    const earned=tools && earnedRating(personal ? r.returns : r.return_rating);
    const rating=$("name-rating");
    rating.classList.toggle("rating-arrival",!background);
    if (earned) {
      rating.append(stars(score,"identity"),el("span","rating-status",fmt(score)+" / 5 · Same-shift return rating"));
    } else {
      const progress=tools && validCount(eligible) && eligible<5 ? fmt(eligible)+" of 5 completed hires towards a rating"
        : "Same-shift rating awaiting timed returns";
      rating.append(stars(null,"identity"),el("strong","building-label",buildingRatingLabel),el("span","rating-status",progress));
    }
    $("direction-strap").classList.toggle("follow-up",!personal && handover.unassigned_assets>0);
    $("direction-strap").textContent=personal ?
      (cov.sales_asat ? units(r.consumable_summary.units,"consumable unit")+" issued this shutdown" : "Consumables · sales data unavailable") :
      (finite(handover.unassigned_assets) && handover.unassigned_assets>0 ? units(handover.unassigned_assets,"asset")+" without a confirmed individual holder" :
      "Crew holdings at the rental stock snapshot");
    const periods=cov.transaction_periods ?? [{start:cov.period_start,end:cov.period_end}];
    const lastPeriod=periods.filter(p=>p.start && p.end).map(p=>p.end).sort().at(-1);
    const cutoff=lastPeriod && cov.transactions_asat ? [lastPeriod,cov.transactions_asat].sort()[0] : null;
    const workerCaption=cutoff ? "Transactions to "+when(cutoff)+" AEST" : "Tool transactions";
    window.MMGReportInstruments.mount($("direction-instrument"),{
      issued:personal ? (tools ? r.returns.issues : null) : shift?.issued,
      returned:personal ? (tools ? r.returns.returned : null) : shift?.returned,
      company:!personal,caption:personal ? workerCaption : shift ? "Last completed "+shift.name.toLowerCase()+" shift" : "Shift figures unavailable"
    });
    const ordered=orderedHoldings(r);
    if (personal) {
      personalHires(holdings,ordered);
    } else {
      hires(holdings,ordered);
      window.QRHandover.shift(body,r);
      window.QRHandover.oldest(body,r);
    }
    finalReturnNotice($("current-gear"),r);
    window.QRHandover.receipt(body,r);
    currentStory(body,r,chapter);
    returnsPanel(body,r);
    handoverPanel(body,r);
    const days=coveredActivity(chapter?.activity || r.activity || [],cov);
    const pairs=[
      ["Recorded activity dates",r.store_activity?.has_coverage ? r.store_activity.active_days : tools || cov.sales_asat ? days.length : "Unavailable"],
      ["Tool issues",tools ? (chapter?.issues ?? r.returns?.issues) : "Unavailable","issued"],
      ["Consumable units issued",cov.sales_asat ? (chapter?.consumable_units ?? r.consumable_summary?.units) : "Unavailable","issued"]
    ];
    stats(body,pairs);
    if(personal){consumablesPanel(body,r);historyPanel(body,r);}
    if(!personal)companyMilestones(body,r);
    earlierChapters(body,r);
    const links = [["current-gear",personal ? "Still to return" : "Crew return list"]];
    if (!personal) links.push(["shift-review","Crew shift"],["oldest-held","Longest held"]);
    links.push(["return-receipt","Last return"],["shutdown-story","Store activity"],["return-rating","Return record"]);
    links.push(["handover","Shift handover"]);
    if (!personal) links.push(["work-milestones","Work milestones"]);
    links.push(["past-chapters","Earlier shutdowns"]);
    const sectionNav = $("section-nav");
    sectionNav.replaceChildren();
    sectionLinks=[]; pinnedSection=null;
    for (const [id,title] of links) {
      const section = $(id);
      section.tabIndex = -1;
      const link = el("a","",title);
      link.href = "#" + id;
      if(!sectionLinks.length)link.setAttribute("aria-current","location");
      sectionNav.append(link);
      sectionLinks.push({link,section});
    }
    $("trail-current").textContent = "Report";
    $("pull").textContent=r.asat ? "SiteIQ rental stock pull "+when(r.asat)+" AEST" : "SiteIQ rental stock pull time unavailable.";
    $("lookup").hidden=true;$("report").hidden=false;snapshot=r;
    $("report").classList.toggle("report-tab-hidden",document.hidden);
    updateHandback();
    window.MMGStoryPreview?.mount(r,{personal,tools,returnPlan:finalReturnPlan(r),storeFrequency,holderRating:record=>holderRating(record,tools),
      flagHeldGear:(frame,label,items)=>flagHeldGear(frame,label,items.filter(asset=>heldBeyondDay(r,asset)).length)});
    if (!background) {
      $("report-heading").focus({preventScroll:true});
      window.scrollTo({top:0,behavior:"instant"});
    }
    defaultDisclosure=new WeakMap(Array.from($("report").querySelectorAll("details"),d=>[d,d.open]));
  }
  function syncSection() {
    sectionFrame=0;
    if ($("report").hidden) return;
    if (!sectionLinks.length) return;
    let active;
    if (pinnedSection && Math.abs(window.scrollY-pinnedSection.scrollY)<2) {
      // Several sections can share the same reachable scroll position at the bottom or in a row.
      active=pinnedSection.entry;
    } else {
      pinnedSection=null;
      const threshold=$("section-nav").offsetHeight + 14;
      let nearest=-Infinity;
      active=sectionLinks[0];
      for (const entry of sectionLinks) {
        const top=entry.section.getBoundingClientRect().top;
        if (top<=threshold && top>nearest+1) { active=entry; nearest=top; }
      }
      if (window.scrollY+innerHeight>=document.documentElement.scrollHeight-2) active=sectionLinks.at(-1);
    }
    for (const {link} of sectionLinks) {
      if (link===active.link && !link.hasAttribute("aria-current")) {
        link.setAttribute("aria-current","location");
        const nav=link.parentElement, box=nav.getBoundingClientRect(), item=link.getBoundingClientRect();
        if(item.left<box.left || item.right>box.right) {
          nav.scrollTo({left:nav.scrollLeft+item.left-box.left-(nav.clientWidth-item.width)/2,behavior:"instant"});
        }
      }
      if (link!==active.link && link.hasAttribute("aria-current")) link.removeAttribute("aria-current");
    }
  }
  if ("ResizeObserver" in window) {
    new ResizeObserver(entries=>{
      const height=entries[0].target.offsetHeight;
      if (height) $("report").style.setProperty("--section-nav-height",height+"px");
    }).observe($("section-nav"));
  }
  window.addEventListener("scroll",()=>{
    if (!sectionFrame && !$("report").hidden) sectionFrame=requestAnimationFrame(syncSection);
  },{passive:true});
  const updateBar=$("report-update"), applyButton=$("apply-report-update");
  function stopUpdates() {
    clearTimeout(updateTimer);
    updateRequest?.abort(); updateRequest=null;
    updatesChannel?.close(); updatesChannel=null;
    revision="";subjectBinding="";pendingRevision="";lastCheck=0;failures=0;
    if (updateBar) updateBar.hidden=true;
  }
  function enabled() {
    return Boolean(snapshot && transaction && revision && subjectBinding && !document.hidden && navigator.onLine!==false);
  }
  function blocked() {
    return printing || pdfRequests.size>0 || Boolean(document.querySelector("dialog[open],#work-milestones button[type=submit]:disabled"));
  }
  function safeToReplace() {
    if (window.scrollY>48 || (document.activeElement?.closest("#report-body,#story-drawer,.sp-feature"))) return false;
    if (($("gear-find") && !$("gear-find").hidden) || $("sp-crew-select")?.value) return false;
    if (Array.from($("report").querySelectorAll("details")).some(d=>defaultDisclosure.has(d) && d.open!==defaultDisclosure.get(d))) return false;
    return !Array.from($("report").querySelectorAll("#gear-query,.work-form input,.work-form textarea")).some(input=>input.value!==input.defaultValue);
  }
  function scheduleCheck(delay=30000) {
    clearTimeout(updateTimer);
    if (enabled() && !updateRequest) updateTimer=setTimeout(checkUpdate,delay);
  }
  function hint() {
    if (enabled()) scheduleCheck(Math.max(0,2500-(Date.now()-lastCheck)));
  }
  function startUpdates(response) {
    revision=response.headers.get("X-QR-Publication") || "";
    subjectBinding=response.headers.get("X-QR-Subject") || "";
    if (!revision || !subjectBinding) return;
    lastCheck=Date.now();
    if ("BroadcastChannel" in window) {
      try {
        updatesChannel=new BroadcastChannel("mmg-report-publication");
        updatesChannel.onmessage=e=>{if (e.data==="published") hint();};
      } catch (_) { /* Private browsing can disable cross-tab messaging. */ }
    }
    scheduleCheck();
  }
  function disclosureKey(d) {
    if (d.id) return "#"+d.id;
    const label=d.querySelector(":scope>summary .summary-name") || d.querySelector(":scope>summary");
    return (d.parentElement?.closest("[id]")?.id || "")+"|"+d.className+"|"+(label?.textContent.trim() || "");
  }
  function applyUpdate(data,response,explicit) {
    const report=$("report"), y=window.scrollY, focused=document.activeElement;
    const focusId=focused?.id || "";
    const disclosures=new Map(Array.from(report.querySelectorAll("details"),d=>[disclosureKey(d),d.open]));
    const values=new Map(Array.from(report.querySelectorAll("input[id],textarea[id],select[id]"),n=>[n.id,n.value]));
    const searching=$("gear-find") && !$("gear-find").hidden;
    restoring=true;
    try {
      render(data,true);
      if (searching && $("gear-find")?.hidden) report.querySelector(".gear-find-toggle")?.click();
      for (const [id,value] of values) {
        const field=$(id);
        if (field && field.value!==value) {
          field.value=value;
          if (id==="gear-query") field.dispatchEvent(new Event("input"));
        }
      }
      for (const d of report.querySelectorAll("details")) {
        const key=disclosureKey(d);
        if (disclosures.has(key)) d.open=disclosures.get(key);
      }
      if (explicit) $("report-heading").focus({preventScroll:true});
      else if (focusId && focused!==$(focusId)) $(focusId)?.focus({preventScroll:true});
      if (window.scrollY!==y) window.scrollTo({top:y,behavior:"instant"});
      pdfFiles.clear();
      revision=response.headers.get("X-QR-Publication");
      pendingRevision="";updateBar.hidden=true;
      status("Report updated with the latest published figures.");
    } finally {restoring=false;}
  }
  async function checkUpdate(explicit=false) {
    clearTimeout(updateTimer);
    if (!enabled() || updateRequest) return;
    syncDeadline();
    if (!enabled()) return;
    const mine=transaction, controller=new AbortController();
    updateRequest=controller;
    const deadline=setTimeout(()=>controller.abort(),12000);
    lastCheck=Date.now();
    try {
      const res=await fetch("revision",{...requestOptions(),signal:controller.signal});
      const state=await json(res);
      if (mine!==transaction || !enabled()) return;
      if (typeof state.revision!=="string" || state.revision===revision) {
        pendingRevision="";updateBar.hidden=true;failures=0;return;
      }
      pendingRevision=state.revision;
      if (blocked() || (!explicit && !safeToReplace())) {
        updateBar.hidden=false;
        return;
      }
      updateBar.hidden=true;
      const [path,options]=endpoint(false);
      const response=await fetch(path,{...options,signal:controller.signal});
      const data=await json(response);
      if (mine!==transaction || !enabled()) return;
      syncDeadline();
      if (mine!==transaction || !enabled()) return;
      const next=response.headers.get("X-QR-Publication");
      if (!next || response.headers.get("X-QR-Subject")!==subjectBinding ||
          data.kind!==snapshot.kind || data.name!==snapshot.name || data.company!==snapshot.company) {
        endLookup("The selected report has changed. Open it again to continue.");return;
      }
      failures=0;
      if (blocked() || (!explicit && !safeToReplace())) {
        updateBar.hidden=false;
      } else {
        applyUpdate(data,response,explicit);
      }
    } catch(err) {
      if (mine!==transaction || err.name==="AbortError") return;
      if ([401,403,404,412].includes(err.status)) {
        endLookup("The selected report is no longer available in this session. Please open it again.");return;
      }
      if (pendingRevision) updateBar.hidden=false;
      failures=Math.min(failures+1,2);
      if (explicit) status("The update is temporarily unavailable. Your current report is still open.",true);
    } finally {
      clearTimeout(deadline);
      if (updateRequest===controller) {updateRequest=null;scheduleCheck(30000*2**failures);}
    }
  }
  applyButton?.addEventListener("click",()=>checkUpdate(true));
  window.addEventListener("online",hint);
  window.addEventListener("offline",()=>{clearTimeout(updateTimer);updateRequest?.abort();});
  document.addEventListener("close",()=>{if (pendingRevision) hint();},true);
  async function lookup(event) {
    event?.preventDefault();
    if (personal) identity.value = stripBadgePadding(identity.value);
    const value = identity.value;
    if (!value || !form.reportValidity()) return;
    renewDeadline();
    if (transaction) transaction.abort();
    stopUpdates();
    stopCamera();
    transaction = new AbortController();
    clearIdentity();
    const mine = transaction; selection=value; pdfFiles.clear(); pdfRequests.clear();
    form.setAttribute("aria-busy","true"); form.querySelector("[type=submit]").disabled=true;
    identity.removeAttribute("aria-invalid");
    status("Opening report…", false, "loading");
    try {
      const response=await fetch(...endpoint(false));
      const data=await json(response);
      if (mine === transaction) syncDeadline();
      if (mine !== transaction) return;
      render(data); startUpdates(response); identity.value=""; status();
    } catch (err) {
      if (mine !== transaction || err.name === "AbortError") return;
      selection=""; clearIdentity(); $("hero-count").textContent=""; $("hero-label").textContent=""; $("report-body").replaceChildren(); $("report-subtitle").textContent="";
      if (err.status === 400 || err.status === 404) {
        delete form.dataset.scan;
        identity.setAttribute("aria-invalid", "true");
        identity.focus({preventScroll:true});
      }
      status(err.message,true);
    } finally {
      if (mine === transaction) {
        form.removeAttribute("aria-busy");
        form.querySelector("[type=submit]").disabled = !personal && !identity.value;
      }
    }
  }
  form.addEventListener("submit",lookup);
  function onHirePrintout(r) {
    const sheet=el("section");
    sheet.id="onhire-print";
    const header=el("header");
    const brand=el("p","print-brand","COATES  /  MMG Dugald River");
    brand.append(el("small","print-credit","Report design © 2026 Andrew Fisher. All rights reserved."));
    header.append(brand,
      el("h1","",r.name), el("h2","",personal ? "Worker on-hire report" : "Company on-hire report"));
    const identityLine=personal ? [r.company, r.assigned_number && "Badge no. "+r.assigned_number].filter(Boolean) : [];
    header.append(el("p","", [...identityLine, rentalSnapshot(r)].join(" · ")));
    const groups=personal ? r.hires : holderGroups(r);
    if (personal) {
      const use=storeFrequency(r.store_frequency,"print");
      if (use) header.append(use);
    } else if (groups.some(g=>!g.unconfirmed && g.storeFrequency?.active_days>0)) {
      header.append(el("p","print-use-key","Store use counts recorded operating days this shutdown. The average gap is measured between those days."));
    }
    sheet.append(header);

    const total=groups.reduce((sum,g)=>sum+g.items.length,0);
    if (total) {
      const plan=finalReturnPlan(r,true);
      if (plan) sheet.append(el("p","print-deadline",[plan.heading,...plan.shifts,plan.departure].join(" · ")));
      const count=el("p","print-count",units(total,"asset")+" still to return");
      sheet.append(count);
      const table=el("table");
      const head=table.createTHead().insertRow();
      const labels=["Equipment","Asset reference","Issued (AEST)"];
      if (!personal) labels.unshift("Worker");
      for (const label of labels) head.append(el("th","",label));
      const body=table.createTBody();
      const handback=window.MMGFinalHandback;
      const state=r.return_instruction && handback?.state(r.return_instruction,r.coverage?.rental_asat || r.asat,Date.now());
      let marked=false;
      for (const group of groups) {
        for (const [index,asset] of group.items.entries()) {
          const row=body.insertRow();
          if (!personal) {
            const worker=row.insertCell();
            worker.textContent=group.name;
            const use=index===0 && !group.unconfirmed && storeFrequency(group.storeFrequency,"holder-print");
            if (use) worker.append(use);
          }
          row.insertCell().textContent=personal ? group.name : asset.name || "Equipment";
          row.insertCell().textContent=asset.mmg_owned || asset.mmg_barcode
            ? asset.mmg_barcode || "MMG reference not recorded" : asset.item || "Number unavailable";
          const issued=row.insertCell();
          const held=heldBeyondDay(r,asset);
          issued.textContent=issueStamp(asset)+(held ? "*" : "");
          if (held) marked=true;
        }
      }
      if (marked) count.append(" · * Held over 24 hours at this snapshot.");
      if (state?.stale) {
        const source=state.snapshotLabel ? "The rental list predates this shift." : "Rental snapshot time unavailable.";
        header.append(el("p","",source+" Confirm current holdings with the tool store."));
      }
      sheet.append(table);
    } else {
      const clear=r.hire_count===0 && (r.asat || r.coverage?.rental_asat);
      sheet.append(el("p","print-count",clear ? "No outstanding equipment at this snapshot." :
        "Return balance unavailable. Check with the tool store."));
    }
    return sheet;
  }
  $("print").addEventListener("click",() => window.print());
  window.addEventListener("beforeprint",() => {
    syncDeadline();
    window.QRHandover?.closePhoto?.();
    if (!snapshot || printing) return;
    if (idleDialog.open) idleDialog.close();
    document.body.append(onHirePrintout(snapshot));
    document.body.classList.add("printing-onhire");
    printing = true;
    clearTimeout(idleTimer);
  });
  window.addEventListener("afterprint",() => {
    document.body.classList.remove("printing-onhire");
    $("onhire-print")?.remove();
    if (!printing) return;
    printing = false;
    renewDeadline();
  });
  function fileInfo(documentType = "report") {
    if (documentType === "returns") return {name:"mmg-company-shift-returns.pdf",title:(snapshot?.name || "MMG") + " · end-of-shift return list"};
    const label = personal ? "personal" : "company";
    return {name:"mmg-"+label+"-on-hire-report.pdf", title:personal ? "My MMG tool-store report" : "MMG company on-hire report"};
  }
  async function getPDF(documentType = "report") {
    if (!snapshot || !selection) throw new Error("Open your report first.");
    updateHandback();
    if (pdfFiles.has(documentType)) return pdfFiles.get(documentType);
    if (pdfRequests.has(documentType)) return pdfRequests.get(documentType);
    const mine=transaction, phase=handbackPhase;
    const request=(async () => {
      const response=await fetch(...endpoint(true,documentType));
      if (!response.ok) {
        try {
          await json(response);
        } catch (error) {
          if (mine===transaction && (error.status===403 || error.status===404 || error.code==="subject_changed")) {
            endLookup("The selected report is no longer available in this session. Please open it again.");
          } else if (mine===transaction && (error.status===409 || error.status===412)) {
            pendingRevision="changed";
            updateBar.hidden=false;
            hint();
          }
          throw error;
        }
      }
      const blob=await response.blob();
      if (await blob.slice(0,5).text() !== "%PDF-") throw new Error("The PDF is unavailable. Try again or use Print.");
      if (mine === transaction) syncDeadline();
      if (mine !== transaction) throw new DOMException("Report closed","AbortError");
      if (phase !== handbackPhase) throw new Error("The shift changed. Select the PDF again for the latest return instructions.");
      pdfFiles.set(documentType,blob); return blob;
    })();
    pdfRequests.set(documentType,request);
    try {return await request;} finally {if (pdfRequests.get(documentType)===request) pdfRequests.delete(documentType);}
  }
  function download(blob,documentType) {
    const url=URL.createObjectURL(blob);
    const link=el("a");link.download=fileInfo(documentType).name;link.href=url;
    document.body.append(link);link.click();link.remove();
    setTimeout(() => URL.revokeObjectURL(url),1500);
  }
  async function saveFile(documentType) {
    const mine = transaction;
    status("Preparing PDF…");
    try {
      const blob = await getPDF(documentType);
      if (mine !== transaction) return;
      download(blob,documentType);
      status("PDF ready. Use your browser’s downloads or save menu to keep it.");
    } catch(err) {if(mine === transaction && err.name !== "AbortError") status(err.message,true);}
  }
  $("save").addEventListener("click",()=>saveFile("report"));
  const pdfFile=(blob,documentType) => new File([blob],fileInfo(documentType).name,{type:"application/pdf"});
  async function sendDialog(email,documentType="report") {
    dialogDocument=documentType;
    const mine=++dialogGeneration;
    $("send-title").textContent=documentType==="returns" ? "Email the return list" : email ? "Email this PDF" : "Share this PDF";
    $("send-status").textContent="Preparing PDF…";
    $("native-share").hidden=true;$("dialog-save").disabled=true;$("email-draft").hidden=true;
    dialog.showModal();
    try {
      const blob=await getPDF(documentType);
      if (!dialog.open || mine !== dialogGeneration) return;
      let native=false;
      try {native=!!(navigator.share && navigator.canShare?.({files:[pdfFile(blob,documentType)]}));} catch(_) {}
      $("native-share").hidden=!native;
      $("native-share").textContent=email ? "Choose email app" : "Share PDF";
      $("dialog-save").disabled=false;
      $("email-draft").hidden=!email;
      const message=finalReturnMessage(snapshot);
      $("email-draft").href="mailto:?subject="+encodeURIComponent(fileInfo(documentType).title)+
        (message.length ? "&body="+encodeURIComponent([rentalSnapshot(snapshot),...message].join("\n\n")) : "");
      $("send-status").textContent=email
        ? (native ? "Choose your email app to attach the PDF, or save the file and attach it to an email draft." : "Save the PDF, open an email draft, then attach the saved file before sending.")
        : (native ? "Choose an app to share the PDF, or save a copy." : "Save the PDF, then share the file from your downloads.");
    } catch(err) {if (mine===dialogGeneration && err.name!=="AbortError") $("send-status").textContent=err.message;}
  }
  $("share").addEventListener("click",() => sendDialog(false));
  $("email").addEventListener("click",() => sendDialog(true));
  $("close-dialog").addEventListener("click",() => dialog.close());
  dialog.addEventListener("close",() => {dialogGeneration++;});
  $("dialog-save").addEventListener("click",()=> {const blob=pdfFiles.get(dialogDocument);if(blob)download(blob,dialogDocument);});
  $("native-share").addEventListener("click",async () => {
    const pdf=pdfFiles.get(dialogDocument);if (!pdf) return;
    const mine = dialogGeneration;
    const message=finalReturnMessage(snapshot);
    try {await navigator.share({files:[pdfFile(pdf,dialogDocument)],title:fileInfo(dialogDocument).title,
      ...(message.length ? {text:[rentalSnapshot(snapshot),...message].join("\n\n")} : {})});}
    catch(err){if(mine === dialogGeneration && err.name!=="AbortError")$("send-status").textContent="Your device could not share the PDF. Save it and attach the file in your preferred app.";}
  });
  function stopCamera() {
    scanGeneration++;
    clearTimeout(scanTimer);
    if (media) {
      media.getTracks().forEach(track => track.stop());
      media = null;
    }
    if (personal) {
      $("preview").pause();
      $("preview").srcObject = null;
      const box = $("scan-box");
      box.hidden = true;
      delete box.dataset.live;
      $("camera").setAttribute("aria-expanded", "false");
    }
  }
  function loadBarcodeLibrary() {
    if (!decoderRequest) {
      decoderRequest = new Promise((resolve, reject) => {
        const script = document.createElement("script");
        script.src = "badge_zxing.js";
        script.onload = () => resolve(window.ZXing);
        script.onerror = () => {
          decoderRequest = null;
          script.remove();
          reject(new Error("Could not load the barcode reader."));
        };
        document.head.append(script);
      });
    }
    return decoderRequest;
  }
  const barcodeFormats = ["code_128", "code_39", "ean_13", "ean_8", "qr_code"];
  async function nativeBarcodeReader() {
    try {
      if (!window.BarcodeDetector) return null;
      const available = await window.BarcodeDetector.getSupportedFormats();
      if (barcodeFormats.every(format => available.includes(format))) {
        return new window.BarcodeDetector({formats: barcodeFormats});
      }
    } catch (_) { /* The locally bundled decoder also handles these formats. */ }
    return null;
  }
  async function localBarcodeReader() {
    const library = await loadBarcodeLibrary();
    const reader = new library.MultiFormatReader();
    reader.setHints(new Map([
      [library.DecodeHintType.POSSIBLE_FORMATS, barcodeFormats.map(format => library.BarcodeFormat[format.toUpperCase()])],
      [library.DecodeHintType.TRY_HARDER, true]
    ]));
    const canvas = document.createElement("canvas");
    const context = canvas.getContext("2d", {willReadFrequently: true});
    return function readFrame(video) {
      const scale = Math.min(1, 1280 / Math.max(video.videoWidth, video.videoHeight));
      const width = Math.max(1, Math.round(video.videoWidth * scale));
      const height = Math.max(1, Math.round(video.videoHeight * scale));
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
      }
      context.drawImage(video, 0, 0, width, height);
      const source = new library.HTMLCanvasElementLuminanceSource(canvas);
      try {
        const result = reader.decodeWithState(new library.BinaryBitmap(new library.HybridBinarizer(source)));
        return result.getText();
      } catch (_) {
        return ""; // An empty, blurred or moving frame is normal between reads.
      }
    };
  }
  function stripBadgePadding(value) {
    return value.replace(/^ +| +$/g, "");
  }
  function scannedBarcode(raw) {
    if (typeof raw !== "string") return "";
    const value = stripBadgePadding(raw);
    if (!value || value.length > identity.maxLength || value !== value.trim()
        || /[\u0000-\u001f\u007f-\u009f]/u.test(value)
        || /^(?:[a-z][\w+.-]*:|[\\/]{2}|www\.)/i.test(value)) return "";
    return value;
  }
  function useManualEntry(message) {
    stopCamera();
    status(message, true);
    identity.focus();
  }
  async function startCamera() {
    renewDeadline();
    stopCamera();
    status("");
    const mine = scanGeneration;
    const view = $("preview");
    $("scan-box").hidden = false;
    $("camera").setAttribute("aria-expanded", "true");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: false, video: {facingMode: {ideal: "environment"}, width: {ideal: 1280}, height: {ideal: 720}}
      });
      if (mine !== scanGeneration) {stream.getTracks().forEach(track => track.stop()); return;}
      media = stream;
      view.srcObject = stream;
      await view.play();
      if (mine !== scanGeneration) return;
      $("scan-box").dataset.live = "true";
      let detector = await nativeBarcodeReader();
      let readFrame = detector ? null : await localBarcodeReader();
      let prior = "";
      async function tick() {
        if (mine !== scanGeneration) return;
        try {
          if (view.readyState >= 2 && view.videoWidth && view.videoHeight) {
            let values = [];
            if (detector) {
              try {
                values = [...new Set((await detector.detect(view)).map(hit => hit.rawValue))];
              } catch (_) {
                detector = null;
                readFrame = await localBarcodeReader();
              }
            }
            if (mine !== scanGeneration) return;
            if (readFrame) values = [readFrame(view)];
            const value = values.length === 1 ? scannedBarcode(values[0]) : "";
            if (value && value === prior) {
              stopCamera();
              identity.value = value;
              identity.removeAttribute("aria-invalid");
              form.dataset.scan = "read";
              identity.focus();
              status("Barcode read. Check the number, then select View my report.", false, "confirmed");
              return;
            }
            if (values.length > 1) status("Hold one barcode inside the frame.");
            else if (values[0] && !value) status("Scan your assigned barcode number.");
            prior = value;
          }
          scanTimer = setTimeout(tick, 220);
        } catch (_) {
          if (mine === scanGeneration) {
            useManualEntry("The scanner could not read this barcode. Enter your assigned barcode number.");
          }
        }
      }
      if (mine === scanGeneration) await tick();
    } catch (_) {
      if (mine === scanGeneration) {
        useManualEntry("Camera unavailable. Allow camera access or enter your assigned barcode number.");
      }
    }
  }
  if (personal) {
    form.querySelector("[type=submit]").disabled = false;
    $("camera").hidden=!(window.isSecureContext && navigator.mediaDevices?.getUserMedia);
    $("camera").addEventListener("click",startCamera);
    function closeScanner() {
      stopCamera();
      $("camera").focus();
    }
    $("stop-scan").addEventListener("click", closeScanner);
    form.addEventListener("keydown", event => {
      if (event.key === "Escape" && !$("scan-box").hidden) {
        event.preventDefault();
        closeScanner();
      }
    });

  } else {companies();$("retry-companies").addEventListener("click",companies);}
  document.addEventListener("visibilitychange", () => {
    $("report").classList.toggle("report-tab-hidden",document.hidden);
    if (document.hidden) {stopCamera();clearTimeout(updateTimer);clearTimeout(handbackTimer);updateRequest?.abort();}
    syncDeadline();
    if (!document.hidden) {updateHandback();hint();}
  });
  window.addEventListener("focus",()=>{syncDeadline();hint();});
  window.addEventListener("pagehide", () => endLookup());
  window.addEventListener("pageshow", event => {if (event.persisted) endLookup("Screen cleared.");});
  window.addEventListener("popstate", () => {if (expiresAt) endLookup("Screen cleared.");});
})();
