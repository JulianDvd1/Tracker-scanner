import os
import unittest
from unittest.mock import Mock, patch

import cloud_worker as worker
from dropi_pace import Pace, wait_seconds


class PaceTests(unittest.TestCase):
    def test_half_capacity_and_rotation(self):
        events = {3: [550, 590]}
        for now, allowed in [(600, [0, 2, 4, 6]), (660, [1, 3, 5, 7])]:
            self.assertEqual([i for i in range(8) if not wait_seconds(events, i, now)], allowed)
        self.assertFalse(wait_seconds(events, 1, 900))

    def test_saturation_and_gradual_restart(self):
        events = {0: [590], 4: [599], 6: [600]}
        for i in range(8):
            self.assertEqual(wait_seconds(events, i, 600), 300 + i * 3)
            self.assertFalse(wait_seconds(events, i, 922))

    @patch.dict(os.environ, SCAN_ID="123-1", PACE_TOKEN="test", GITHUB_SHA="abc")
    def test_exchange_across_repos(self):
        a, b = Pace(1), Pace(5)
        a.client = Mock()
        a.client.post.return_value.json.return_value = {"id": 12}
        a.client.patch.return_value.json.return_value = {"id": 12}
        a.limit(True)
        a.limit(False)
        data = a.client.patch.call_args.kwargs["json"]
        self.assertEqual(data["name"], b.name)
        b.client = Mock()
        b.client.get.return_value.json.side_effect = [
            {"check_runs": [dict(data, app={"slug": "github-actions"})]}, {"check_runs": []}]
        b.poll()
        self.assertEqual(a.events, b.events)
        self.assertEqual(b.client.get.call_count, 2)

    def test_recover_only_missing_page(self):
        with patch.object(worker, "fetch_page_direct", side_effect=[
                worker.NetworkExhausted(), ([], False), ([], False)]) as fetch:
            self.assertEqual(list(worker.scan_pages(None, "", [1, 2])), [(2, []), (1, [])])
            self.assertEqual([c.args[1] for c in fetch.call_args_list], [1, 2, 1])

    @patch.object(worker.time, "sleep")
    def test_vip_and_general_ranges(self, sleep):
        session = worker.requests.Session()
        for vip, minimum in [(True, 24), (False, 16)]:
            worker.pause_after_success(session, vip)
            self.assertTrue(minimum <= sleep.call_args.args[0] <= minimum + 4)
