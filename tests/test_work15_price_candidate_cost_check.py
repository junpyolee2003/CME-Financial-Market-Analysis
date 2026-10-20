import unittest
import numpy as np,pandas as pd
from scripts.work15_price_candidate_cost_check import score

class PriceCostResearchTests(unittest.TestCase):
    def test_long_short_and_hold_roundtrip_costs(self):
        d=pd.DataFrame({'next_open':[100.,100.,100.],
                        'next_close':[103.,97.,110.]})
        p=np.array([.7,.3,.5])
        r=score(d,p,.6,1)
        self.assertEqual(r['trades'],2)
        # $2/point; 3 favorable points on each trade, less $4 per trade.
        self.assertEqual(r['net_usd'],4.)
        self.assertEqual(score(d,p,.6,4)['net_usd'],-20.)
    def test_no_trades_for_hold(self):
        d=pd.DataFrame({'next_open':[100.],'next_close':[101.]})
        self.assertEqual(score(d,np.array([.5]),.65,4)['trades'],0)
if __name__=='__main__':unittest.main()
