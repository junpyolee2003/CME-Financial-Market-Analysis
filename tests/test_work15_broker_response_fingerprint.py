"""No-records response diagnostics remain non-authoritative; no SDK network."""
import unittest
import inspect
from services.trading.bplus.work15.sdk_broker_runtime import SDKBrokerRuntime,page_evidence

class EvidenceTests(unittest.TestCase):
    def test_00707_cannot_certify_flat_even_with_empty_rows(self):
        page={'status_code':200,'rsp_cd':'00707','rsp_msg':'조회된 내역이 없습니다',
              'error_msg':'','block1':{'AcntNo':'test-account'},
              'block2':[],'header':{'tr_cont':'N'}}
        rows,errors=page_evidence([page],expected_account_hash='anything')
        self.assertEqual(rows,[])
        self.assertIn('BROKER_RESPONSE_NOT_AUTHORITATIVE',errors)
        self.assertIn('BROKER_ACCOUNT_SCOPE_UNVERIFIED',errors)
    def test_message_raw_is_not_written_to_broker_status(self):
        source=inspect.getsource(SDKBrokerRuntime.poll)
        self.assertIn('response_message_sha256',source)
        self.assertNotIn("'response_message':",source)
if __name__=='__main__':unittest.main()
