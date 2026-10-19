import unittest
import numpy as np
import pandas as pd
from services.trading.bplus.work15.m15_warmup import diagnose_m15

def prices(n,missing_index=None):
    ix=pd.date_range("2026-10-19T00:00:00Z",periods=n,freq="min")
    if missing_index is not None:ix=ix.delete(missing_index)
    return pd.DataFrame(dict(open=np.ones(len(ix))*24000,high=np.ones(len(ix))*24001,
          low=np.ones(len(ix))*23999,close=np.ones(len(ix))*24000,volume=np.ones(len(ix))),index=ix)
class Tests(unittest.TestCase):
 def test_five_hundred_twenty_five_minutes(self):
    p=prices(525);r=diagnose_m15(p,p.index[-1]+pd.Timedelta(minutes=1))
    self.assertEqual(r["status"],"M15_WARMUP_READY")
    self.assertEqual(r["continuous_complete_m15_bars"],35)
 def test_three_hours_blocked(self):
    p=prices(180);r=diagnose_m15(p,p.index[-1]+pd.Timedelta(minutes=1))
    self.assertEqual(r["status"],"INSUFFICIENT_M15_WARMUP")
    self.assertEqual(r["additional_complete_m15_bars"],23)
 def test_gap_resets(self):
    p=prices(600,missing_index=320)
    r=diagnose_m15(p,p.index[-1]+pd.Timedelta(minutes=1))
    self.assertEqual(r["status"],"INSUFFICIENT_M15_WARMUP")
    self.assertLess(r["continuous_complete_m15_bars"],35)
 def test_future_bars_excluded(self):
    p=prices(525);r=diagnose_m15(p,p.index[200])
    self.assertEqual(r["status"],"INSUFFICIENT_M15_WARMUP")
if __name__=="__main__":unittest.main()
