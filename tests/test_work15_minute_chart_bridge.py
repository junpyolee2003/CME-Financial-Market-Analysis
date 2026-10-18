"""Offline tests for Work15 chart crosscheck: cannot claim independent provider clock."""
import unittest
from datetime import datetime,timezone
from services.trading.bplus.work15.minute_chart_bridge import crosscheck

class BridgeTests(unittest.TestCase):
    def test_fail_closed_without_candidate(self):
        r=crosscheck({"status":"BLOCKED"},[],contract="MNQZ26",received_at=datetime.now(timezone.utc))
        self.assertEqual(r["status"],"BLOCKED")
    def test_fail_closed_wrong_contract(self):
        r=crosscheck({"status":"UNCERTIFIED_CANDIDATE","contract":"MNQU26"},[],
                     contract="MNQZ26",received_at=datetime.now(timezone.utc))
        self.assertEqual(r["reason"],"CONTRACT_MISMATCH")
if __name__=="__main__":
    unittest.main()
