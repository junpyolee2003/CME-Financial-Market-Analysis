"""Integration test: Gold live-source envelope -> Work15 receipt-aware news intake."""
import json
import tempfile
import unittest
from pathlib import Path
from scripts.work15_gold_raw_telegram_bridge import run
from scripts.work15_macro_news_intake import load_records

ASOF='2026-10-20T10:00:00+00:00'
ENVELOPE={'telegramMessageId':123,'channelName':'FinancialJuice',
          'text':'Federal Reserve headline for market monitoring',
          'publishedAt':'2026-10-20T09:58:00Z',
          'receivedAt':'2026-10-20T09:58:05Z',
          'messageUrl':'https://t.me/FinancialJuice/123'}

class GoldToWork15Intake(unittest.TestCase):
    def test_gold_telethon_envelope_to_work15_validated_intake(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);source=base/'gold_envelopes.jsonl';dest=base/'work15_news.jsonl'
            source.write_text(json.dumps(ENVELOPE)+'\n')
            out=run(source,dest,ASOF)
            self.assertEqual(out['messages'],1)
            self.assertFalse(out['connected_to_live_upstream'])
            entries,errors=load_records(dest,ASOF,'news')
            self.assertFalse(errors)
            self.assertEqual(len(entries),1)
            self.assertEqual(entries[0][1]['available_at'],'2026-10-20T09:58:05+00:00')
            self.assertEqual(entries[0][1]['text'],ENVELOPE['text'])
if __name__=='__main__':unittest.main()
