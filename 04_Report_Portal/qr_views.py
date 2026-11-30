"""Scoped MyGear HQ shells. Job data is fetched only after report selection."""

import os
from pathlib import Path

from portal_design import DESIGN_META
from mobile_brand import ICON_LINKS
from qr_brand import ACCESS_SURFACE_CSS, WORDMARK_CSS, lockup
from qr_palette import STOCK_PALETTE_CSS


def page(scope, *, barcode_ready=True, job_dir=None, story_preview=False):
    if scope not in ("company", "personal"):
        raise ValueError("Unknown report scope")
    personal = scope == "personal"
    job = Path(job_dir) if job_dir is not None else Path(os.environ.get("DATA_DIR", "/data")) / "job"
    brand = lockup("mmg-logo.png" if (job / "logo.png").is_file() else None, compact=True)
    fonts = job / "kit" / "_fonts"
    font_class = "job-font" if all((fonts / f"Inter-{w}.ttf").is_file() for w in ("Regular", "Bold")) else ""
    title = "Personal on-hire report" if personal else "Company on-hire report"
    trail = "Personal report" if personal else "Company report"
    entry_heading = title
    intro = ("Use your own barcode to see the gear on your card, your returns and your shutdown history."
             if personal else "Choose your company to see its current gear, asset numbers and shutdown history.")
    fields = ('''<label for="identity">Scan or enter your assigned barcode number</label>
        <input id="identity" type="text" required maxlength="256" autocomplete="off"
               aria-describedby="message" autocapitalize="off" autocorrect="off" spellcheck="false" placeholder="Enter your barcode number">
        <div class="form-actions"><button class="primary" type="submit" disabled>View my report</button>
        <button id="camera" type="button" aria-controls="scan-box" aria-expanded="false" hidden>Scan barcode</button></div>
        <div id="scan-box" hidden><div class="scan-feed"><video id="preview" aria-label="Barcode camera preview" playsinline muted></video><span class="scan-frame" aria-hidden="true"></span></div>
        <p>Hold your barcode inside the frame.</p>
        <button id="stop-scan" type="button">Close camera</button></div>'''
        if personal else '''<label for="identity">Company</label>
        <select id="identity" required disabled aria-describedby="message"><option value="">Loading companies…</option></select>
        <div class="form-actions"><button class="primary" type="submit" disabled>View on-hire report</button>
        <button id="retry-companies" type="button" hidden>Retry company list</button></div>''')
    if not (personal and not barcode_ready):
        fields += ('<div id="lookup-feedback"><p id="message" class="message" role="status" '
                   'aria-live="polite" aria-atomic="true"></p></div>'
                   '<p class="privacy-note">Choose Finish and clear when you’re done. '
                   'This screen clears after 5 minutes without activity.</p>'
                   '<button type="button" id="clear-entry" hidden>Finish and clear</button>')
    setup = personal and not barcode_ready
    form_title = "Your worker barcode" if personal else "Company selection"
    if setup:
        form_title = "Worker access"
        intro = "Worker barcode access is being set up. Please ask the tool store."
        fields = '<button type="button" id="refresh">Refresh availability</button>'
    if story_preview and not setup:
        entry_heading = "Your gear at Dugald River" if personal else "Your crew’s gear at Dugald River"
        intro = ("Find the tools on your card, see your latest returns and get ready for handback."
                 if personal else "See what the crew has returned and find the gear still with each worker.")
        form_title = "Open your report" if personal else "Open your company report"
    balance = '''<div class="direction-primary">
<strong id="hero-count" class="direction-count"></strong><span id="hero-label" class="direction-note"></span></div>'''
    audience = "worker" if personal else "company"
    heading = '<h1 id="report-heading" tabindex="-1"></h1>'
    if personal:
        heading = f'<div class="worker-identity">{heading}<span id="assigned-number" hidden></span></div>'
    preview_layout = f' class="qr-story-preview" data-story-scope="{audience}"' if story_preview else ""
    preview_assets = ('<link rel="stylesheet" href="qr_story_preview.css">'
                      '<script defer src="qr_story_playback.js"></script>'
                      '<script defer src="qr_story_preview.js"></script>') if story_preview else ""
    if story_preview and not personal:
        preview_assets += '<script defer src="qr_story_equipment.js"></script>'

    return f'''<!doctype html>
<html lang="en-AU"{preview_layout}><head><meta charset="utf-8">{DESIGN_META}
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
{ICON_LINKS}
<meta name="theme-color" content="#101419"><meta name="referrer" content="no-referrer">
<meta name="robots" content="noindex,nofollow"><title>{title} · MyGear HQ</title>
<link rel="stylesheet" href="qr_report.css"><link rel="stylesheet" href="qr_direction.css">
<link rel="stylesheet" href="qr_item_query.css"><link rel="stylesheet" href="qr_handover.css">
<style>{STOCK_PALETTE_CSS}
{ACCESS_SURFACE_CSS}{WORDMARK_CSS}</style>{preview_assets}
<script defer src="qr_motion.js"></script><script defer src="qr_item_query.js"></script>
<script defer src="qr_handover.js"></script><script defer src="qr_store_story.js"></script>
<script defer src="final_handback.js"></script><script defer src="qr_report.js"></script></head>
<body class="hq-shell {font_class}" data-scope="{scope}" data-setup="{int(setup)}">
<a class="skip screen-only" href="#main">Skip to content</a>
<header class="brandbar hq-topbar"><div class="frame top in">
<a class="hq-brand" href="#main" aria-label="MyGear HQ and MMG, skip to report">{brand}</a>
<div class="job hq-site"><span class="account"><b>COATES</b><small>Tool store</small></span><span class="jn">Dugald River</span></div>
</div></header>
<main id="main" class="frame wrap hq-main" tabindex="-1">
<nav class="crumbs screen-only" aria-label="Report location"><span>Dugald River</span><span class="sep" aria-hidden="true">/</span>
<span>{trail}</span><span class="sep" aria-hidden="true">/</span><span id="trail-current" aria-current="page">Lookup</span></nav>
<section id="lookup" class="entry-card hq-entry"><header class="ch intro hq-access-title"><p class="eyebrow">Coates tool store</p>
<h1>{entry_heading}</h1><p class="lede">{intro}</p></header>
<form id="lookup-form" class="lookup-readout readout hq-surface" aria-labelledby="lookup-title" autocomplete="off">
<h2 class="readout-head" id="lookup-title" tabindex="-1">{form_title}</h2><div class="form-fields">{fields}</div></form>
<noscript>Enable JavaScript to open this report.</noscript></section><div id="report-feedback"></div>
<div id="report-update" class="screen-only" hidden role="status">Updated figures are available. <button id="apply-report-update" type="button">Update report</button></div>
<article id="report" hidden><header class="ch report-head"><div class="hero-copy">
<p class="eyebrow">{'Your time at MMG Dugald River' if personal else 'Company record · MMG Dugald River'}</p>
<div class="report-identity-row">{heading}<a id="name-rating" class="name-rating" href="#return-rating"></a><span id="person-shift"></span></div>
{balance}<p class="lede" id="report-subtitle"></p></div>
</header>
<div class="report-tools direction-tools"><nav class="actions" aria-label="Report actions">
<button id="print" type="button">Print</button><button id="save" type="button">Save to phone</button>
<button id="email" type="button">Send by email</button>
</nav><button type="button" id="reset">Finish and clear</button></div>
<div id="report-body"></div>
<details id="story-drawer"><summary>Shutdown story and return history</summary>
<nav id="section-nav" class="record-links screen-only" aria-label="Report sections"></nav>
<div class="direction-summary"><div class="direction-instrument" id="direction-instrument"></div>
<div class="direction-strap" id="direction-strap"></div></div><div id="story-body"></div></details>
<div class="finish-actions screen-only"><button id="share" type="button">Share PDF</button><button id="finish-report" type="button">Finish and clear</button></div></article>
</main><footer class="frame foot hq-footer"><p id="pull">SiteIQ pull time available with the report.</p>
<p>Created by Andrew Fisher</p>
<small>Report design © 2026 Andrew Fisher. All rights reserved.</small></footer>
<dialog id="idle-dialog" role="alertdialog" aria-labelledby="idle-title" aria-describedby="idle-description">
<h2 id="idle-title">Still using this screen?</h2><p id="idle-description">Your details will clear within a minute.</p>
<div class="dialog-actions"><button id="keep-open" class="primary" type="button" autofocus>Keep open</button>
<button id="finish-idle" type="button">Finish and clear</button></div></dialog>
<dialog id="send-dialog" aria-labelledby="send-title"><div class="dialog-head"><h2 id="send-title">Share PDF</h2>
<button id="close-dialog" type="button" aria-label="Close"></button></div>
<p id="send-status" role="status"></p><div class="dialog-actions">
<button id="native-share" class="primary" type="button" hidden>Choose an app</button>
<button id="dialog-save" type="button" disabled>Save PDF</button>
<a id="email-draft" class="button" hidden>Open email draft</a>
</div></dialog>
<dialog id="worker-shift-dialog" class="screen-only" aria-labelledby="worker-shift-title">
<div class="dialog-head"><h2 id="worker-shift-title">Shift details</h2><button type="button" id="close-worker-shift" autofocus>Close</button></div>
<div id="worker-shift-evidence"></div></dialog>
<dialog id="product-photo-dialog" class="screen-only" aria-labelledby="product-photo-title">
<div class="dialog-head"><h2 id="product-photo-title"></h2><button type="button" id="close-product-photo" autofocus>Close</button></div>
<div class="product-photo-stage"></div></dialog></body></html>'''
