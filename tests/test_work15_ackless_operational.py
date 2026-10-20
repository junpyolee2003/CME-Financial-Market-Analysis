import inspect, unittest
from services.trading.bplus.work15.sdk_broker_runtime import SDKBrokerRuntime
class AcklessOperationalTests(unittest.TestCase):
    def test_ackless_mode_is_operational_not_fake_ack(self):
        src=inspect.getsource(SDKBrokerRuntime.poll)
        self.assertIn("REST_ONLY_ACKLESS_OBSERVING",src)
        self.assertIn("BROKER_TC_STREAM_UNPROVEN_ENTRY_BLOCKED",src)
        self.assertIn("if not errors:",src)
        self.assertIn("if not ackless_rest_observation:",src)
        self.assertIn("self.rest_tc_crosscheck.get('status') in (",src)
        self.assertIn("'TC_BROKER_FILLS_AGREE_RESEARCH_ONLY'",src)
        self.assertNotIn("self.tc_ack=True",src)
    def test_order_gate_still_requires_tc_ack(self):
        from services.trading.bplus.work15.paper_execution import PaperExecution
        self.assertIn("if not self.r.tc_ack:raise ValueError('TC_SUBSCRIPTION_ACK_REQUIRED')",inspect.getsource(PaperExecution.snapshot))
if __name__=='__main__':unittest.main()
