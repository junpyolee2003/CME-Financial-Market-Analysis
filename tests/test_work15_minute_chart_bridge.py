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

    def test_delayed_recheck_remains_research_only(self):
        from datetime import timedelta
        from zoneinfo import ZoneInfo
        end=datetime(2026,10,19,7,28,tzinfo=timezone.utc)
        loc=end.astimezone(ZoneInfo('America/Chicago'))
        row=dict(local_date=loc.strftime('%Y%m%d'),local_time=loc.strftime('%H%M%S'),
                 open=24000,high=24001,low=23999,close=24000.25,volume=10)
        candidate=dict(status='UNCERTIFIED_CANDIDATE',contract='MNQZ26',
                       end_at=end.isoformat(),open=24000,high=24001,
                       low=23999,close=24000,volume=12)
        when=end+timedelta(seconds=75)
        expired=crosscheck(candidate,[row],contract='MNQZ26',received_at=when)
        self.assertEqual(expired['reason'],'NONCONTEMPORANEOUS_CHART')
        delayed=crosscheck(candidate,[row],contract='MNQZ26',
                           received_at=when,max_age_seconds=120)
        self.assertEqual(delayed['comparison_class'],'PRICE_AND_VOLUME_MISMATCH')
        self.assertEqual(delayed['volume_delta_chart_minus_ovc'],'-2')
        self.assertFalse(delayed['execution_permitted'])

    def test_neighbor_alignment_reports_without_approving(self):
        from datetime import timedelta
        from zoneinfo import ZoneInfo
        end=datetime(2026,10,19,7,28,tzinfo=timezone.utc)
        def row(at,price):
            loc=at.astimezone(ZoneInfo('America/Chicago'))
            return dict(local_date=loc.strftime('%Y%m%d'),
                        local_time=loc.strftime('%H%M%S'),
                        open=price,high=price,low=price,close=price,volume=3)
        candidate=dict(status='UNCERTIFIED_CANDIDATE',contract='MNQZ26',
                       end_at=end.isoformat(),open=24000,high=24000,
                       low=24000,close=24000,volume=3)
        result=crosscheck(candidate,[row(end,24001),row(end+timedelta(minutes=1),24000)],
                          contract='MNQZ26',received_at=end+timedelta(seconds=10))
        self.assertEqual(result['status'],'BLOCKED')
        self.assertTrue(result['neighbor_chart_alignment']['1']['exact_ohlcv_match'])
        self.assertFalse(result['execution_permitted'])

    def test_stream_continuity_evidence_is_diagnostic_only(self):
        from datetime import timedelta
        from zoneinfo import ZoneInfo
        end=datetime(2026,10,19,7,28,tzinfo=timezone.utc)
        local=end.astimezone(ZoneInfo('America/Chicago'))
        row=dict(local_date=local.strftime('%Y%m%d'),
                 local_time=local.strftime('%H%M%S'),
                 open=24001,high=24001,low=24001,close=24001,volume=11)
        candidate=dict(status='UNCERTIFIED_CANDIDATE',contract='MNQZ26',
                       end_at=end.isoformat(),open=24000,high=24000,
                       low=24000,close=24000,volume=10,messages=5,
                       dual_clock_checked_messages=5,sum_trdq=10,
                       totq_delta=10,baseline_totq=100)
        r=crosscheck(candidate,[row],contract='MNQZ26',
                     received_at=end+timedelta(seconds=12))
        self.assertEqual(r['comparison_class'],'PRICE_AND_VOLUME_MISMATCH')
        self.assertTrue(r['stream_integrity']['dual_clock_all_messages'])
        self.assertTrue(r['stream_integrity']['cumulative_delta_matches_volume'])
        self.assertTrue(r['stream_integrity']['sum_trade_quantity_matches_volume'])
        self.assertIsNone(r['boundary_trade_distribution'])
        self.assertFalse(r['execution_permitted'])

    def test_mismatch_reports_exact_fields(self):
        from zoneinfo import ZoneInfo
        end=datetime(2026,10,19,7,28,tzinfo=timezone.utc)
        loc=end.astimezone(ZoneInfo("America/Chicago"))
        row=dict(local_date=loc.strftime("%Y%m%d"),local_time=loc.strftime("%H%M%S"),
                 open=24000,high=24001,low=23999,close=24000.25,volume=10)
        candidate=dict(status="UNCERTIFIED_CANDIDATE",contract="MNQZ26",
            end_at=end.isoformat(),open=24000,high=24001,low=23999,close=24000,volume=12)
        result=crosscheck(candidate,[row],contract="MNQZ26",
            received_at=datetime(2026,10,19,7,28,5,tzinfo=timezone.utc))
        self.assertEqual(result["reason"],"OVC_CHART_OHLCV_MISMATCH")
        self.assertEqual(set(result["differences"]),{"close","volume"})
        self.assertFalse(result["execution_permitted"])

if __name__=="__main__":
    unittest.main()
