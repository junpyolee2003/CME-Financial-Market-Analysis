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

class LivePolicyTests(unittest.TestCase):
    def test_tr_scoped_empty_code(self):
        import hashlib
        from services.trading.bplus.work15.sdk_broker_runtime import page_evidence
        account='demo-account-placeholder'
        page={'status_code':200,'rsp_cd':'00707','error_msg':'',
              'header':{'tr_cont':'N'},'block1':{'AcntNo':account},'block2':[]}
        expected=hashlib.sha256(account.encode()).hexdigest()
        for tr in ('CIDBQ01500','CIDBQ01800','CIDBQ02400'):
            rows,errors=page_evidence([page],expected_account_hash=expected,tr=tr)
            self.assertEqual(rows,[])
            self.assertEqual(errors,[])
        self.assertIn('BROKER_RESPONSE_NOT_AUTHORITATIVE',page_evidence([page],expected_account_hash=expected,tr='CIDBQ03000')[1])
        self.assertIn('BROKER_ACCOUNT_SCOPE_UNVERIFIED',page_evidence([page],expected_account_hash='wrong',tr='CIDBQ01500')[1])
        self.assertIn('BROKER_RESPONSE_NOT_AUTHORITATIVE',page_evidence([dict(page,block2=[{}])],expected_account_hash=expected,tr='CIDBQ01500')[1])
