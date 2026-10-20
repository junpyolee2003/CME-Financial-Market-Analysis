import unittest
from scripts.work15_gold_raw_telegram_bridge import convert

NOW='2026-10-20T10:00:00+00:00'
def msg():
    return {'telegramMessageId':123,'channelName':'FinancialJuice',
        'text':'Fed rate headline','publishedAt':'2026-10-20T09:58:00Z',
        'receivedAt':'2026-10-20T09:58:05Z',
        'messageUrl':'https://t.me/FinancialJuice/123'}

class GoldRawBridgeTests(unittest.TestCase):
    def test_receipt_not_backdated_to_publication(self):
        o=convert(msg(),NOW)
        self.assertEqual(o['available_at'],'2026-10-20T09:58:05+00:00')
        self.assertEqual(o['text'],'Fed rate headline')
        self.assertFalse(o['execution_permitted'])
    def test_rejects_future_receipt(self):
        x=msg();x['receivedAt']='2026-10-20T10:00:01Z'
        with self.assertRaises(ValueError):convert(x,NOW)
    def test_rejects_forged_url(self):
        x=msg();x['messageUrl']='https://t.me/FinancialJuice/999'
        with self.assertRaises(ValueError):convert(x,NOW)
    def test_rejects_unsupported_channel(self):
        x=msg();x['channelName']='marketfeed'
        with self.assertRaises(ValueError):convert(x,NOW)
if __name__=='__main__':unittest.main()
