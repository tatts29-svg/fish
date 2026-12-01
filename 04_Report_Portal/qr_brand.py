"""The MyGear HQ and MMG marks shown on the Dugald River report entrances."""
import base64
from functools import lru_cache
from html import escape
from pathlib import Path


from report_identity import wordmark


WORDMARK_CSS = """
.brand-lockup .logo>svg{display:block;width:clamp(9rem,16vw,11rem);max-width:100%;height:auto}
@media(max-width:620px){.brand-lockup .logo>svg{width:clamp(7rem,32vw,9rem)}}
@media print{
 .brand-lockup .logo svg{print-color-adjust:exact}
 :is(.hq-topbar,.brandbar) .brand-lockup .logo #mgw-white stop{stop-color:#263847}
 :is(.hq-topbar,.brandbar) .brand-lockup .logo #mgw-orange stop{stop-color:#a74416}
 .brand-lockup .logo .mg-motion{display:none}
}
@media(forced-colors:active){
 .brand-lockup .logo{forced-color-adjust:none;background:#151c23;border-radius:3px}
}
"""


# Inline branding also works on public entrances before a report session exists.
LOCKUP_CSS = WORDMARK_CSS + """
.brand-lockup{display:inline-flex;align-items:center;gap:12px;vertical-align:middle}
.brand-lockup .logo{display:inline-flex;align-items:center;flex:none}
.brand-divider{height:28px;width:1px;background:#414951}
.brand-client{display:inline-flex;align-items:center;color:#f5f6f8;
font:700 17px/1 system-ui,sans-serif}.brand-client img{display:block;width:auto;height:34px}
"""


def lockup(mmg_src=None, *, compact=False):
    client = (f'<img src="{escape(mmg_src, quote=True)}" alt="MMG">' if mmg_src else 'MMG')
    return (f'<span class="brand-lockup"><span class="logo">{wordmark(compact=compact)}</span>'
            f'<span class="brand-divider" aria-hidden="true"></span><span class="brand-client">{client}</span></span>')


@lru_cache(maxsize=4)
def _logo_data(path, revision):
    image = path.read_bytes()
    if image.startswith(b"\x89PNG\r\n\x1a\n"):
        return "data:image/png;base64," + base64.b64encode(image).decode("ascii")
    return None


def public_mmg_logo(job_dir):
    """Embed the job's fixed public-facing logo before a report session exists."""
    path = Path(job_dir) / "logo.png"
    try:
        stat = path.stat()
        return _logo_data(path, (stat.st_ino, stat.st_mtime_ns, stat.st_size))
    except OSError:
        return None


def portal_masthead(mmg_src=None, *, compact=False):
    return ('<span class="portal-masthead">' + lockup(mmg_src, compact=compact)
            + '<span class="portal-site"><b>COATES</b><span>Dugald River</span></span></span>')


PORTAL_MASTHEAD_CSS = LOCKUP_CSS + """
.portal-masthead{display:inline-flex;align-items:center;gap:.9rem;flex:none}
.portal-site{display:flex;flex-direction:column;gap:.13rem;color:#d2dae3;
font:600 .79rem/1.2 system-ui,sans-serif;white-space:nowrap}
.portal-site b{color:#ff975e;letter-spacing:.1em;font-size:.68rem}
@media(max-width:620px){.portal-masthead{gap:.55rem}.portal-masthead .brand-lockup{gap:7px}
.portal-masthead .brand-client img{height:27px}}
"""

# Used by the staff, install and poster entrances, including before a session exists.
ACCESS_SURFACE_CSS = """
:root{
 --access-face:radial-gradient(ellipse at 0 0,#39464e55,transparent 60%),linear-gradient(143deg,#222c33,#172026 58%,#131a1f);
 --access-field:linear-gradient(180deg,#10171c,#182127);
 --access-rim:#47545c;--access-orange:#f26222;--access-peach:#ffc8a6;
 --access-lift:inset 0 1px 0 #e8f4ff14,0 16px 36px -24px #000b;
}
.hq-surface{position:relative;isolation:isolate}
.hq-surface::before{
 content:"";position:absolute;pointer-events:none;top:-1px;left:clamp(16px,3%,38px);
 right:clamp(16px,3%,38px);height:2px;border-radius:100%;
 background:linear-gradient(90deg,#f2622255,#ffc8a6 15%,#f97840 34%,#8394a44d 70%,transparent);
}
.hq-surface:focus-within{border-color:#a5785e}
.hq-access-title{position:relative;padding-block-start:1rem}
.hq-access-title::before{content:"";position:absolute;inset:0 auto auto 0;width:2.4rem;height:3px;
 border-radius:3px;background:linear-gradient(90deg,#f26222 65%,#ffc8a6)}
@media screen and (forced-colors:none){
 .hq-surface::after{
   content:"";position:absolute;inset:-1px;pointer-events:none;border-radius:inherit;
   border:1px solid var(--access-glow,var(--access-orange));
   box-shadow:inset 0 0 7px color-mix(in srgb,var(--access-glow,var(--access-orange)) 21%,transparent),
              0 0 10px color-mix(in srgb,var(--access-glow,var(--access-orange)) 23%,transparent);
   opacity:var(--access-glow-strength,0);
 }
 .hq-surface:focus-within{--access-glow-strength:.36}
}
@media screen and (prefers-reduced-motion:no-preference){
 .hq-surface{animation:hqSurfaceIn .32s cubic-bezier(.21,.8,.24,1) both}
 .hq-surface::before{transform-origin:left;animation:hqRimIn .48s cubic-bezier(.21,.8,.24,1) both}
 .hq-surface::after{transition:opacity .18s ease-out;animation:var(--access-glow-signal,none) .56s ease-out}
 @keyframes hqSurfaceIn{from{transform:translateY(5px)}to{transform:translateY(0)}}
 @keyframes hqRimIn{from{transform:scaleX(.28);opacity:.24}to{transform:scaleX(1);opacity:1}}
 @keyframes hqRimSignal{0%{opacity:.12}32%{opacity:.90}100%{opacity:var(--access-glow-strength,.52)}}
}
@media (forced-colors:active){.hq-surface{border:1px solid CanvasText}.hq-surface::before,.hq-access-title::before{display:none}}
"""
