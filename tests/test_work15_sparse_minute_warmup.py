"""Sparse real MNQ observations must wait, not trip AUTO_SHADOW_FAILED."""
import unittest
import pandas as pd
from services.trading.bplus.work15.features import shadow_frame

CASE={'work':'work14','effective_variant':'selected','group':'P'}

class SparseMinuteWarmupTests(unittest.TestCase):
    def test_complete_interval_without_preexisting_segment(self):
        now=pd.Timestamp.now(tz='UTC').floor('15min')+pd.Timedelta(minutes=1)
        rows=[]
        for i in range(15):
            start=now-pd.Timedelta(minutes=16-i)
            rows.append(dict(kind='bar',contract='MNQZ26',start_at=start.isoformat(),
                             received_at=(start+pd.Timedelta(minutes=1)).isoformat(),
                             open=100.,high=100.,low=100.,close=100.,volume=1))
        result,blockers=shadow_frame(rows,now,CASE)
        self.assertIsNone(result)
        self.assertEqual(blockers,['COMPLETED_5M_15M_WARMUP_MISSING'])

    def test_35_complete_m15_bars_still_need_21_daily_closes(self):
        now=pd.Timestamp('2026-10-20T12:01:00+00:00')
        end=now-pd.Timedelta(minutes=1)
        first=end-pd.Timedelta(minutes=525)
        rows=[]
        for i in range(525):
            start=first+pd.Timedelta(minutes=i)
            rows.append(dict(kind='bar',contract='MNQZ26',start_at=start.isoformat(),
                             received_at=(start+pd.Timedelta(minutes=1)).isoformat(),
                             open=100.,high=100.,low=100.,close=100.,volume=1))
        result,blockers=shadow_frame(rows,now,CASE)
        self.assertIsNone(result)
        self.assertEqual(blockers,['PRIOR_20DAY_MNQ_CONTEXT_MISSING'])

    def test_old_warm_segment_cannot_authorize_new_cold_segment(self):
        now=pd.Timestamp('2026-10-20T12:16:00+00:00')
        rows=[]
        old_start=pd.Timestamp('2026-10-01T00:00:00+00:00')
        for i in range(525):
            t=old_start+pd.Timedelta(minutes=i)
            rows.append(dict(kind='bar',contract='MNQZ26',
                start_at=t.isoformat(),
                received_at=(t+pd.Timedelta(minutes=1)).isoformat(),
                open=100.,high=100.,low=100.,close=100.,volume=1))
        recent_start=now-pd.Timedelta(minutes=16)
        for i in range(15):
            t=recent_start+pd.Timedelta(minutes=i)
            rows.append(dict(kind='bar',contract='MNQZ26',
                start_at=t.isoformat(),
                received_at=(t+pd.Timedelta(minutes=1)).isoformat(),
                open=100.,high=100.,low=100.,close=100.,volume=1))
        frame,blockers=shadow_frame(rows,now,CASE)
        self.assertIsNone(frame)
        self.assertEqual(blockers,['COMPLETED_5M_15M_WARMUP_MISSING'])

    def test_sparse_minutes_return_explicit_blocker(self):
        now=pd.Timestamp.now(tz='UTC').floor('min')
        rows=[]
        for i in range(1,12,2):
            start=now-pd.Timedelta(minutes=i)
            rows.append(dict(kind='bar',contract='MNQZ26',start_at=start.isoformat(),
                             received_at=(start+pd.Timedelta(minutes=1)).isoformat(),
                             open=100.,high=100.,low=100.,close=100.,volume=1))
        result, blockers=shadow_frame(rows,now,CASE)
        self.assertIsNone(result)
        self.assertEqual(blockers,['COMPLETED_5M_15M_WARMUP_MISSING'])

if __name__=='__main__':
    unittest.main()
