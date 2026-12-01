"""Install the MMG activity overview in both new and previously published dashboards."""
from pathlib import Path

KIT = Path(__file__).resolve().parent
STYLE_TAG = b'<style data-mmg-activity-overview>'
MODEL_TAG = b'<script data-mmg-overview-model>'
BOOT = (b'<script>if(typeof D!=="undefined" && D.job?.title==="MMG Dugald River" '
        b'&& !new URLSearchParams(location.search).has("static")) '
        b'renderMmgOverviewActivity(D, D.overview_activity);</script>')


def attach(page):
    """Refresh only the managed styles and scripts, leaving the report snapshot intact."""
    head = page.find(b'</head>')
    body = page.rfind(b'</body>')
    if head < 0 or body < head or page.find(b'<section class="view" id="v-overview"', head, body) < 0:
        return page
    style = b''.join((STYLE_TAG, (KIT / 'mmg_overview_panel.css').read_bytes(), b'\n',
                      (KIT / 'mmg_overview_snake.css').read_bytes(), b'</style>'))
    scripts = []
    for tag, file in (('model', 'activity'), ('trend', 'trend'), ('snake', 'snake'), ('panel', 'panel')):
        scripts.extend((f'<script data-mmg-overview-{tag}>'.encode(),
                        (KIT / f'mmg_overview_{file}.js').read_bytes(), b'</script>'))
    bundle = b''.join((*scripts, BOOT))
    start = page.find(STYLE_TAG, 0, head)
    if start < 0:
        return b''.join((page[:head], style, page[head:body], bundle, page[body:]))
    # A saved edition can include assets from an older release, with the same job data.
    style_end = page.find(b'</style>', start, head)
    model = page.rfind(MODEL_TAG, head, body)
    boot = page.find(BOOT, model, body) if model >= 0 else -1
    if min(style_end, model, boot) < 0 or (page.startswith(style, start) and page.startswith(bundle, model)):
        return page
    return b''.join((page[:start], style, page[style_end + len(b'</style>'):model],
                     bundle, page[boot + len(BOOT):]))
