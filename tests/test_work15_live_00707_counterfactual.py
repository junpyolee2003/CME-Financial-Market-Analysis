"""Live-poll counterfactual must never downgrade broker evidence blockers."""
import inspect
import unittest
from services.trading.bplus.work15.sdk_broker_runtime import SDKBrokerRuntime,page_evidence
class TestDiagnostics(unittest.TestCase):
    def test_live_counterfactual_not_an_order_override(self):
        s=inspect.getsource(SDKBrokerRuntime.poll)
        self.assertIn("'diagnostic_00707_as_empty':hypothesis_00707_empty",s)
        self.assertIn("'diagnostic_is_authoritative':False",s)
        self.assertIn("all_rows[tr]=rows;errors.extend(tr+':'+e for e in reasons)",s)
        self.assertIn("if not self.tc_ack:errors.append('BROKER_TC_SUBSCRIPTION_ACK_MISSING')",s)
    def test_00707_still_blocked(self):
        p=dict(status_code=200,rsp_cd='00707',error_msg='',block1={'AcntNo':'demo'},
               block2=[],header={'tr_cont':'N'})
        _,issues=page_evidence([p],expected_account_hash='irrelevant')
        self.assertIn('BROKER_RESPONSE_NOT_AUTHORITATIVE',issues)
if __name__=='__main__':unittest.main()
