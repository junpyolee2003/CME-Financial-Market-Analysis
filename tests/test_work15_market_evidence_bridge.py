"""Market evidence cannot become executable by chart match alone."""
import tempfile,unittest
from pathlib import Path
from services.trading.bplus.work15.market_evidence_bridge import stage_market_match
class MarketEvidenceTests(unittest.TestCase):
 def test_durable_match_is_research_only(self):
  candidate={"status":"UNCERTIFIED_CANDIDATE","contract":"MNQZ26",
    "end_at":"2026-10-19T14:00:00+00:00","open":24000.0,
    "high":24001.0,"low":23999.0,"close":24000.25,"volume":10}
  checked={"status":"MATCHED_RESEARCH_ONLY","contract":"MNQZ26",
    "bar_close_time_utc":"2026-10-19T14:00:00+00:00",
    "provider_clock_verified":False,"roll_verified":False,"execution_permitted":False}
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"work15.sqlite"
   a=stage_market_match(candidate,checked,path=p)
   self.assertEqual(a["status"],"RESEARCH_MARKET_MATCH_STAGED")
   self.assertFalse(a["execution_permitted"])
   self.assertTrue(stage_market_match(candidate,checked,path=p)["duplicate"])
   altered=dict(candidate,close=24001.25)
   with self.assertRaisesRegex(ValueError,"MARKET_EVIDENCE_CONFLICT"):
    stage_market_match(altered,checked,path=p)
 def test_unverified_forged_promotion_is_blocked(self):
  c={"status":"UNCERTIFIED_CANDIDATE","contract":"MNQZ26"}
  m={"status":"MATCHED_RESEARCH_ONLY","contract":"MNQZ26",
   "provider_clock_verified":True,"roll_verified":True,"execution_permitted":True}
  self.assertEqual(stage_market_match(c,m)["status"],"BLOCKED_UNVERIFIED_MARKET_EVIDENCE")
if __name__=="__main__":unittest.main()
