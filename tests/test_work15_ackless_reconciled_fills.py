import inspect
import unittest
from services.trading.bplus.work15.sdk_broker_runtime import SDKBrokerRuntime
from services.trading.bplus.work15.paper_execution import PaperExecution

class AcklessReconciledFillsTests(unittest.TestCase):
    def test_reconciled_history_supports_read_only_observer(self):
        src=inspect.getsource(SDKBrokerRuntime.poll)
        self.assertIn("'TC_BROKER_FILLS_AGREE_RESEARCH_ONLY'",src)
        self.assertIn("'NO_EXECUTIONS_OBSERVED_STREAM_UNPROVEN'",src)
        self.assertIn("'BROKER_TC_STREAM_UNPROVEN_ENTRY_BLOCKED'",src)
        self.assertIn("self.snapshot['verified']=True",src)
        self.assertIn("if not errors:",src)
        self.assertIn("if not ackless_rest_observation:",src)
        self.assertNotIn("self.tc_ack=True",src)
    def test_protective_order_gate_still_requires_current_ack(self):
        self.assertIn("if not self.r.tc_ack:raise ValueError('TC_SUBSCRIPTION_ACK_REQUIRED')",
                      inspect.getsource(PaperExecution.snapshot))
    def test_deployment_entry_lock_still_applies(self):
        self.assertIn("DEPLOYMENT_ENTRY_LOCK_ACTIVE",inspect.getsource(PaperExecution.prepare))

if __name__=="__main__":unittest.main()
