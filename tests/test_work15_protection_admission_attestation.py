"""Prevent supervisor liveness being mistaken for tested exit capability."""
import inspect
import unittest
from services.trading.bplus.work15.paper_execution import PaperExecution
from services.trading.bplus.work15.sdk_broker_runtime import SDKBrokerRuntime

class ProtectionAdmissionAttestationTests(unittest.TestCase):
    def test_admission_needs_exit_transport_not_just_supervisor(self):
        src=inspect.getsource(PaperExecution.prepare)
        self.assertIn("self.r.fill_manager.status().get('exit_transport_ready') is True",src)
        self.assertIn("protective_exit_verified=",src)
        self.assertNotIn("protective_exit_verified=self.r.protection_task_running,",src)
    def test_broker_status_exposes_separate_readiness_facts(self):
        s=SDKBrokerRuntime('/tmp/work15-readiness-test').status()
        d=s['operational_readiness']
        self.assertFalse(d['protection_dispatch_attested'])
        self.assertFalse(d['current_tc_ack'])
        self.assertFalse(d['current_broker_snapshot_verified'])
        self.assertFalse(d['execution_permitted'])
    def test_explicit_protection_ownership_remains_required(self):
        src=inspect.getsource(PaperExecution.transmit_reduction)
        self.assertIn('self.consent_for(entry);self.snapshot()',src)
        self.assertIn('EXIT_MUST_ONLY_REDUCE_CONFIRMED_POSITION',src)

if __name__=='__main__':unittest.main()
