"""Exercise the optional preview chart's measured cursor and explicit playback in Chromium."""
import shutil
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright


APP = Path(__file__).resolve().parents[1]


class StoryPlayback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=shutil.which("chromium"),
                                             args=["--no-sandbox", "--disable-dev-shm-usage"])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        self.page = self.browser.new_page(viewport={"width":390, "height":760}, reduced_motion="reduce")
        self.addCleanup(self.page.close)
        self.page.set_content('<figure id="plot"><svg id="chart" viewBox="0 0 480 88"></svg>'
                              '<details class="sp-trace-values"><summary>Counts</summary></details></figure>'
                              '<div style="height:2300px"></div>')
        self.page.add_script_tag(path=APP / "qr_story_playback.js")
        self.page.evaluate("""() => {
          window.samples=[{label:'18:00',issued:0,returned:0},{label:'19:00',issued:4,returned:2},{label:'20:00',issued:0,returned:6}];
          window.mount=(p=samples)=>MMGStoryPlayback.attach(document.querySelector('#plot'),document.querySelector('#chart'),
            p,{left:15,width:450,baseline:77,height:62,max:6});
          window.cleanup=mount();
        }""")
        self.page.clock.install(time='2026-11-28T08:00:00Z')
        self.page.clock.pause_at('2026-11-28T08:01:00Z')
        self.toggle = self.page.locator('.sp-playback-toggle')
        self.scrub = self.page.locator('.sp-playback-scrub')
        self.issued = self.page.locator('.sp-play-cursor[data-series="issued"]')
        self.returned = self.page.locator('.sp-play-cursor[data-series="returned"]')

    def step(self, duration):
        self.page.clock.run_for(duration)

    def test_real_points_sparse_counts_and_replay_with_reduced_motion(self):
        self.step(2000)
        self.assertEqual(self.scrub.input_value(), '0')
        self.assertEqual(self.page.locator('.sp-playback-time').inner_text(), '18:00 AEST')
        self.toggle.evaluate('(button)=>button.click()')
        self.step(849)
        self.assertEqual(self.issued.get_attribute('cx'), '15')
        self.step(1)
        self.assertEqual(self.scrub.input_value(), '1')
        self.assertEqual(self.issued.get_attribute('cx'), '240')
        self.assertAlmostEqual(float(self.issued.get_attribute('cy')), 77-62*4/6)
        self.assertAlmostEqual(float(self.returned.get_attribute('cy')), 77-62*2/6)
        self.assertEqual(self.scrub.get_attribute('aria-valuetext'),'19:00 AEST, Issued 4, Returned 2')
        self.step(850)
        self.assertEqual(self.toggle.inner_text(),'Replay')
        self.step(2000)
        self.assertEqual(self.scrub.input_value(),'2')
        self.toggle.click()
        self.assertEqual(self.scrub.input_value(),'0')
        self.toggle.click()
        self.step(900)
        self.assertEqual(self.scrub.input_value(),'0')

    def test_keyboard_hidden_offscreen_and_cleanup(self):
        self.scrub.focus()
        self.scrub.press('End')
        self.assertEqual(self.scrub.input_value(),'2')
        self.scrub.press('ArrowLeft')
        self.assertEqual(self.scrub.input_value(),'1')
        self.toggle.click()
        self.page.evaluate("""() => {
          Object.defineProperty(document,'hidden',{configurable:true,value:true});
          document.dispatchEvent(new Event('visibilitychange'));
        }""")
        self.step(1100)
        self.assertEqual(self.scrub.input_value(),'1')
        self.assertEqual(self.toggle.inner_text(),'Play')
        self.page.evaluate("() => {delete document.hidden; window.scrollTo(0,0)}")
        self.toggle.click()
        self.page.evaluate('() => window.scrollTo(0,1800)')
        self.step(1000)
        self.assertEqual(self.scrub.input_value(),'1')
        self.assertEqual(self.toggle.inner_text(),'Play')
        self.page.evaluate('() => {window.scrollTo(0,0); window.nextCleanup=mount(); cleanup()}')
        self.assertEqual(self.page.locator('.sp-playback').count(),1)
        self.page.evaluate('() => nextCleanup()')
        self.assertEqual(self.page.locator('.sp-playback,.sp-play-overlay').count(),0)
        self.page.evaluate("""() => {mount(samples.slice(0,1));mount([samples[0],{label:'21:00',issued:null,returned:0}])}""")
        self.assertEqual(self.page.locator('.sp-playback,.sp-play-overlay').count(),0)


if __name__ == '__main__':
    unittest.main()
