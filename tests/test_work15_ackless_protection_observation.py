"""ACK-less broker monitoring must refresh protection facts but never dispatch."""
import asyncio
import inspect
import unittest
from types import SimpleNamespace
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
    def test_flat_ackless_supervisor_stays_read_only(self):
        class Flat:
            def status(self):
                return {'status':'FLAT_CONFIRMED','exit_transport_ready':False}
        fake=SimpleNamespace(
            r=SimpleNamespace(report={'status':'REST_ONLY_ACKLESS_OBSERVING'},
                              snapshot={'verified':False},fill_manager=Flat()),
            status='PENDING')
        asyncio.run(PaperExecution.supervise_once(fake))
        self.assertEqual(fake.status,'FLAT_READ_ONLY_STANDBY_EXIT_NOT_AUTHORIZED')

    def test_pending_ackless_supervisor_requires_manual_review(self):
        class Pending:
            def status(self):
                return {'status':'FLAT_WITH_PENDING_OR_UNKNOWN',
                        'pending_count':1,'exit_transport_ready':False}
        fake=SimpleNamespace(
            r=SimpleNamespace(report={'status':'REST_ONLY_ACKLESS_OBSERVING'},
                              snapshot={'verified':False},fill_manager=Pending()),
            status='PENDING')
        asyncio.run(PaperExecution.supervise_once(fake))
        self.assertEqual(fake.status,'PENDING_OR_UNKNOWN_READ_ONLY_MANUAL_REVIEW_REQUIRED')

    def test_current_ack_still_required_before_dispatch(self):
        src=inspect.getsource(PaperExecution.snapshot)
        self.assertIn("if not self.r.tc_ack:raise ValueError('TC_SUBSCRIPTION_ACK_REQUIRED')",src)

if __name__=="__main__":unittest.main()
