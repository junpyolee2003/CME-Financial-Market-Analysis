import unittest
from unittest.mock import patch
from scripts.work15_gold_news_feed_pull import pull
from datetime import datetime,timezone

class Reply:
    status=200
    headers={'Content-Length':'75'}
    def __enter__(self):return self
    def __exit__(self,*a):return False
    def read(self,n):return b'{"schema":"gold.work15.news.v1","items":[]}'

class NewsFeedTests(unittest.TestCase):
    def test_rejects_http(self):
        with self.assertRaises(ValueError):
            pull('http://example.com','x'*40,'','',datetime.now(timezone.utc).isoformat())
    @patch('scripts.work15_gold_news_feed_pull.urllib.request.urlopen',return_value=Reply())
    def test_authorized_read_only_poll(self,req):
        rows,items=pull('https://news.example.com','x'*40,'2026-10-20T01:00:00Z','A','2026-10-20T10:00:00Z')
        self.assertEqual((rows,items),([],[]))
        uri=req.call_args.args[0]
        self.assertIn('since=',uri.full_url)
        self.assertIn('after_id=A',uri.full_url)
        self.assertEqual(uri.get_header('Authorization'),'Bearer '+'x'*40)
if __name__=='__main__':unittest.main()
