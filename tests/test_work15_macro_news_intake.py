import json,tempfile,unittest
from pathlib import Path
from scripts.work15_macro_news_intake import intake
class Tests(unittest.TestCase):
 def test_empty_sources_fail_closed(self):
  result=intake("/not-real/macro.jsonl","/not-real/news.jsonl","2026-10-19T01:00:00Z")
  self.assertEqual(result["status"],"BLOCKED")
  self.assertFalse(result["execution_permitted"])
 def test_news_only_not_full_ready(self):
  with tempfile.TemporaryDirectory() as d:
   news=Path(d)/"news.jsonl";mac=Path(d)/"macro.jsonl"
   mac.write_text("")
   news.write_text(json.dumps({"kind":"news","channel":"test","message_id":"m1",
     "published_at":"2026-10-19T00:00:00Z","received_at":"2026-10-19T00:01:00Z",
     "available_at":"2026-10-19T00:01:00Z"})+"\\n")
   r=intake(mac,news,"2026-10-19T01:00:00Z")
   self.assertEqual(r["news_count"],1)
   self.assertEqual(r["status"],"WAITING_FOR_VERIFIED_MACRO_NEWS")
 def test_future_news_blocks(self):
  with tempfile.TemporaryDirectory() as d:
   n=Path(d)/"n";m=Path(d)/"m";m.write_text("")
   n.write_text(json.dumps({"kind":"news","channel":"t","message_id":"m1",
   "published_at":"2026-10-20T00:00:00Z","received_at":"2026-10-20T00:00:00Z",
   "available_at":"2026-10-20T00:00:00Z"})+"\\n")
   self.assertEqual(intake(m,n,"2026-10-19T01:00:00Z")["status"],"BLOCKED")
if __name__=="__main__":unittest.main()
