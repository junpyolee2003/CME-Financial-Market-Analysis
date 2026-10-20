import unittest
from services.trading.bplus.work15.news_live_features import make_news_features
def item(received='2026-10-20T09:56:00Z',text='Fed rate cut sends Nasdaq higher'):
    return {'kind':'news','channel':'FinancialJuice','message_id':'123','text':text,
       'published_at':'2026-10-20T09:55:00Z','received_at':received,
       'available_at':received,'revision':0}
class LiveNewsFeaturesTests(unittest.TestCase):
    def test_lexical_price_macro_news_columns(self):
        x=make_news_features([item()],'2026-10-20T10:00:00Z')
        self.assertEqual(x['news_count'],1)
        self.assertEqual(x['news_fed'],1)
        self.assertEqual(x['news_tech'],1)
        self.assertEqual(x['news_tone'],1)
        self.assertTrue(x['coverage_fj'])
        self.assertEqual(x['document'],'Fed rate cut sends Nasdaq higher')
    def test_receipt_arriving_after_decision_is_rejected(self):
        with self.assertRaises(ValueError):
            make_news_features([item('2026-10-20T10:01:00Z')],'2026-10-20T10:00:00Z')
    def test_same_receipt_early_bucket_not_visible_before_ceiling(self):
        x=make_news_features([item('2026-10-20T09:56:00Z')],'2026-10-20T09:57:00Z')
        self.assertEqual(x['news_count'],0)
    def test_gold_scores_not_mapped_as_trained_features(self):
        z=item();z['importance_score']=99;z['confidence']=100
        x=make_news_features([z],'2026-10-20T10:00:00Z')
        self.assertEqual(x['news_importance'],3)
        self.assertFalse(x['gold_scoring_used_as_model_features'])
if __name__=='__main__':unittest.main()
