"""Recent research input readiness must not inherit historical warmup."""
import unittest
import pandas as pd
from services.trading.bplus.work12.data import resample_complete

class LatestM15GateTests(unittest.TestCase):
    def test_old_warm_segment_and_recent_cold_segment_are_distinct(self):
        old=pd.date_range('2026-10-01T00:00:00Z',periods=525,freq='min')
        new=pd.date_range('2026-10-20T00:00:00Z',periods=15,freq='min')
        z=pd.DataFrame({'open':100.,'high':100.,'low':100.,
                        'close':100.,'volume':1.},index=old.append(new))
        z['segment']=(z.index.to_series().diff().dt.total_seconds()!=60).cumsum().to_numpy()
        m15=resample_complete(z,15)
        segments=(m15.index.to_series().diff()!=pd.Timedelta(minutes=15)).cumsum()
        self.assertGreaterEqual(int(segments.groupby(segments).size().max()),35)
        self.assertEqual(int((segments==segments.iloc[-1]).sum()),1)
if __name__=='__main__':unittest.main()
