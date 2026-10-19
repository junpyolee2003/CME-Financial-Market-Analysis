import unittest
from datetime import datetime,timezone
from scripts.work15_official_rss import parse_feed,collect
RSS=b'''<rss><channel><item><title>FOMC releases statement</title>
<guid>https://example.org/statement1</guid>
<pubDate>Fri, 16 Oct 2026 14:00:00 GMT</pubDate></item></channel></rss>'''
class Tests(unittest.TestCase):
 def test_receipt_is_not_backdated(self):
  at=datetime(2026,10,19,2,0,tzinfo=timezone.utc)
  rows,skipped=parse_feed(RSS,"FED_PRESS",at)
  self.assertEqual(len(rows),1)
  self.assertEqual(rows[0]["available_at"],at.isoformat())
  self.assertNotEqual(rows[0]["available_at"],rows[0]["published_at"])
  self.assertFalse(rows[0]["historical_publication_receipt_verified"])
 def test_bad_xml_fails_closed(self):
  with self.assertRaises(Exception):parse_feed(b"not xml","FED_PRESS",datetime.now(timezone.utc))
 def test_official_feed_collection(self):
  at=datetime(2026,10,19,2,0,tzinfo=timezone.utc)
  rows,status=collect(feeds={"FED_PRESS":"https://www.federalreserve.gov/feeds/press_all.xml"},
     fetch=lambda url: RSS,clock=lambda:at)
  self.assertEqual(status[0]["status"],"RECEIVED")
  self.assertEqual(rows[0]["channel"],"FED_PRESS")
if __name__=="__main__":unittest.main()
