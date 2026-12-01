"""Serve the whole-report PDF for the invoice and site publication in effect."""
import hashlib
import os
import tempfile
from html import escape
from pathlib import Path
from threading import Lock, Thread

import report_delivery
from portal_design import save_browser_pdf, upgrade_saved_dashboard
from publication_lock import published_files
from report_identity import standalone_header

_render_lock = Lock()
_warm_lock = Lock()
_last_warmed = None
_unmatched = None


class PrintUnavailable(Exception):
    """The matching financial report could not be printed."""


def print_dashboard(browser, source, target):
    """Print a staged file or an invoice-enriched copy with its embedded artwork."""
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    try:
        if isinstance(source, bytes):
            # Use the same static mode as a saved HTML file. All art and fonts
            # are embedded, and no private page bytes or subrequests leave Chromium.
            url = "https://invoice-report.invalid/?static"

            def standalone(route):
                if route.request.url == url and route.request.is_navigation_request():
                    route.fulfill(body=source, content_type="text/html; charset=utf-8",
                                  headers={"Content-Security-Policy": "connect-src 'none'; frame-src 'none'; worker-src 'none'"})
                else:
                    route.abort()

            page.route("**/*", standalone)
        else:
            url = source.resolve().as_uri() + "?static"
        page.goto(url)
        page.wait_for_timeout(1000)
        if isinstance(source, bytes):
            page.emulate_media(media="print")
            rendered = page.evaluate("""() => {
              const card = document.querySelector('#shutdown-invoice');
              const charge = card?.querySelector('[data-charge-subtotal]')?.textContent.trim();
              const tile = document.querySelector('#kpis [data-go="costs"]');
              return Boolean(charge && card.getClientRects().length && tile?.getClientRects().length
                && !card.querySelector('.invoice-tax-details')?.getClientRects().length
                && tile.querySelector('.n')?.textContent.trim() === charge
                && tile.querySelector('.l')?.textContent.includes('Invoiced shutdown charge'));
            }""")
            if not rendered:
                raise PrintUnavailable("The invoice could not be verified in the print layout.")
        asat = page.eval_on_selector("#asat", "x => x.textContent")
        foot = ('<div style="width:100%;font-family:Arial,sans-serif;font-size:7.5px;color:#5A6472;padding:0 9mm;display:flex;justify-content:space-between">'
                '<span>Created by Andrew Fisher · Report design © 2026 Andrew Fisher.</span><span>{} · SiteIQ pull {}</span>'
                '<span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span></div>').format(escape(page.title()), escape(asat))
        content = page.pdf(format="A4", landscape=True, print_background=True, scale=0.64,
                           display_header_footer=True, header_template="<span></span>", footer_template=foot,
                           margin={"top": "9mm", "bottom": "13mm", "left": "8mm", "right": "8mm"})
        save_browser_pdf(target, content)
        return asat
    finally:
        page.close()


def render_invoice_pdf(html, target):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        html = upgrade_saved_dashboard(html)
        if html.find(b'<div class="brand">COATES</div>', 0, max(0, html.find(b'</header>'))) >= 0:
            html = standalone_header(html.decode("utf-8")).encode("utf-8")
        browser = playwright.chromium.launch(args=["--no-sandbox"])
        try:
            print_dashboard(browser, html, target)
        finally:
            browser.close()


def _variant(directory, invoice):
    # The report is replaced atomically. No document content is needed on a cache hit.
    release = os.environ.get("RAILWAY_GIT_COMMIT_SHA", "")
    digest = hashlib.sha256(b"invoice-dashboard-pdf-v3\0" + release.encode() + b"\0" + invoice.encode())
    for name in ("report.html", "report.pdf"):
        stat = (directory / name).stat()
        digest.update(str((stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)).encode())
    return directory / f".invoice-report-{digest.hexdigest()}.pdf"


def _prune(directory, keep):
    """Remove superseded derivatives while the caller holds the publication lock."""
    for old in directory.glob(".invoice-report-*.pdf"):
        if old != keep:
            try:
                old.unlink(missing_ok=True)
            except OSError:
                pass  # A later successful publication can reclaim the cached file.


def download(data_dir, invoice):
    """Use the published PDF or one matching both its original inputs and the invoice."""
    global _unmatched
    directory = Path(data_dir)
    original = directory / "report.pdf"
    with _render_lock:
        while True:
            with published_files(directory):
                if not invoice or not (directory / "report.html").is_file():
                    return original.read_bytes()
                target = _variant(directory, invoice)
                if target.is_file():
                    return target.read_bytes()
                if target == _unmatched:
                    return original.read_bytes()
                source = (directory / "report.html").read_bytes()
                html = report_delivery.invoice_report_html(source, invoice)
                if html == source:
                    _unmatched = target
                    return original.read_bytes()
                del source
            # Release the shared publication lock during Chromium startup and print.
            with tempfile.TemporaryDirectory(dir=directory) as temp:
                pending = Path(temp) / "report.pdf"
                try:
                    render_invoice_pdf(html, pending)
                    body = pending.read_bytes()
                    if not body.startswith(b"%PDF"):
                        raise ValueError("Invalid print output")
                except Exception as error:
                    raise PrintUnavailable from error
                with published_files(directory, writing=True):
                    if target != _variant(directory, invoice):
                        continue
                    os.replace(pending, target)
                    _prune(directory, target)
                    print("Invoiced shutdown PDF ready. Revision " + target.stem.rsplit("-", 1)[-1], flush=True)
                    return body


def warm(data_dir, invoice):
    """Start at most one background attempt per publication on a signed-in dashboard visit."""
    global _last_warmed
    directory = Path(data_dir)
    with _warm_lock:
        try:
            with published_files(directory):
                target = _variant(directory, invoice)
                if target == _last_warmed or target.is_file():
                    return
        except OSError:
            return
        _last_warmed = target

        def prepare():
            try:
                download(directory, invoice)
            except (PrintUnavailable, OSError):
                # A direct download may retry without holding up the dashboard.
                print("Invoiced shutdown PDF preparation deferred.", flush=True)

        thread = Thread(target=prepare, daemon=True)
        thread.start()
        return thread
