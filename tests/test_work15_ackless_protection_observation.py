"""ACK-less broker monitoring must refresh protection facts but never dispatch."""
import inspect
import unittest
from services.trading.bplus.work15.sdk_broker_runtime import SDKBrokerRuntime
from services.trading.bplus.work15.paper_execution import PaperExecution

class AcklessProtectionObservation(unittest.TestCase):
    def test_reconcile_happens_without_granting_snapshot(self):
        src=inspect.getsource(SDKBrokerRuntime.poll)
        self.assertIn("if not errors:\n            self.fill_manager.reconcile(",src)
        self.assertIn("if not ackless_rest_observation:\n                self.snapshot['verified']=True",src)
        self.assertIn("'BROKER_TC_STREAM_UNPROVEN_ENTRY_BLOCKED'",src)
    def test_reducing_order_still_demands_signed_ownership_and_snapshot(self):
        src=inspect.getsource(PaperExecution.transmit_reduction)
        self.assertIn("self.consent_for(entry);self.snapshot()",src)
        self.assertIn("EXIT_MUST_ONLY_REDUCE_CONFIRMED_POSITION",src)
        self.assertIn("BROKER_FILL_POSITION_PLAN_REQUIRED",src)
    def test_current_ack_still_required_before_dispatch(self):
        src=inspect.getsource(PaperExecution.snapshot)
        self.assertIn("if not self.r.tc_ack:raise ValueError('TC_SUBSCRIPTION_ACK_REQUIRED')",src)

if __name__=="__main__":unittest.main()
