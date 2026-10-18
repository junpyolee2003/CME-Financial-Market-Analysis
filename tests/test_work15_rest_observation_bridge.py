import unittest
from datetime import datetime,timezone
from services.trading.bplus.work15.rest_observation_bridge import draft_unverified_observations
class DraftTests(unittest.TestCase):
    def test_stable_but_unverified(self):
        r=draft_unverified_observations({"status":"RESEARCH_STABILITY_ONLY","stable_bars":[{
            "start_at":"2026-10-19T07:05:00+00:00","end_at":"2026-10-19T07:06:00+00:00",
            "open":24000,"high":24001,"low":23999,"close":24000.25,"volume":20}]},
            received_at=datetime(2026,10,19,7,06,20,tzinfo=timezone.utc))
        self.assertEqual(r["status"],"DRAFT_ONLY_NOT_SUBMITTED")
        self.assertFalse(r["observations"][0]["provider_clock_verified"])
        self.assertFalse(r["execution_permitted"])
    def test_block_missing_clock(self):
        r=draft_unverified_observations({"status":"RESEARCH_STABILITY_ONLY","stable_bars":[{}]})
        self.assertEqual(r["status"],"BLOCKED")
    def test_block_unstable(self):
        r=draft_unverified_observations({"status":"BLOCKED"},received_at=datetime.now(timezone.utc))
        self.assertEqual(r["status"],"BLOCKED")
if __name__=="__main__":unittest.main()
