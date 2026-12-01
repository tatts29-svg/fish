"""MyGear HQ identity shared by the self-contained MMG report and portal."""
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=2)
def wordmark(*, compact=False):
    name = "mygear-hq-wave-compact.svg" if compact else "mygear-hq-wave.svg"
    return Path(__file__).with_name(name).read_text(encoding="utf-8").strip()


def standalone_header(page):
    """Give saved HTML and the generated PDF a self-contained mark on their dark header."""
    brand = ('<!--mmg-file-brand--><span class="mmg-file-brand">'
             + wordmark(compact=True) + '<b>COATES</b></span><!--/mmg-file-brand-->')
    style = """<style>
.mmg-file-brand{display:inline-flex;align-items:center;gap:.7rem;flex:none}
.mmg-file-brand>svg{display:block;width:9.25rem;height:auto}
.mmg-file-brand>b{color:#ff975e;font:700 .75rem/1 system-ui,sans-serif;letter-spacing:.1em}
@media(max-width:620px){.mmg-file-brand{gap:.35rem}.mmg-file-brand>svg{width:7.9rem}.mmg-file-brand>b{font-size:.62rem}}
.static .mmg-file-brand .mg-motion{display:none}
@media(forced-colors:active){.mmg-file-brand>svg{display:none}.mmg-file-brand:before{content:"MyGear HQ";color:CanvasText}}
</style>"""
    return page.replace('<div class="brand">COATES</div>', brand, 1).replace('</head>', style + '</head>', 1)
