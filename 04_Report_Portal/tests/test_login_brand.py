"""Brand the MMG sign-in while preserving the existing portal login contract."""
import base64
from pathlib import Path
from unittest.mock import patch

from test_swms import PortalHTTPCase
import server


class LoginBrand(PortalHTTPCase):
    def test_register_link_survives_sign_in(self):
        url = "/login?register=radio_battery"
        _, headers, _ = self.request("GET", "/?register=radio_battery")
        self.assertEqual(headers["Location"], url)
        _, _, form = self.request("GET", url)
        self.assertIn(b'action="/login?register=radio_battery"', form)
        _, headers, _ = self.request("POST", url, body="username=client&password=test-password")
        self.assertEqual(headers["Location"], "/?register=radio_battery#registers")
        _, headers, _ = self.request("GET", "/?register=other")
        self.assertEqual(headers["Location"], "/login?register=electrical")
        _, headers, _ = self.request("GET", "/?register=unrecognised")
        self.assertEqual(headers["Location"], "/login")

    def test_safety_data_sheets_link_signs_in_to_registers(self):
        target = "/login?register=sds"
        _, headers, _ = self.request("GET", "/?register=sds")
        self.assertEqual(headers["Location"], target)
        _, _, form = self.request("GET", target)
        self.assertIn(b'action="/login?register=sds"', form)
        _, headers, _ = self.request("POST", target, body="username=client&password=test-password")
        self.assertEqual(headers["Location"], "/?register=sds#registers")
        with patch.object(server, "is_mmg", return_value=False):
            _, headers, _ = self.request("GET", "/?register=sds")
            self.assertEqual(headers["Location"], "/login")

    def test_mmg_login_uses_fixed_job_logo_or_text_and_carries_login_errors(self):
        code, _, body = self.request("GET", "/login")
        self.assertEqual(code, 200)
        self.assertIn(b'<span class="brand-client">MMG</span>', body)
        self.assertIn(b'<span class="portal-site"><b>COATES</b><span>Dugald River</span></span>', body)
        self.assertIn(b'<h1>Sign in to MyGear HQ</h1>', body)
        self.assertIn(b'method="post" action="/login"', body)
        self.assertNotIn(b"Test Manager", body)
        logo = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/qooAAAAASUVORK5CYII=")
        (Path(server.JOB_DIR) / "logo.png").write_bytes(logo)
        code, _, failed = self.request("POST", "/login", body="username=unknown&password=wrong",
                                       headers={"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(code, 401)
        self.assertIn(b'<img src="data:image/png;base64,' + base64.b64encode(logo) + b'" alt="MMG">', failed)
        self.assertIn(b'role="alert"', failed)
        self.assertNotIn(b'password=wrong', failed)

    def test_other_project_keeps_generic_portal_heading(self):
        with patch.object(server, "is_mmg", return_value=False), patch.dict("os.environ", {"PORTAL_NAME":"Example Tool Store"}):
            code, _, body = self.request("GET", "/login")
        self.assertEqual(code, 200)
        self.assertIn(b'<div class="brand">COATES</div>', body)
        self.assertIn(b'<h1>Sign in to the Example Tool Store</h1>', body)
        self.assertNotIn(b"brand-lockup", body)
        self.assertNotIn(b"MMG", body)
