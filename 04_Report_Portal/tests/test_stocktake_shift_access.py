import gzip
import json
from unittest.mock import patch

import server
import stocktake_store
from test_swms import PortalHTTPCase


class ShiftReviewAccess(PortalHTTPCase):
    def test_approved_closeout_lines_are_separate_from_staff_counts_on_all_views(self):
        source = self.root / 'report.html'
        source.write_text('const D={"stocktake": null};')
        approved = [{'kind': 'cons', 'item_id': 'demo-sku', 'reason': 'zero_available'}]
        with patch.object(stocktake_store, 'approved_completions', return_value=approved):
            self.assertEqual(self.request('GET', '/stocktake/entries')[0], 401)
            for user in ('client', 'store', 'testmanager'):
                status, _, body = self.request('GET', '/stocktake/entries', user)
                self.assertEqual(status, 200)
                ledger = json.loads(body)
                self.assertEqual(ledger['approved_completions'], approved)
                self.assertEqual(ledger['entries'], [])
                self.assertEqual(ledger['report_version'], stocktake_store.report_version(source.stat()))

    def test_manager_can_open_review_and_other_screens_keep_their_existing_permissions(self):
        endpoint = "/stocktake/shift-review"
        with patch.object(stocktake_store, "shift_review", return_value={"shifts": []}) as review:
            self.assertEqual(self.request("GET", endpoint)[0], 401)
            for user, can_record in (("client", False), ("store", True)):
                self.assertEqual(self.request("GET", endpoint, user)[0], 403)
                ledger = json.loads(self.request("GET", "/stocktake/entries", user)[2])
                self.assertEqual(ledger["can_record"], can_record)
                self.assertFalse(ledger["can_review_shifts"])
            review.assert_not_called()
            headers = {"X-Portal": "1", "Cookie": "s=" + server._session("testmanager")}
            ledger = json.loads(self.request("GET", "/stocktake/entries", headers=headers)[2])
            self.assertTrue(ledger["can_review_shifts"])
            status, response, data = self.request("GET", endpoint, headers=headers)
            self.assertEqual((status, json.loads(data)), (200, {"shifts": []}))
            self.assertEqual(response["Cache-Control"], "no-store")
            review.assert_called_once_with(str(self.root))
            _, response, data = self.request("GET", endpoint, headers={**headers, "Accept-Encoding": "gzip"})
            self.assertEqual(response["Content-Encoding"], "gzip")
            self.assertEqual(json.loads(gzip.decompress(data)), {"shifts": []})

    def test_client_and_store_see_team_counts_with_half_hour_resolution(self):
        def count(key, time):
            return dict(kind="tool", key=key, sighted="2026-11-27T" + time, who="Demo Controller",
                        action="Physical count", quantity=1)
        model = {"stocktake": {"schedule": stocktake_store.MMG_SCHEDULE, "arrival": "2026-11-27",
                              "departure": "2026-11-28", "asat": "2026-11-27T20:00",
                              "sightings": [count("A", "18:03"), count("A", "18:14"), count("B", "18:36")]}}
        (self.root / "report.html").write_text("const D=" + json.dumps(model) + ";")
        for user in ("client", "store"):
            status, _, body = self.request("GET", "/stocktake/entries", user)
            self.assertEqual(status, 200)
            trends = json.loads(body)["trends"]
            self.assertTrue(trends["team_only"])
            self.assertNotIn("Demo Controller", json.dumps(trends))
            for key in ('"minutes"', '"first"', '"last"', '18:14', '18:36'):
                self.assertNotIn(key, json.dumps(trends))
            night, = (s for s in trends["days"][0]["shifts"] if s["shift"] == "Night")
            team, = night["profiles"]
            self.assertEqual((team["count_events"], team["tools"]), (3, 2))
            self.assertEqual([b["count_events"] for b in team["bins"][:3]], [2, 1, None])
            self.assertEqual(team["bins"][-1]["coverage"], "future")
            self.assertEqual(self.request("GET", "/stocktake/shift-review", user)[0], 403)

    def test_review_is_only_served_for_the_published_mmg_job(self):
        path = self.root / "report.html"
        path.write_text('const D={"stocktake":{"schedule":"Another job"}};')
        self.assertEqual(self.request("GET", "/stocktake/shift-review", "testmanager")[0], 409)
        (self.root / "job" / "kit" / "JOB.txt").write_text("customer: Other")
        self.assertEqual(self.request("GET", "/stocktake/shift-review", "testmanager")[0], 404)

    def test_new_upload_and_portal_count_are_visible_without_restarting(self):
        endpoint = "/stocktake/shift-review"
        path = self.root / "report.html"
        def publish(asat):
            model = {"stocktake": {"schedule": stocktake_store.MMG_SCHEDULE, "asat": asat},
                     "costs": {"roster": [{"name": "Example Controller"}]}}
            tmp = self.root / "new.html"
            tmp.write_text("<html><head></head><body><script>const D=" + json.dumps(model) + ";</script></body></html>")
            tmp.replace(path)

        with patch("stocktake.shift_analysis", return_value={}) as analysis, \
                patch.object(stocktake_store, "all_entries", side_effect=[[], [{"quantity": 1}]]):
            versions = []
            for asat in ("2026-11-27T15:14", "2026-11-28T07:17"):
                publish(asat)
                status, _, review = self.request("GET", endpoint, "testmanager")
                self.assertEqual(status, 200)
                version = json.loads(review)["report_version"]
                page = self.request("GET", "/", "testmanager")[2]
                self.assertIn(f'<meta name="mmg-report-version" content="{version}">'.encode(), page)
                versions.append(version)
            self.assertNotEqual(*versions)
        first, latest = (call.args for call in analysis.call_args_list)
        self.assertEqual((first[0]["asat"], first[2]), ("2026-11-27T15:14", []))
        self.assertEqual((latest[0]["asat"], latest[2]), ("2026-11-28T07:17", [{"quantity": 1}]))
        self.assertEqual(latest[1], [{"name": "Example Controller"}])
        self.assertTrue(latest[3].endswith("+10:00"))
