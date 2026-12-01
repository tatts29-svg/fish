"""Exercise the staff stocktake chart with dated shifts and recorded recounts."""
import shutil
import sys
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT))
import stocktake

from test_stocktake_shift_analysis import DAY, NEXT, at, model, plan, scan, stock

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright and shutil.which("chromium"), "Chromium and Playwright needed")
class StocktakeChart(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        records = model([stock("A"), stock("B")], [
            scan("A", "12:03", "Day operator"),
            scan("B", "18:00", "Night operator"),
            scan("B", "00:04", "Night operator", day=NEXT),
            scan("A", "06:10", "Day operator", day=NEXT),
            scan("A", "06:32", "Day operator", day=NEXT),
            scan("B", "07:08", "Day operator", day=NEXT),
        ], cutoff=at("07:10", NEXT))
        roster = [plan("Day operator"), plan("Night operator", "Night"), plan("Day operator", day=NEXT)]
        cls.trends = stocktake.shift_analysis(records, roster)["trends"]
        runner = sync_playwright().start()
        cls.addClassCleanup(runner.stop)
        cls.browser = runner.chromium.launch(executable_path=shutil.which("chromium"),
                                             args=["--no-sandbox", "--disable-dev-shm-usage"])
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        page = self.browser.new_page(viewport={"width": 390, "height": 850}, reduced_motion="reduce")
        self.addCleanup(page.close)
        page.set_content('<main><div id="stocktake-trend"></div></main>')
        page.add_style_tag(path=KIT / "shift_trends.css")
        page.add_script_tag(path=KIT / "shift_trends.js")
        page.evaluate("""data => MMGShiftTrends.mount(document.querySelector('#stocktake-trend'),
                                                      'stocktake', data)""", self.trends)
        self.page = page
        self.date = page.locator("[data-day]")
        self.person = page.locator("[data-person]")
        self.slider = page.locator('.stx-slider input')
        self.metrics = page.locator(".stx-metric strong")

    def test_changing_shift_keeps_the_named_person_until_team_is_explicitly_selected(self):
        self.date.select_option(DAY)
        self.page.locator('[data-shift="Day"]').click()
        self.person.select_option(label="Day operator")
        self.assertEqual(self.metrics.all_text_contents(), ["1", "1"])
        self.page.locator('[data-shift="Night"]').click()
        self.assertEqual(self.person.input_value(), "Day operator")
        self.assertIn("Day operator", self.page.locator("[data-content]").inner_text())
        self.assertEqual(self.metrics.count(), 0)

        self.person.select_option(label="All stocktakers")
        self.assertEqual(self.metrics.all_text_contents(), ["2", "1"])
        self.assertEqual(self.slider.get_attribute("max"), "23")
        self.page.locator('[data-shift="Day"]').click()
        self.person.select_option(label="Day operator")
        self.assertEqual(self.metrics.all_text_contents(), ["1", "1"])

    def test_current_day_stops_at_the_last_observed_half_hour_and_shows_recounts(self):
        self.date.select_option(NEXT)
        self.page.locator('[data-shift="Day"]').click()
        self.person.select_option(label="Day operator")
        self.assertEqual(self.metrics.all_text_contents(), ["3", "2"])
        self.assertEqual(self.slider.get_attribute("max"), "2")
        self.assertIn("07:10", self.page.locator(".stx-charthead").inner_text())
        self.slider.focus()
        self.slider.press("End")
        self.page.locator("details summary").click()
        self.assertIn("07:08", self.page.locator("[data-detail]").inner_text())

    def test_print_contains_the_recorded_overnight_curve_and_team_context(self):
        self.date.select_option(DAY)
        self.page.locator('[data-shift="Night"]').click()
        self.person.select_option(label="All stocktakers")
        self.page.emulate_media(media="print")
        self.assertFalse(self.person.is_visible())
        printed = self.page.locator("#stocktake-trend").inner_text()
        self.assertIn("All stocktakers", printed)
        self.assertIn("27 Nov", printed)
        self.assertIn("28 Nov", printed)
        self.assertTrue(self.page.locator(".stx-print-line").first.is_visible())

    def test_observed_counts_without_export_coverage_draw_only_consecutive_readings(self):
        current = model([stock("A")], [scan("A", t, "Day operator") for t in ("06:03","06:37","08:08")],
                        cutoff=at("08:30"), windows=[])
        trends = stocktake.shift_analysis(current)["trends"]
        self.page.evaluate("data=>MMGShiftTrends.mount(document.querySelector('#stocktake-trend'),'stocktake',data)",trends)
        self.page.locator('[data-shift="Day"]').click()
        curves=self.page.locator('[data-tube-shape]')
        self.assertEqual(curves.count(),1)
        self.assertEqual(self.page.locator('.stx-dot.tone-count').count(),3)
        # Two adjacent observed half hours support one segment. The unknown
        # interval before 08:08 leaves that third point isolated.
        self.assertLess(float(curves.get_attribute('d').split()[-2]),750)
