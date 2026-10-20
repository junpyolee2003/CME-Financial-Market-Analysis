import unittest
from scripts.work15_00707_hypothesis import assess

class HypothesisTests(unittest.TestCase):
    def test_empty_00707_is_hypothesis_not_authorization(self):
        tr={k:{'http_status':200,'response_code':'00707','rows':0,'pages':1,'verified':False}
            for k in ('CIDBQ01500','CIDBQ01800','CIDBQ02400')}
        x=assess({'tr_results':tr})
        self.assertFalse(x['orders_enabled'])
        self.assertFalse(x['tc_ack_independently_verified'])
        self.assertTrue(all(v['hypothetical_empty_if_00707_means_no_records'] for v in x['per_tr'].values()))
        self.assertTrue(all(not v['authoritative_flat_evidence'] for v in x['per_tr'].values()))
    def test_other_error_not_accepted(self):
        x=assess({'tr_results':{'CIDBQ01500':{'http_status':200,'response_code':'00707','rows':1,'pages':1}}})
        self.assertFalse(x['per_tr']['CIDBQ01500']['hypothetical_empty_if_00707_means_no_records'])
if __name__=='__main__':unittest.main()
