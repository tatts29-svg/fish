"use strict";

(() => {
  let active = null;

  function element(tag, label) {
    const node = document.createElement(tag);
    if (label) node.textContent = label;
    return node;
  }

  function control(parent, label, key, handler, primary = false) {
    const node = element("button",label);
    node.type = "button";
    node.className = primary ? "btn" : "btn ghost";
    node.setAttribute("data-report-" + key, "");
    node.addEventListener("click",handler);
    parent.append(node);
    return node;
  }

  function link(parent, label, key, href) {
    const node = element("a",label);
    node.className = "btn ghost";
    node.setAttribute("data-report-" + key, "");
    node.href = href;
    parent.append(node);
    return node;
  }

  function save(file) {
    const anchor = element("a");
    anchor.href = file.url;
    anchor.download = file.name;
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
  }

  function dispose(restoreFocus) {
    if (!active) return;
    const {dialog, request, file, trigger, frame} = active;
    active = null;
    request.abort();
    frame?.remove();
    if (dialog.open) dialog.close();
    dialog.remove();
    // A browser download or a separate PDF viewer may still be opening the file.
    if (file) setTimeout(() => URL.revokeObjectURL(file.url), 60000);
    if (restoreFocus && trigger?.isConnected) trigger.focus();
  }

  function printFile(session, actions, status) {
    const viewer = link(actions,"Open PDF to print","open",session.file.url);
    viewer.target = "_blank";
    viewer.rel = "noopener";
    status.textContent = "Opening the print dialog. You can also open the PDF and select Print in your viewer.";
    const frame = element("iframe");
    frame.title = "Printable report";
    frame.tabIndex = -1;
    frame.setAttribute("aria-hidden","true");
    frame.className = "oh-print-pdf";
    frame.addEventListener("load", () => {
      if (active !== session) return;
      try { frame.contentWindow.print(); }
      catch (_) { status.textContent = "Open the PDF and select Print in your viewer."; }
    }, {once:true});
    session.frame = frame;
    frame.src = session.file.url;
    document.body.append(frame);
  }

  function emailFile(session, actions, status, title) {
    const file = session.file;
    let shareFile;
    try {
      const candidate = new File([file.blob],file.name,{type:"application/pdf"});
      if (navigator.share && navigator.canShare?.({files:[candidate]})) shareFile = candidate;
    } catch (_) { /* This device supports the download-and-attach flow. */ }
    if (shareFile) {
      const share = control(actions,"Choose email app","share",async () => {
        share.disabled = true;
        try { await navigator.share({files:[shareFile],title}); }
        catch (err) {
          if (active === session && err.name !== "AbortError")
            status.textContent = "Save the PDF and attach it to your email draft.";
        } finally { if (active === session) share.disabled = false; }
      },true);
    }
    status.textContent = shareFile
      ? "Choose your email app to attach the PDF. You can also save it and attach it to a draft."
      : "Save the PDF, open an email draft, then attach the saved file before sending.";
    control(actions,"Save PDF","save",() => save(file),!shareFile);
    const draft = link(actions,"Open email draft","mail","mailto:?subject=" + encodeURIComponent(title));
    draft.title = "Attach the saved PDF to this draft";
  }

  function filename(response, subject) {
    const header = response.headers.get("Content-Disposition") || "";
    const match = header.match(/\bfilename="([^"]+)"/i);
    if (match && /^[A-Za-z0-9][A-Za-z0-9_. -]*\.pdf$/i.test(match[1])) return match[1];
    const label = subject.replace(/[^a-z0-9 ._-]+/gi," ").trim().slice(0,70);
    return (label || "MMG") + " - on-hire report.pdf";
  }

  async function open({scope,company,worker,items,action,trigger}) {
    if (!["print","save","email"].includes(action) || !["company","worker"].includes(scope)) return;
    dispose(false);
    const subject = scope === "company" ? company : worker;
    const title = subject + " · MMG " + (scope === "company" ? "company on-hire report" : "personal tool store report");
    const verb = {print:"Print",save:"Save",email:"Email"}[action];
    const dialog = element("dialog");
    dialog.id = "oh-report-dialog";
    dialog.setAttribute("aria-labelledby","oh-report-heading");
    const top = element("div");
    top.className = "oh-report-top";
    const heading = element("h3",verb + " " + scope + (action === "print" ? " on-hire report" : " report"));
    heading.id = "oh-report-heading";
    top.append(heading);
    const close = control(top,"Close","close",() => dispose(true));
    const caption = element("p",scope === "worker" ? worker + " · " + company : company);
    caption.className = "oh-report-scope";
    const status = element("p","Preparing PDF…");
    status.setAttribute("role","status");
    const actions = element("div");
    actions.className = "oh-report-actions";
    dialog.append(top,caption,status,actions);
    const session = {dialog,trigger,request:new AbortController()};
    active = session;
    dialog.addEventListener("cancel",event => {
      event.preventDefault();
      if (active === session) dispose(true);
    });
    dialog.addEventListener("close",() => {if (active === session) dispose(true);});
    document.body.append(dialog);
    dialog.showModal();
    close.focus();
    const body = JSON.stringify(scope === "worker" ? {scope,company,worker,items} : {scope,company});
    let preparing = false;
    async function prepare() {
      if (active !== session || preparing) return;
      preparing = true;
      actions.replaceChildren();
      status.setAttribute("role","status");
      status.textContent = "Preparing PDF…";
      let retryable = false;
      try {
        // A connection may fail while receiving the response body as well as before its headers.
        retryable = true;
        const endpoint = action === "print" ? "/staff/onhire/print.pdf" : "/staff/onhire/report.pdf";
        const response = await fetch(endpoint,{
          method:"POST",headers:{"Content-Type":"application/json","X-Portal":"1"},
          credentials:"same-origin",cache:"no-store",signal:session.request.signal,body
        });
        if (!response.ok) {
          retryable = response.status >= 500 || response.status === 408 || response.status === 429;
          const details = await response.json().catch(() => ({}));
          const fallback = response.status === 401 || response.status === 403
            ? "Sign in to the site portal again to open this report." : "The report could not be prepared.";
          throw new Error(typeof details.error === "string" ? details.error : fallback);
        }
        const blob = await response.blob();
        retryable = false;
        if (await blob.slice(0,5).text() !== "%PDF-") throw new Error("The PDF could not be opened. Sign in again and retry.");
        if (active !== session) return;
        session.file = {blob,url:URL.createObjectURL(blob),name:filename(response,subject)};
        if (action === "email") emailFile(session,actions,status,title);
        else if (action === "print") printFile(session,actions,status);
        else {
          save(session.file);
          status.textContent = "PDF ready. Check your browser’s downloads or save menu.";
          control(actions,"Save PDF again","save",() => save(session.file));
        }
      } catch (err) {
        if (active === session && err.name !== "AbortError") {
          status.textContent = err instanceof TypeError ? "Could not reach the portal. Check your connection and retry." : err.message;
          status.setAttribute("role","alert");
          if (retryable) control(actions,"Retry","retry",() => {close.focus(); prepare();},true);
        }
      } finally {
        preparing = false;
      }
    }
    await prepare();
  }

  window.addEventListener("pagehide",() => dispose(false));
  window.MMGOnhireReportActions = Object.freeze({open});
})();
