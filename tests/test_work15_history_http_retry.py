"""Regression tests for bounded fail-closed o3103 HTTP handling."""
import unittest
from services.trading.ls_mnq_history import fetch_page, HistoryError

class FakeClient:
    def __init__(self, status):
        self.status = status
        self.calls = 0
    def post(self, *args, **kwargs):
        self.calls += 1
        return FakeResponse(self.status)

class FakeResponse:
    def __init__(self, status):
        self.status_code = status

class HTTPClassificationTests(unittest.TestCase):
    def test_429(self):
        self.assert_error(429, "CHART_HTTP_429_RATE_LIMIT")
    def test_503(self):
        self.assert_error(503, "CHART_HTTP_5XX_SERVER")
    def test_401(self):
        self.assert_error(401, "CHART_HTTP_AUTH_REJECTED")
    def test_403(self):
        self.assert_error(403, "CHART_HTTP_AUTH_REJECTED")
    def test_404(self):
        self.assert_error(404, "CHART_HTTP_OTHER_STATUS")
    def assert_error(self, status, expected):
        client = FakeClient(status)
        with self.assertRaisesRegex(HistoryError, "^" + expected + "$"):
            fetch_page(client, "not-a-real-token", "MNQZ26", None, "", 10)
        self.assertEqual(client.calls, 1)

if __name__ == "__main__":
    unittest.main()
