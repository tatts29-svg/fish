"""Published report readers and offline browsers consume the same snapshot."""
import json
import math
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_showcase


class SnapshotScripts(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.parts = []
        self.is_snapshot = False
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            attrs = dict(attrs)
            self.is_snapshot = attrs.get("type") == "text/plain" and attrs.get("id") == "report-snapshot"

    def handle_data(self, data):
        if self.is_snapshot:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "script":
            self.is_snapshot = False


class SnapshotBootstrap(unittest.TestCase):
    def test_offline_mmg_report_carries_its_compact_mark(self):
        job = {"job": {"title": "MMG Dugald River"}}
        mmg = build_showcase.render(dict(job), {}, client="MMG")
        self.assertEqual(mmg.count('<title id="mgw-title">MyGear HQ</title>'), 1)
        self.assertIn('class="mg-wave mg-compact"', mmg)
        self.assertIn('data:image/webp;base64,', mmg)
        self.assertIn('<b>COATES</b></span><!--/mmg-file-brand-->', mmg)
        other = build_showcase.render(dict(job), {}, client="Example")
        self.assertNotIn('<!--mmg-file-brand-->', other)
        self.assertIn('<div class="brand">COATES</div>', other)

    def test_offline_snapshot_and_published_reader_keep_the_same_values(self):
        note = 'Quoted " ø 🚧 <!-- <script> </SCRIPT> < & />'
        doc = build_showcase.render({"note": note}, {}, client="Example")
        source = "".join(SnapshotScripts(doc).parts)
        self.assertTrue(source.startswith("const D="))
        self.assertEqual(json.loads(source[8:])["note"], note)
        # The source marker is also consumed by older tooling and stored portal jobs.
        value, _ = json.JSONDecoder().raw_decode(doc, doc.index("const D=") + 8)
        self.assertEqual(value["note"], note)
        self.assertIn('JSON.parse(document.getElementById("report-snapshot")', doc)

    def test_legacy_nonfinite_numbers_keep_the_original_numeric_semantics(self):
        doc = build_showcase.render({"depth": float("nan"), "limit": float("inf")}, {}, client="Example")
        self.assertFalse(SnapshotScripts(doc).parts)
        self.assertIn('const D={"depth": NaN, "limit": Infinity', doc)
        value, _ = json.JSONDecoder().raw_decode(doc, doc.index("const D=") + 8)
        self.assertTrue(math.isnan(value["depth"]))
        self.assertTrue(math.isinf(value["limit"]))
