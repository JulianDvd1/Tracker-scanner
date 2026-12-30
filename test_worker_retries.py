import unittest
from unittest.mock import Mock, patch

import cloud_worker as worker


def response(status, body=None, headers=None):
    return Mock(status_code=status, headers=headers or {}, json=Mock(return_value=body), text="")


class RetryTests(unittest.TestCase):
    @patch.object(worker.time, "sleep")
    def test_gradual_recovery(self, sleep):
        session = worker.requests.Session()
        worker.slow_down(session)
        worker.slow_down(session)
        for expected in [28.8, 23.0, 18.4, 16, 16]:
            for _ in range(15):
                worker.pause_after_success(session)
            self.assertEqual(session.dropi_interval, expected)
        self.assertTrue(36 <= sleep.call_args_list[14].args[0] <= 40)

    @patch.object(worker.time, "sleep")
    def test_new_limit_restarts_recovery(self, sleep):
        session = worker.requests.Session()
        worker.slow_down(session)
        for _ in range(14):
            worker.pause_after_success(session)
        session.post = Mock(side_effect=[response(429), response(200, {"isSuccess": True})])
        worker.fetch_supplier_direct(session, 123, 1, "test")
        self.assertEqual(session.dropi_interval, 36)
        self.assertEqual(session.dropi_successes, 1)

    @patch.object(worker.time, "sleep")
    @patch.object(worker.random, "uniform", return_value=0)
    def test_network_outage_retries_same_page_after_four_timeouts(self, _random, _sleep):
        session = Mock()
        del session.dropi_interval
        session.post.side_effect = [worker.requests.exceptions.ReadTimeout()] * 4 + [response(200, {"isSuccess": True, "objects": [{"id": 1}]})]
        result, _ = worker.fetch_page_direct(session, 941, "test")
        self.assertEqual(result, [{"id": 1}])
        self.assertEqual(session.post.call_count, 5)
        self.assertTrue(all(call.kwargs["json"]["startData"] == 940 * worker.PAGE_SIZE for call in session.post.call_args_list))

    @patch.object(worker.time, "sleep")
    @patch.object(worker.random, "uniform", return_value=0)
    def test_persistent_network_outage_fails_without_skipping(self, _random, _sleep):
        session = Mock()
        session.post.side_effect = worker.requests.exceptions.ReadTimeout()
        with self.assertRaisesRegex(RuntimeError, "fallo de red tras 12 intentos"):
            worker.fetch_page_direct(session, 941, "test")
        self.assertEqual(session.post.call_count, 12)

    @patch.object(worker.time, "sleep")
    @patch.object(worker.random, "uniform", return_value=0)
    def test_rate_limit_retries_same_page_and_slows_down(self, _random, sleep):
        session = Mock()
        del session.dropi_interval
        session.post.side_effect = [response(429, headers={"Retry-After": "120"}), response(200, {"isSuccess": True, "objects": [{"id": 1}]})]
        result, _ = worker.fetch_page_direct(session, 7, "test")
        self.assertEqual(result, [{"id": 1}])
        self.assertEqual(session.post.call_count, 2)
        self.assertEqual(session.post.call_args_list[0].kwargs["json"], session.post.call_args_list[1].kwargs["json"])
        self.assertEqual(session.dropi_interval, 24.0)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [120.0, 24.0])

    @patch.object(worker.time, "sleep")
    @patch.object(worker.random, "uniform", return_value=0)
    def test_exhausted_supplier_does_not_look_successful(self, _random, _sleep):
        session = Mock()
        del session.dropi_interval
        session.post.return_value = response(429)
        with self.assertRaises(RuntimeError):
            worker.fetch_supplier_direct(session, 123, 1, "test")
        self.assertEqual(session.post.call_count, 4)

    @patch.object(worker.time, "sleep")
    def test_invalid_page_response_fails(self, _sleep):
        session = Mock()
        del session.dropi_interval
        session.post.return_value = response(200, {"isSuccess": False, "message": "error"})
        with self.assertRaises(RuntimeError):
            worker.fetch_page_direct(session, 3, "test")


if __name__ == "__main__":
    unittest.main()
