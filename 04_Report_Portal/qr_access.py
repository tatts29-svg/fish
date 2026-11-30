"""MMG report QR invitations, independent scoped sessions and HTTP endpoints."""
import base64
from collections import deque
from functools import lru_cache
import gzip
from http.cookies import SimpleCookie, CookieError
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlsplit

from portal_design import DESIGN_CREDIT, DESIGN_META
from mobile_brand import ICON_LINKS
from report_delivery import accepts_gzip, encode_report_json, publication_revision
from publication_lock import published_files
from qr_brand import ACCESS_SURFACE_CSS, PORTAL_MASTHEAD_CSS, portal_masthead, public_mmg_logo
import qr_product_art
import qr_roster
import qr_work_notes

SCOPES = ("company", "personal")
ORIGIN = "https://mmg-report-production.up.railway.app"
SESSION_SECONDS = 12 * 3600
KEY_FILE = "mmg-qr-access.key"
HERE = Path(__file__).resolve().parent
BRANDING = {
    "mmg-logo.png": ("logo.png", "image/png"),
    "Inter-Regular.ttf": ("kit/_fonts/Inter-Regular.ttf", "font/ttf"),
    "Inter-Bold.ttf": ("kit/_fonts/Inter-Bold.ttf", "font/ttf"),
}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "font-src 'self' data:; connect-src 'self'; media-src 'self' blob:; frame-ancestors 'none'; "
       "form-action 'self'; base-uri 'none'; object-src 'none'")
# The QR invitation renders before a scoped session exists. Inline the small first
# paint so opening a poster never waits for the full report stylesheet or its fonts.
_ENTRY_STYLE = """
*{box-sizing:border-box}html{min-height:100vh;color-scheme:dark;background:radial-gradient(ellipse at 12% 18%,#d3815020,transparent 38rem),#101519;color:#f5f6f8;
font:100%/1.5 system-ui,sans-serif}body{margin:0}header{border-top:4px solid #f26222;
border-bottom:1px solid #39464b;background:linear-gradient(180deg,#182128,#11171b)}
.bar{max-width:1600px;margin:auto;padding:.8rem clamp(.9rem,4vw,5rem)}
.bar>.portal-masthead{width:100%;justify-content:space-between}
.bar .portal-site{text-align:right}
.entry{width:min(36rem,calc(100% - 2rem));margin:clamp(2.5rem,16svh,10rem) auto;
padding:clamp(1.35rem,4.2vw,2.5rem);border:1px solid var(--access-rim);border-radius:1rem;
background:var(--access-face);box-shadow:var(--access-lift)}
.entry[aria-busy="false"]{border-inline-start:3px solid #f2c16d;--access-glow:#f2c16d;--access-glow-strength:.56;--access-glow-signal:hqRimSignal}
.entry[aria-busy="false"] #status{color:#f9dfac}
h1{margin:0;font-size:clamp(1.5rem,4vw,2rem);line-height:1.14;letter-spacing:-.035em}
p{margin:.75rem 0 0;color:#c9cfd7}
.entry[aria-busy="true"]{position:relative;overflow:hidden}
@media screen and (prefers-reduced-motion:no-preference){
 .entry[aria-busy="true"]::after{content:"";position:absolute;inset:0 auto auto 0;width:40%;height:3px;opacity:1;border:0;box-shadow:none;
   background:linear-gradient(90deg,transparent,#ffcf97,transparent);animation:inviteScan 1.65s ease-in-out infinite}
 @keyframes inviteScan{from{transform:translateX(-100%)}to{transform:translateX(250%)}}
}
"""


def invitation(scope, job_dir):
    title = "Company on-hire report" if scope == "company" else "Personal on-hire report"
    return f"""<!doctype html><html lang="en-AU"><head><meta charset="utf-8">{DESIGN_META}
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#101519"><meta name="robots" content="noindex,nofollow">
<meta name="referrer" content="no-referrer"><title>{title} · MyGear HQ</title>
{ICON_LINKS}
<style>{PORTAL_MASTHEAD_CSS}{ACCESS_SURFACE_CSS}{_ENTRY_STYLE}</style></head><body><header><div class="bar">{portal_masthead(public_mmg_logo(job_dir))}</div></header><main class="entry hq-surface" aria-busy="true"><h1>{title}</h1>
<p id="status" role="status">Opening your report…</p>
<noscript>Enable JavaScript and scan the printed QR code again.</noscript><p class="muted">{DESIGN_CREDIT}</p></main>
<script src="enter.js"></script></body></html>""".encode("utf-8")


ENTER_JS = b"""(()=>{
  const entry = document.querySelector('.entry');
  const status = document.getElementById('status');
  const opening = status.textContent;
  let pending;
  async function openPoster() {
    const token = location.hash.slice(1);
    history.replaceState(null, '', location.pathname);
    if (pending) pending.abort();
    const request = new AbortController();
    pending = request;
    try {
      if (!/^[A-Za-z0-9_-]{43}$/.test(token)) throw Error();
      entry.setAttribute('aria-busy','true');
      status.textContent = opening;
      const res = await fetch('enter',{method:'POST',credentials:'same-origin',cache:'no-store',signal:request.signal,
        headers:{'Content-Type':'application/json','X-Portal':'1'},body:JSON.stringify({token})});
      if (!res.ok) throw Error();
      if (!request.signal.aborted) location.replace('./');
    } catch (_) {
      if (request.signal.aborted) return;
      status.textContent = 'Scan the QR code on the MMG report poster to open this report.';
      entry.setAttribute('aria-busy','false');
    }
  }
  window.addEventListener('hashchange', () => { if (location.hash) openPoster(); });
  openPoster();
})();"""


def _key(data_dir, create=False):
    path = Path(data_dir) / KEY_FILE
    if create and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        # Publish a completely written, mode-0600 key without replacing one another process created.
        with tempfile.NamedTemporaryFile(dir=path.parent) as tmp:
            tmp.write(secrets.token_bytes(32))
            tmp.flush()
            os.fsync(tmp.fileno())
            try:
                os.link(tmp.name, path)
            except FileExistsError:
                pass
    key = path.read_bytes()
    if len(key) != 32:
        raise OSError("Invalid QR signing key")
    return key


def _mac(key, *fields):
    encoded = hmac.digest(key, "\0".join(fields).encode("ascii"), "sha256")
    return base64.urlsafe_b64encode(encoded).rstrip(b"=").decode("ascii")


def entry_url(data_dir, scope):
    if scope not in SCOPES:
        raise ValueError("Unknown QR report scope")
    token = _mac(_key(data_dir, create=True), "mmg-invitation-v1", scope)
    return f"{ORIGIN}/qr/{scope}/enter#{token}"


def _exchange(data_dir, scope, token):
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return None
    try:
        key = _key(data_dir)
    except FileNotFoundError:
        return None
    if not hmac.compare_digest(token, _mac(key, "mmg-invitation-v1", scope)):
        return None
    expiry = str(int(time.time()) + SESSION_SECONDS)
    session = secrets.token_urlsafe(18)
    signed = _mac(key, "mmg-session-v1", scope, expiry, session)
    return (f"qr_{scope}={expiry}.{session}.{signed}; Path=/qr/{scope}/; Max-Age={SESSION_SECONDS}; "
            "HttpOnly; Secure; SameSite=Lax")


def _session(data_dir, scope, header):
    try:
        cookies = SimpleCookie()
        cookies.load(header or "")
        value = cookies["qr_" + scope].value
        match = re.fullmatch(r"(\d{1,12})\.([A-Za-z0-9_-]{24})\.([A-Za-z0-9_-]{43})", value)
        if match and int(match[1]) > time.time():
            want = _mac(_key(data_dir), "mmg-session-v1", scope, match[1], match[2])
            if hmac.compare_digest(want, match[3]):
                return match[2]
    except (CookieError, KeyError, FileNotFoundError):
        pass
    return None


class LookupBudget:
    """Personal lookups per minute, including misses; no badge numbers or result data."""
    def __init__(self):
        self._lock = threading.Lock()
        self._events = deque()

    def allow(self, session, address):
        now = time.monotonic()
        prefix = hashlib.sha256(address.encode()).digest()[:16]
        with self._lock:
            while self._events and self._events[0][0] <= now - 60:
                self._events.popleft()
            # The network and service limits also bound attempts across fresh QR sessions.
            if (len(self._events) >= 600 or sum(x[1] == session for x in self._events) >= 12
                    or sum(x[2] == prefix for x in self._events) >= 90):
                return False
            self._events.append((now, session, prefix))
            return True


lookup_budget = LookupBudget()
note_budget = LookupBudget()


def _png(url):
    import qrcode
    buffer = io.BytesIO()
    qrcode.make(url).save(buffer, format="PNG")
    return buffer.getvalue()


@lru_cache(maxsize=24)
def _asset_bytes(path, file_version, compressible):
    # A refreshed job pack can replace a font while the portal is running.
    body = path.read_bytes()
    packed = gzip.compress(body, compresslevel=5, mtime=0) if compressible else None
    validator = '"' + hashlib.sha256(body).hexdigest() + '"'
    return body, packed, validator


def _asset(request, path, content_type):
    # The caller has checked the scoped session and the fixed asset whitelist.
    stat = path.stat()
    version = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)
    body, packed, validator = _asset_bytes(path, version, not content_type.startswith("image/"))
    headers = [("ETag", "W/" + validator), ("Vary", "Accept-Encoding")]
    policy = "private, no-cache"
    previous = request.headers.get("If-None-Match", "").split(",")
    if any(item.strip().removeprefix("W/") in (validator, "*") for item in previous):
        request.send_response(304)
        for key, value in headers:
            request.send_header(key, value)
        request._common(policy)
        request.end_headers()
        return
    if packed is not None and accepts_gzip(request.headers.get("Accept-Encoding", "")):
        body = packed
        headers.append(("Content-Encoding", "gzip"))
    return request._send(200, body, content_type, headers=headers, cache_control=policy)


def serve(request, data_dir, job_dir):
    """Dispatch only explicit staff-poster and QR routes; never promote a QR session."""
    path = urlsplit(request.path)
    read = request.command in ("GET", "HEAD")

    def reply(code, body, content_type="application/json", headers=()):
        if content_type == "application/json":
            body = json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
            if code == 200 and len(body) >= 4096:
                headers = [*headers, ("Vary", "Accept-Encoding")]
                coding, body = encode_report_json(body, request.headers.get("Accept-Encoding", ""))
                if coding:
                    headers.append(("Content-Encoding", coding))
        return request._send(code, body, content_type, headers=headers)

    def error(code, message):
        return reply(code, {"error": message})

    def posted(field):
        if request.headers.get("X-Portal") != "1":
            error(403, "Use the report on this device.")
            return None
        if request.headers.get_content_type() != "application/json":
            error(415, "Send JSON.")
            return None
        body = request._body(2048)
        if body is None:
            return None
        try:
            payload = json.loads(body)
        except (ValueError, UnicodeError):
            payload = None
        value = payload.get(field) if isinstance(payload, dict) and set(payload) == {field} else None
        if field == "barcode" and isinstance(value, str):
            value = value.strip(" ")
        if not isinstance(value, str) or not 1 <= len(value) <= 256 or not value.isprintable():
            error(400, "Enter the barcode exactly as printed." if field == "barcode" else "Scan the report QR code.")
            return None
        return value

    try:
        if path.path.startswith("/upload/report-qr/"):
            asset = re.fullmatch(r"/upload/report-qr/(company|personal)\.(pdf|png)", path.path)
            if not read or not asset or path.query:
                return error(404, "Not found.")
            role = request._role(page=True)
            if not role:
                return
            if role not in ("manager", "store"):
                return error(403, "A staff login is required.")
            scope, ext = asset.groups()
            target = entry_url(data_dir, scope)
            if ext == "pdf":
                from qr_posters import build_poster
                content = build_poster(scope, target)
            else:
                content = _png(target)
            return reply(200, content, "application/pdf" if ext == "pdf" else "image/png",
                         [("Content-Disposition", f'attachment; filename="MMG-{scope}-report-QR.{ext}"')])

        route = re.fullmatch(r"/qr/(company|personal)/([^/]*)", path.path)
        if not route:
            return error(404, "Not found.")
        scope, action = route.groups()
        picture = qr_product_art.ROUTE.fullmatch(action) if read else None
        report_assets = ("qr_report.css", "qr_report.js", "qr_motion.js", "qr_direction.css",
                         "qr_handover.css", "qr_handover.js", "qr_store_story.js",
                         "qr_item_query.css", "qr_item_query.js", "qr_story_preview.css", "qr_story_preview.js",
                         "qr_story_playback.js", "qr_story_equipment.js", "final_handback.js")
        allowed = {"", "preview", "revision", "enter", "enter.js", "report", "report.pdf", *report_assets}
        allowed.update(BRANDING)
        if scope == "company":
            allowed.update(("companies", "work-note", "returns.pdf"))
        else:
            allowed.update(("badge_decoder.js", "badge_zxing.js"))
        if (action not in allowed and not picture) or (path.query and not (scope == "company" and action in ("report", "report.pdf", "returns.pdf"))):
            return error(404, "Not found.")
        if read and action in ("enter", "enter.js"):
            return reply(200, invitation(scope, job_dir) if action == "enter" else ENTER_JS,
                         "text/html; charset=utf-8" if action == "enter" else "text/javascript; charset=utf-8")
        if action == "enter" and request.command == "POST":
            token = posted("token")
            if token is None:
                return
            cookie = _exchange(data_dir, scope, token)
            if not cookie:
                return error(403, "Scan the correct QR code on the MMG report poster.")
            return reply(200, {"ok": True}, headers=[("Set-Cookie", cookie)])

        session = _session(data_dir, scope, request.headers.get("Cookie"))
        if not session:
            return error(403, "Scan the QR code on the MMG report poster to open this view.")
        if action == "revision" and read:
            return reply(200, {"revision": publication_revision(data_dir)})
        if picture:
            image = qr_product_art.fetch(picture, request._published_report, _key(data_dir), scope, session)
            return reply(200, image[1], image[0]) if image else error(404, "Picture unavailable.")
        if read and action in ("", "preview"):
            from qr_views import page
            ready = scope != "personal" or qr_roster.status(data_dir).get("linked", 0) > 0
            shell = page(scope, job_dir=job_dir, barcode_ready=ready, story_preview=action == "preview")
            return reply(200, shell.encode(), "text/html; charset=utf-8")
        if read and action in (*report_assets, "badge_decoder.js", "badge_zxing.js"):
            asset_dir = Path(os.environ.get("KIT_CODE") or HERE.parent / "02_Onhire_Report_Kit") if action == "final_handback.js" else HERE
            return _asset(request, asset_dir / action,
                         "text/css; charset=utf-8" if action.endswith(".css") else "text/javascript; charset=utf-8")
        if read and action in BRANDING:
            filename, mime = BRANDING[action]
            try:
                return _asset(request, Path(job_dir) / filename, mime)
            except FileNotFoundError:
                return error(404, "Not found.")
        import qr_reports
        if scope == "company" and action == "work-note" and request.command == "POST":
            if request.headers.get("X-Portal") != "1":
                return error(403, "Use the company report on this device.")
            if request.headers.get_content_type() != "application/json":
                return error(415, "Send a JSON work milestone.")
            body = request._body(8192)
            if body is None:
                return
            try:
                payload = json.loads(body)
            except (UnicodeError, ValueError):
                return error(400, "Enter the work milestone in the form.")
            company_id, day, title, description = qr_work_notes.validate(payload)
            peer = request.headers.get("X-Forwarded-For", "").rsplit(",", 1)[-1].strip() or request.client_address[0]
            if not note_budget.allow(session, peer):
                return error(429, "Please wait a minute before sending another milestone.")
            selection = next((c for c in qr_reports.companies(data_dir)["companies"] if c["id"] == company_id), None)
            if selection is None:
                return error(404, "Company unavailable.")
            qr_work_notes.submit(data_dir, company_id, selection["name"], day, title, description)
            return reply(202, {"ok": True})
        # Only new clients request a session-bound report version. Old poster tabs
        # can continue their existing flow. Neither credentials nor raw roster IDs
        # are exposed to the browser as publication or subject identifiers.
        versioned = request.headers.get("X-QR-Refresh") == "1" and action in ("report", "report.pdf", "returns.pdf")
        requested_subject = request.headers.get("X-QR-Subject")
        def bind_subject(identity):
            return _mac(_key(data_dir), "mmg-report-subject-v1", session, scope, json.dumps(identity, ensure_ascii=True))
        binding = {"bind_subject": bind_subject} if versioned else {}
        if scope == "company" and read:
            if action == "companies" and not path.query:
                with published_files(data_dir):
                    directory = qr_reports.companies(data_dir)
                return reply(200, directory)
            if action not in ("report", "report.pdf", "returns.pdf"):
                return error(404, "Not found.")
            try:
                params = parse_qs(path.query, strict_parsing=True, max_num_fields=1)
            except ValueError:
                params = {}
            company = params.get("company", [""])[0]
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", company):
                return error(400, "Choose a company from the list.")
            projector, selector = qr_reports.company, company
        elif scope == "personal" and request.command == "POST" and action in ("report", "report.pdf"):
            barcode = posted("barcode")
            if barcode is None:
                return
            if not qr_roster.status(data_dir).get("linked", 0):
                return error(503, "Worker barcode access is being set up. Please ask the tool store.")
            # Railway appends the connecting peer to X-Forwarded-For.
            forwarded = request.headers.get("X-Forwarded-For", "")
            peer = forwarded.rsplit(",", 1)[-1].strip() or request.client_address[0]
            if not lookup_budget.allow(session, peer):
                return reply(429, {"error": "Too many lookups. Try again in a minute."}, headers=[("Retry-After", "60")])
            projector, selector = qr_reports.personal, barcode
        else:
            return error(404, "Not found.")
        with published_files(data_dir):
            revision = publication_revision(data_dir) if versioned else None
            result = projector(data_dir, selector, **binding)
        if result is not None and scope == "company" and action != "returns.pdf":
            result = {**result, "work_notes": qr_work_notes.entries(data_dir, selector)}
        if result is None:
            if scope == "personal":
                return error(404, "No worker report matched that barcode. Check the number printed on your badge. "
                             "If it matches, ask the tool store to check your badge link.")
            return error(404, "No matching report is available.")
        response_headers = []
        if versioned:
            current_subject = result.pop("subject_binding")
            if requested_subject and not hmac.compare_digest(requested_subject.encode(), current_subject.encode()):
                return reply(412, {"code": "subject_changed", "error": "This report selection has changed. Open the report again."})
            if revision != publication_revision(data_dir):
                return error(503, "A new report is being published. Try again shortly.")
            expected_revision = request.headers.get("X-QR-Publication")
            if expected_revision and expected_revision != revision:
                return error(409, "New figures are available. Return to your report for the updated PDF.")
            response_headers = [("X-QR-Subject", current_subject)]
            if revision:
                response_headers.append(("X-QR-Publication", revision))
        if action == "returns.pdf":
            revision = request.headers.get("If-Match")
            if revision and revision != '"' + result["return_list_revision"] + '"':
                return error(412, "The company return list has changed. Reopen the company report for the latest list.")
            from qr_report_pdf import render_pdf
            return reply(200, render_pdf(result, job_dir=job_dir, returns_only=True), "application/pdf",
                         [*response_headers, ("Content-Disposition", 'attachment; filename="mmg-company-shift-returns.pdf"')])
        if action == "report.pdf":
            from qr_report_pdf import render_pdf
            return reply(200, render_pdf(result, job_dir=job_dir), "application/pdf",
                         [*response_headers, ("Content-Disposition", f'attachment; filename="mmg-{scope}-on-hire-report.pdf"')])
        photos = qr_product_art.links(result, request._published_report, _key(data_dir), scope, session)
        if photos:
            result = {**result, "product_art": photos}
        return reply(200, result, headers=response_headers)
    except qr_work_notes.NoteError as exc:
        return error(exc.status, str(exc))
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        return error(503, "The report is temporarily unavailable.")
