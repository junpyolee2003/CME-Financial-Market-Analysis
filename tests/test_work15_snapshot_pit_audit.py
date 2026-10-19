import csv,json,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
from scripts.work15_snapshot_pit_audit import audit_snapshot
from services.trading.bplus.work15.features import SERIES
class Tests(unittest.TestCase):
 def make_sample(self,d):
  root=Path(d);base=root/"data/runtime/competition2026/work15_multisource/snapshot-test"
  (base/"alfred/raw").mkdir(parents=True)
  (base/"market_inputs/raw").mkdir(parents=True)
  alfred=[]
  market=[]
  for s in SERIES:
   alfred.append({"series_id":s,"status":"ok"})
   (base/"alfred/raw"/(s+"_all_releases.csv")).write_text("a,b\n1,2\n3,4\n5,6\n")
  for s in ("DGS20","ZW","SKEW","MOVE"):
   market.append({"series_id":s,"status":"ok"})
   (base/"market_inputs/raw"/(s+".csv")).write_text("a,b\n1,2\n3,4\n5,6\n")
  for fn,rows in ((base/"alfred/_status.csv",alfred),(base/"market_inputs/_status.csv",market)):
   with fn.open("w",newline="") as f:
    w=csv.DictWriter(f,fieldnames=["series_id","status"]);w.writeheader();w.writerows(rows)
  (base/"alfred/release_calendar.csv").write_text("series_id,first_release_date\nCPIAUCSL,2026-09-01\n")
  (base/"report.json").write_text(json.dumps({"snapshot_path":str(base.relative_to(root)),
    "providers":{"ALFRED":{"series":alfred},"MARKET":{"series":market},
    "OFFICIAL_RSS":{"feeds":[{"channel":"FED_PRESS","status":"RECEIVED","records":1}]}}}))
  record={"kind":"news","channel":"FED_PRESS","message_id":"m1",
          "published_at":"2026-10-18T15:00:00+00:00",
          "received_at":"2026-10-19T02:00:00+00:00",
          "available_at":"2026-10-19T02:00:00+00:00",
          "source":"OFFICIAL_RSS_FIRST_SEEN","source_receipt_verified":True}
  (base/"official_rss_receipts.jsonl").write_text(json.dumps(record)+"\n")
  return root,base
 def test_snapshot_verifies_but_future_receipt_does_not_backdate(self):
  with tempfile.TemporaryDirectory() as d:
   root,base=self.make_sample(d)
   result=audit_snapshot(root,base,
      price_audit={"latest_decision_at":"2026-10-19T01:00:00Z",
                   "research_feature_ready":True})
   self.assertEqual(result["status"],"GATE3_VERIFIED_GATE4_BLOCKED")
   self.assertEqual(result["gate3"]["official_rss_first_seen_count"],1)
   self.assertEqual(result["gate4"]["verified_news_receipts_before_price_decision"],0)
   self.assertFalse(result["execution_permitted"])
 def test_missing_raw_series_blocks(self):
  with tempfile.TemporaryDirectory() as d:
   root,base=self.make_sample(d)
   (base/"market_inputs/raw/MOVE.csv").unlink()
   result=audit_snapshot(root,base,price_audit={"latest_decision_at":"2026-10-19T01:00:00Z"})
   self.assertEqual(result["status"],"GATE3_BLOCKED")
 def test_unapproved_snapshot_path_blocks(self):
  with tempfile.TemporaryDirectory() as d:
   result=audit_snapshot(d,Path(d)/"elsewhere",price_audit={})
   self.assertEqual(result["status"],"BLOCKED")
if __name__=="__main__":unittest.main()
