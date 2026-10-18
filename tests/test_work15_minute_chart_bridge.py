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
    def test_future_candle_ignored_target_compared(self):
        from datetime import timedelta
        from zoneinfo import ZoneInfo
        now=datetime(2026,10,19,7,28,30,tzinfo=timezone.utc)
        end=datetime(2026,10,19,7,28,tzinfo=timezone.utc)
        def row(close, price):
            local=close.astimezone(ZoneInfo("America/Chicago"))
            return dict(local_date=local.strftime("%Y%m%d"),local_time=local.strftime("%H%M%S"),
                        open=price,high=price,low=price,close=price,volume=3)
        candidate=dict(status="UNCERTIFIED_CANDIDATE",contract="MNQZ26",
                       end_at=end.isoformat(),open=24000,high=24000,low=24000,close=24000,volume=3)
        result=crosscheck(candidate,[row(end,24000),row(end+timedelta(minutes=1),24001)],
                          contract="MNQZ26",received_at=now)
        self.assertEqual(result["status"],"MATCHED_RESEARCH_ONLY")
        self.assertFalse(result["provider_clock_verified"])
        self.assertFalse(result["roll_verified"])

if __name__=="__main__":
    unittest.main()
