import tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
from scripts.work15_multisource_collect import run
class Tests(unittest.TestCase):
 def test_disabled_all_keeps_execution_blocked(self):
  with tempfile.TemporaryDirectory() as d:
   report=run(d,now=datetime(2026,10,19,tzinfo=timezone.utc),
      run_alfred=False,run_market=False,run_news=False)
   self.assertEqual(report["status"],"RESEARCH_MULTI_PROVIDER_INCOMPLETE")
   self.assertFalse(report["execution_permitted"])
   self.assertFalse(report["price_macro_news_model_inference_executed"])
   self.assertTrue((Path(d)/report["snapshot_path"]/"report.json").is_file())
 def test_news_only_cannot_create_model_ready(self):
  with tempfile.TemporaryDirectory() as d:
   report=run(d,now=datetime(2026,10,19,tzinfo=timezone.utc),
     run_alfred=False,run_market=False,
     news_collect=lambda:([{"channel":"FED_PRESS","message_id":"id",
       "kind":"news","received_at":"2026-10-19T00:00:00+00:00"}],
       [{"channel":"FED_PRESS","status":"RECEIVED","records":1}]))
   self.assertEqual(report["providers"]["OFFICIAL_RSS"]["status"],"RECEIVED")
   self.assertFalse(report["production_ready"])
   self.assertFalse((Path(d)/"data/runtime/competition2026/work15_news.jsonl").exists())
if __name__=="__main__":unittest.main()
