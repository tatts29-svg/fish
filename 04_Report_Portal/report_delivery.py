"""Serve a small web edition of the standalone report, retaining its original pictures."""
import base64
import binascii
import gzip
import hashlib
import os
import re
from datetime import datetime
from functools import cached_property
from pathlib import Path
from html import escape
from threading import Lock

try:
    import brotli
except ImportError:  # Minimal/offline installations can still serve gzip.
    brotli = None

import upload_receipt
import qr_product_art
import inspection_photos
import shutdown_invoice
from stocktake_store import QUEENSLAND, report_version
from portal_design import upgrade_saved_dashboard
from mmg_overview_assets import attach as attach_mmg_overview
from mobile_brand import web_report_html
from qr_brand import PORTAL_MASTHEAD_CSS, portal_masthead, public_mmg_logo

# This web-only enhancement contains presentation code. The signed-in staff
# request retrieves the current authorised values separately from cached HTML.
_WORKER_LABELS = (b'<style>.staff-badge-number{display:inline-block;margin-inline-start:.35em;'
                  b'font:600 .78rem/1.4 Inter,system-ui,sans-serif;font-variant-numeric:tabular-nums;'
                  b'color:var(--mu);overflow-wrap:anywhere}</style><script>'
                  + Path(__file__).with_name('staff_worker_labels.js').read_bytes() + b'</script>')

def _inspection_tag_guide(page):
    """Describe counted Coates equipment and the shutdown-opening colour separately from inspection results."""
    heading = b'<h3>Tested by Coates</h3><div class="sub" id="tg-sub">'
    head = page.find(heading, 0, page.find(b'</main>'))
    if head < 0:
        return page
    # The dashboard runtime follows both the text/plain and older inline data snapshots.
    start = page.rfind(b'\nconst TG=D.tagged.colour,')
    end = page.find(b'</script>', start)
    if start < head or end < 0:
        return page
    guide = 'Coates inspection tag guide'
    policy = ('Coates tests its electrical gear and inspects its rigging, lifting and fall-arrest gear. '
              'The counts below group assets by equipment type. Check the asset’s inspection record for its result.')
    periods = 'Dec to Feb red, Mar to May green, Jun to Aug blue, Sep to Nov yellow.'
    legend = '${tgd(1)} = quarter colour guide, ${esc(TG.name.toLowerCase())} (${esc(TG.span)}).'
    replacements = (
        ('Tested by Coates · ${TG.name.toLowerCase()} tag, ${TG.span}',
         'Quarter colour guide · ${TG.name.toLowerCase()} (${TG.span}). Check the asset inspection record for its result.'),
        ('${esc(TG.name)} tag · tested ${esc(TG.span)}', '${esc(TG.name)} · quarter colour guide (${esc(TG.span)})'),
        ('} items carry a test tag', '} items in the inspection categories'),
        ('${tgd(1)} = tested by Coates, ${esc(TG.name.toLowerCase())} tag (${esc(TG.span)}).', legend),
        ("Coates electrical gear and rigging, lifting and fall-arrest gear is tested by Coates and carries this quarter's tag colour.", policy),
        ('aria-label="${esc(C.name)} test tag"', 'aria-label="Shutdown-opening quarter colour: ${esc(C.name)}, ${esc(C.span)}"'),
        ('>TESTED</text>', '>QUARTER</text>'),
        ('>BY COATES</text>', '>COLOUR</text>'),
        ('${g.out} out with crews now · all tagged ${esc(C.name.toLowerCase())}', '${g.out} out with crews now'),
        ('${esc(C.name)} tag</div>', '${esc(C.name)} at shutdown opening</div>'),
        ("['Tested by Coates','Coates electrical gear, and rigging, lifting and fall-arrest gear, is tested by Coates "
         + r"and carries the quarter\'s tag colour: " + periods + "']",
         "['" + guide + "','Quarter colours follow the Coates schedule. " + periods +
         " Use the asset inspection record for individual results.']"),
    )
    runtime = page[start:end].decode('utf-8')
    for old, new in replacements:
        runtime = runtime.replace(old, new)
    new_heading = heading.replace(b'Tested by Coates', guide.encode())
    return b''.join((page[:head], new_heading, page[head + len(heading):start], runtime.encode(), page[end:]))


def _inspection_register_tab(page):
    """Add the live register before the dashboard discovers its navigation sections."""
    anchor = b'<section class="view pb" id="v-sds"'
    if anchor not in page or b'id="v-registers"' in page:
        return page
    module = Path(__file__).parent
    pane = (module / "inspection_register.html").read_bytes()
    script = (module / "inspection_register.js").read_bytes()
    style = (module / "inspection_register.css").read_bytes()
    # Keep the original SDS records, controls and print layout. Only the parent
    # navigation changes. Work within the dashboard router, never the data snapshot.
    section_start = page.index(anchor)
    section_end = page.find(b'</section>', section_start)
    router_start = page.rfind(b'const views=$$(\'.view\'), tabs=')
    show = b'function show(id,quiet=false){'
    router = page.find(show, router_start) if router_start >= 0 else -1
    if section_end > section_start and router > section_end:
        route = (module / "register_sheets.js").read_bytes()
        page = page[:router] + route + b'\nfunction showReportSection(id,quiet=false){' + page[router + len(show):]
        section_end += len(b'</section>')
        sheets = page[section_start:section_end].replace(anchor, b'<section hidden id="v-sds"', 1)
        slot = b'<!-- ir-sheet-pane -->'
        if slot in pane:
            pane = pane.replace(slot, sheets, 1)
        else:
            pane = pane.replace(b'</section>', sheets + b'</section>', 1)
        page = page[:section_start] + pane + b"<script>" + script + b"</script>" + page[section_end:]
        style += (module / "register_sheets.css").read_bytes()
    else:
        page = page.replace(anchor, pane + b"<script>" + script + b"</script>" + anchor, 1)
    page = page.replace(b"</head>", b"<style>" + style + b"</style></head>", 1)
    return page.replace(b'<div id="tagged">',
                        b'<a class="ir-tooling-link noprint" href="#registers">View inspection registers</a><div id="tagged">', 1)


def _upgrade_handback_view(page):
    """Keep saved MMG registers' handback and name ratings in step with new exports."""
    gear = b'<script data-onhire-gear>'
    start = page.find(gear)
    if start < 0:
        return page
    rating_tag = b'<style data-mmg-name-ratings="4">'
    if page.find(rating_tag, 0, start) >= 0:
        return page
    end = page.find(b'</script>', start + len(gear))
    if end < 0:
        return page
    kit = Path(os.environ.get('KIT_CODE') or Path(__file__).resolve().parents[1] / '02_Onhire_Report_Kit')
    head = page[:start]
    rating_style = rating_tag + (kit / 'name_ratings.css').read_bytes() + b'</style>'
    previous_rating = br'<style data-mmg-name-ratings(?:="[23]")?>.*?</style>'
    head, upgraded = re.subn(previous_rating, lambda _: rating_style, head, count=1, flags=re.S)
    if not upgraded:
        head = head.replace(b'</head>', rating_style + b'</head>', 1)

    handback_tag = b'<script data-final-handback>'
    handback = handback_tag + (kit / 'final_handback.js').read_bytes() + b'</script>'
    if handback_tag in head:
        head = re.sub(br'<script data-final-handback>.*?</script>', lambda _: handback, head, count=1, flags=re.S)
    else:
        head += handback
    # Some historical exports combine all feature CSS in one inline style.
    # Append current handback rules so surrounding dashboard styles stay intact.
    styles = (kit / 'final_handback.css').read_bytes()
    if styles not in head:
        head = head.replace(b'</head>', b'<style>' + styles + b'</style></head>', 1)

    # The viewport observer is part of the generated dashboard script after its data.
    tail = page[end:]
    old_selector = b"const metricSelector='.tr,.meter,.cbi .m,.liquid-chart,.liquid-gauge,.liquid-range';"
    selector = old_selector[:-1] + b" + (mmgDugaldRiver ? ',.stars,.oh-gear-holder[data-aged-assets]' : '');"
    observer = tail.rfind(b"function syncVisibility()")
    pos = tail.find(old_selector, observer) if observer >= 0 else -1
    if pos >= 0:
        tail = tail[:pos] + selector + tail[pos + len(old_selector):]
    # Earlier People and drawer templates call the shared stars function directly.
    stars_start = tail.rfind(b"\nfunction stars(r, size) {")
    if stars_start >= 0:
        after_score = b"  const label = score + ' out of 5';"
        pos = tail.find(after_score, stars_start, stars_start + 500)
        if pos >= 0 and b'MMGOnHireGear?.drawStars' not in tail[stars_start:pos]:
            tail = tail[:pos] + (b"  if (window.MMGOnHireGear?.drawStars) "
                                 b"return window.MMGOnHireGear.drawStars(score,size);\n") + tail[pos:]
    return head + gear + (kit / 'onhire_gear.js').read_bytes() + tail

def _upgrade_stocktake_chart(page):
    """Apply the current team chart to MMG snapshots published before team access."""
    old_call = b'scanReview.permission(data.can_review_shifts===true);'
    call = page.rfind(old_call)
    if call < 0:
        return page
    start_marker = b'function stocktakeShiftReview('
    end_marker = b'// The stock register counts each asset or SKU once per round.'
    start = page.rfind(start_marker, 0, call)
    end = page.find(end_marker, start, call)
    tag = b'<script data-shift-trends>'
    script = page.rfind(tag, 0, start)
    script_end = page.find(b'</script>', script + len(tag), start)
    if min(start, end, script, script_end) < 0:
        return page
    kit = Path(os.environ.get('KIT_CODE') or Path(__file__).resolve().parents[1] / '02_Onhire_Report_Kit')
    template = (kit / 'showcase_page.html').read_bytes()
    new_start = template.index(start_marker)
    new_end = template.index(end_marker, new_start)
    return b''.join((page[:script + len(tag)], (kit / 'shift_trends.js').read_bytes(),
                     page[script_end:start], template[new_start:new_end], page[end:call],
                     b'scanReview.permission(data.can_review_shifts===true, data.trends);',
                     page[call + len(old_call):]))


def _upgrade_stocktake_closeout(page):
    """Refresh the register views in saved reports while preserving their submitted inventory."""
    if b"const expected=registered?.kind==='tool'?registered.expected:null;" in page:
        return page
    begin, end = b'function stocktakeShiftReview(', b'\nif(!D.stocktake)'
    start = page.rfind(begin)
    stop = page.find(end, start) if start >= 0 else -1
    if stop < 0:
        return page
    kit = Path(os.environ.get('KIT_CODE') or Path(__file__).resolve().parents[1] / '02_Onhire_Report_Kit')
    template = (kit / 'showcase_page.html').read_bytes()
    current = template.index(begin)
    return page[:start] + template[current:template.index(end, current)] + page[stop:]


def _upgrade_people_ratings(page):
    """Update the unscored worker and company views in a saved MMG report."""
    kit = page.find(b'<script data-onhire-gear>')
    start = page.find(b'\nconst V={\n', kit) if kit >= 0 else -1
    end = page.find(b'/* ---------- tabs, motion', start) if start >= 0 else -1
    if end < 0:
        return page
    views = page[start:end]
    building = b'window.MMGOnHireGear?.buildingRating?.(p.name)'
    if building in views:
        return page
    if b'window.MMGOnHireGear?.startingStar?.(p.name)' in views:
        return page[:start] + views.replace(b'window.MMGOnHireGear?.startingStar?.(p.name)', building) + page[end:]
    views = views.replace(b'<h3>${esc(n)}</h3>',
                          b"<h3>${esc(n)} ${window.MMGOnHireGear?.companyRating?.(n) || ''}</h3>", 1)
    views = views.replace(b'${stars(p.rating)}</span>', b"${stars(p.rating) || " + building + b" || ''}</span>", 1)
    for fallback in (b"'<span class=\"pp-unrated\">Not rated yet</span>'",
                     b'`<div class="ssub" style="margin-top:10px;color:var(--mu);font-size:13px">'
                     b'No returns rating yet: fewer than 5 tools on record.</div>`'):
        views = views.replace(b':' + fallback, b':(' + building + b' || ' + fallback + b')', 1)
    # Keep the rating within the worker's identity block when the saved view has
    # the matching header and action layout. Older layouts keep their own order.
    header_end = b"}</div></div></div>`+\n workerActions+rate+why+flags+"
    views = views.replace(header_end, b"}</div>${rate}</div></div>`+\n workerActions+why+flags+", 1)
    return page[:start] + views + page[end:]

def _upgrade_onhire_print_actions(page):
    """Serve the current Print action immediately on existing MMG reports."""
    tag = b'<script data-onhire-report-actions>'
    start = page.find(tag)
    if start < 0:
        return page
    start += len(tag)
    end = page.find(b'</script>', start)
    if end < 0 or page.find(b'/staff/onhire/print.pdf', start, end) >= 0:
        return page
    kit = Path(os.environ.get('KIT_CODE') or Path(__file__).resolve().parents[1] / '02_Onhire_Report_Kit')
    return page[:start] + (kit / 'onhire_report_actions.js').read_bytes() + page[end:]

# Only replace quoted image literals. Embedded typefaces, CSS and inline SVG stay intact.
_IMAGE = re.compile(rb'"data:image/(webp|jpeg|png);base64,([A-Za-z0-9+/]+=*)"')


# The showcase template and the persisted MMG reports share this masthead.
_OLD_MASTHEAD = re.compile(
    rb'(<header class="top">\s*<div class="wrap bar">\s*)'
    rb'(?:<div class="brand">COATES</div>|<!--mmg-file-brand-->[\s\S]*?<!--/mmg-file-brand-->)'
    rb'(<span class="sep" id="lsep"></span><img class="toplogo" id="toplogo" alt="[^"]*">)'
)
_REPORT_BRAND_CSS = PORTAL_MASTHEAD_CSS + """
.bar .portal-upload{display:flex;align-items:baseline;justify-content:flex-end;gap:0 .45em;
flex-wrap:wrap;line-height:1.45;color:#d1dae5;font-size:inherit}
.portal-upload-time{white-space:nowrap;font-variant-numeric:tabular-nums}
@media(max-width:620px){.bar .portal-upload{justify-content:flex-start;font-size:12px}}
@media screen and (min-width:901px){
 html:not(.static) .bar:has(.portal-masthead){height:auto;min-height:3.6rem;padding-block:.35rem}
}
@media screen and (min-width:901px) and (max-width:1100px){
 .bar:has(.portal-masthead) .what{display:none}
 .bar:has(.portal-masthead) .gs{min-width:0;margin-inline:6px}
}
@media screen and (max-width:900px){
 html:not(.static) .bar:has(.portal-masthead){display:grid;grid-template-columns:max-content minmax(0,1fr) auto auto;
 gap:.25rem .45rem;height:auto;min-height:0;padding-block:.35rem}
 .bar:has(.portal-masthead) .portal-masthead{grid-column:1;grid-row:1;justify-self:start}
 .bar:has(.portal-masthead) .what{display:none}
 .bar:has(.portal-masthead) .asat{grid-column:2/-1;grid-row:1;margin:0;text-align:right;min-width:0;line-height:1.3}
 .bar:has(.portal-masthead) .portal-upload{justify-content:flex-end}
 .bar:has(.portal-masthead) .gs{grid-column:1/3;grid-row:2;order:initial;margin:0;min-width:0}
 .bar:has(.portal-masthead) .gs input{min-height:44px}
 .bar:has(.portal-masthead) #full-screen{grid-column:3;grid-row:2}
 .bar:has(.portal-masthead) #theme{grid-column:4;grid-row:2}
 .bar:has(.portal-masthead) .theme{width:44px;height:44px}
 .top:has(.portal-masthead){top:calc(0px - var(--staff-header-intro,0px))}
}
@media(max-width:620px){
 .bar .portal-masthead{flex-direction:column;align-items:flex-start;gap:2px}
 .bar .portal-site{flex-direction:row;align-items:baseline;gap:.45rem;font-size:.66rem}
 .bar .portal-site b{font-size:.61rem}
}
@media screen and (max-height:520px) and (orientation:landscape){.top:has(.portal-masthead){top:auto}}
@media(min-width:2400px){
 .bar .brand-lockup{gap:.65rem}.bar .brand-lockup .logo>svg{width:9.35rem}
 .bar .brand-client img{height:1.8rem}.bar .brand-divider{height:1.4rem}
}
"""


def _upload_readout(receipt):
    if receipt is None:
        return '<span class="portal-upload">Last successful upload: details unavailable</span>'
    name = receipt.get("name")
    when = datetime.fromtimestamp(receipt["finished"], QUEENSLAND)
    display = f'{when.day} {when:%b %Y, %H:%M} AEST'
    operator = (f'Last updated by <b class="portal-upload-by">{escape(name)}</b>'
                if name else 'Last successful upload · <b class="portal-upload-by">Uploader not recorded</b>')
    return (f'<span class="portal-upload"><span>{operator}</span>'
            f'<time class="portal-upload-time" datetime="{when.isoformat(timespec="seconds")}">{display}</time></span>')


def _report_masthead(html, logo, receipt):
    match = _OLD_MASTHEAD.search(html)
    if not match:
        return html
    if logo is None:
        # The standalone report can outlive its job pack on a restored volume.
        packed = re.search(rb', LOGO="(data:image/png;base64,[A-Za-z0-9+/=]+)", CLIENT=', html)
        if packed:
            logo = packed[1].decode("ascii")
    # The original client-logo setup still uses these two IDs to populate
    # the overview and print copy. Preserve its DOM contract in a hidden span.
    header = match[1] + portal_masthead(logo, compact=True).encode() + b'<span hidden>' + match[2] + b'</span>'
    html = html[:match.start()] + header + html[match.end():]
    clock = b'<b id="asat"></b><br><span class="au">'
    html = html.replace(clock, b'<b id="asat"></b> AEST' + _upload_readout(receipt).encode()
                        + b'<span class="au">', 1)
    return html.replace(b"</head>", b"<style>" + _REPORT_BRAND_CSS.encode() + b"</style></head>", 1)


def publication_revision(data_dir):
    """The report is atomically installed last, after its companion files validate."""
    try:
        return report_version(os.stat(os.path.join(data_dir, "report.html")))
    except FileNotFoundError:
        return None


def dashboard_revision(publication, invoice):
    """Refresh open MMG dashboards when their display or invoice changes."""
    if not publication:
        return publication
    revision = f"{publication}.overview-v3"
    if invoice:
        digest = hashlib.sha256(invoice.encode()).hexdigest()[:16]
        return f"{revision}.invoiced-ex-gst-v2-{digest}"
    return revision


class WebReport:
    def __init__(self, html):
        self.images = {}

        def image_url(match):
            try:
                data = base64.b64decode(match[2], validate=True)
            except binascii.Error:
                return match[0]
            key = hashlib.sha256(data).hexdigest() + "." + match[1].decode("ascii")
            self.images[key] = ("image/" + match[1].decode("ascii"), data)
            return b'"/report-media/' + key.encode("ascii") + b'"'

        self.html = _IMAGE.sub(image_url, html)
        self._compression_lock = Lock()
        self._encodings = {}

    def wire_body(self, header):
        coding = preferred_encoding(header)
        if coding is None:
            return None, self.html
        # QR reports need only the pictures. Compression runs once per negotiated
        # encoding and published report, even when several staff arrive together.
        with self._compression_lock:
            if coding not in self._encodings:
                self._encodings[coding] = (brotli.compress(self.html, quality=5) if coding == "br"
                                           else gzip.compress(self.html, compresslevel=4, mtime=0))
            return coding, self._encodings[coding]

    @cached_property
    def product_references(self):
        return qr_product_art.catalogue(self)

    @cached_property
    def inspection_pictures(self):
        return inspection_photos.catalogue(self)


class ReportCache:
    """One version per portal process. Opening the file pins an atomic build snapshot."""
    def __init__(self):
        self.lock = Lock()
        self.version = None
        self.report = None

    def load(self, path, *, mmg_job=None):
        with self.lock:
            while True:
                with open(path, "rb") as source:
                    stat = os.fstat(source.fileno())
                    logo = public_mmg_logo(mmg_job) if mmg_job is not None else None
                    version = (stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size, mmg_job, logo)
                    receipt = None
                    if mmg_job is not None:
                        head = source.read(upload_receipt.HEADER_BYTES)
                        receipt = upload_receipt.resolve(head, os.path.dirname(path))
                        # On an old report the receipt lives separately. If a new
                        # report won the race, reopen it with its own attribution.
                        if not os.path.samestat(stat, os.stat(path)):
                            continue
                        version += (receipt and receipt["name"], receipt and receipt["finished"])
                    invoice = os.environ.get("MMG_SHUTDOWN_INVOICE") if mmg_job is not None else None
                    version += (invoice,)
                    if version != self.version:
                        source.seek(0)
                        html = upgrade_saved_dashboard(source.read())
                        if mmg_job is not None:
                            # Management-only fields stay inside the private version on disk.
                            html = upload_receipt.STAMP.sub(b"", html, count=1)
                            html = _upgrade_handback_view(html)
                            html = _upgrade_stocktake_closeout(_upgrade_stocktake_chart(html))
                            html = _upgrade_people_ratings(html)
                            html = _upgrade_onhire_print_actions(html)
                            html = _inspection_tag_guide(html)
                            html = _inspection_register_tab(html)
                            html = attach_mmg_overview(html)
                            html = _report_masthead(web_report_html(html), logo, receipt)
                            revision = report_version(stat)
                            meta = f'<meta name="mmg-report-version" content="{revision}">'.encode()
                            visible_revision = dashboard_revision(revision, invoice)
                            meta += f'<meta name="mmg-display-version" content="{visible_revision}">'.encode()
                            # Retained dashboards include their original polling script.
                            html = html.replace(b"const original = document.querySelector('meta[name=\"mmg-report-version\"]')",
                                                b"const original = document.querySelector('meta[name=\"mmg-display-version\"]')", 1)
                            html = html.replace(b"</head>", meta + b'<meta name="mmg-onhire-exports" content="enabled"></head>', 1)
                            html = html.replace(b"</body>", _WORKER_LABELS + b"</body>", 1)
                        self.report = WebReport(html)
                        if mmg_job is not None:
                            if invoice:
                                self.report.html = invoice_report_html(self.report.html, invoice)
                            # A browser can request a register picture on a freshly restarted worker.
                            self.report.images.update(inspection_photos.packaged_references()[1])
                        self.version = version
                    return self.report


def invoice_report_html(source, raw_invoice):
    """Apply the same private charge to the portal and the full printable dashboard."""
    section = source.find(b'<section class="view pb" id="v-costs"')
    if not raw_invoice or section < 0:
        return source
    section_end = source.find(b'</section>', section)
    header = b'<p id="cs-lead"></p></div>'
    location = source.find(header, section, section_end)
    body_end = source.rfind(b'</body>')
    if section_end < 0 or location < 0 or body_end < section_end:
        return source
    card = shutdown_invoice.card(raw_invoice, qr_product_art.mmg_snapshot(source))
    if not card:
        return source

    kit = Path(os.environ.get('KIT_CODE') or Path(__file__).resolve().parents[1] / '02_Onhire_Report_Kit')
    script_tag = b'<script data-shutdown-charge>'
    script = script_tag + (kit / 'shutdown_charge.js').read_bytes() + b'</script>'
    end = location + len(header)
    markup = card.encode()
    if b'id="shutdown-invoice"' in source[end:section_end]:
        # A saved web edition may already contain the previous invoice presentation.
        article_end = source.find(b'</article>', end, section_end)
        script_start = source.rfind(script_tag, section_end, body_end)
        script_end = source.find(b'</script>', script_start, body_end) if script_start >= 0 else -1
        if not source.startswith(b'<style>\n#shutdown-invoice{', end) or article_end < 0 or script_end < 0:
            return source
        return b''.join((source[:end], markup, source[article_end + len(b'</article>'):script_start],
                         script, source[script_end + len(b'</script>'):]))
    remainder = source[end:body_end]
    if '<dd data-whole-plan>' not in card:
        # Older templates discard the Costs tab if a roster is absent. Keep the
        # invoice in that tab and skip controls that require a dated plan.
        remainder = source[section_end:body_end]
        runtime = remainder.rfind(b'/* ---------- labour and costs ---------- */')
        next_section = remainder.find(b'/* ---------- detail drawer:', runtime) if runtime >= 0 else -1
        if next_section >= 0:
            remainder = remainder[:runtime] + b'function initCosts(){}\n' + remainder[next_section:]
    # Allow comparison of the rendered private record with the verified source.
    print("Shutdown invoice comparison published. Digest " + hashlib.sha256(markup).hexdigest(), flush=True)
    return b''.join((source[:end], markup, remainder, script, source[body_end:]))


def _coding_weights(header):
    weights = {}
    for entry in header.lower().split(","):
        coding, _, parameter = entry.strip().partition(";")
        try:
            weight = float(parameter.strip().removeprefix("q=").strip()) if parameter else 1
            weights[coding] = weight if 0 <= weight <= 1 else 0
        except ValueError:
            continue
    return weights


def preferred_encoding(header):
    weights = _coding_weights(header)
    gzip_weight = weights.get("gzip", weights.get("*", 0))
    br_weight = weights.get("br", 0) if brotli is not None else 0
    if br_weight > 0 and br_weight >= gzip_weight:
        return "br"
    if gzip_weight > 0:
        return "gzip"
    return None


def encode_report_json(body, accept_encoding):
    coding = preferred_encoding(accept_encoding)
    if coding == "br":
        return coding, brotli.compress(body, quality=5)
    if coding == "gzip":
        return coding, gzip.compress(body, compresslevel=7, mtime=0)
    return None, body


def accepts_gzip(header):
    weights = _coding_weights(header)
    return weights.get("gzip", weights.get("*", 0)) > 0
