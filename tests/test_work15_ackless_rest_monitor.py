"""REST-vs-TC monitor does not turn an empty stream into ACK evidence."""
import inspect,unittest
from services.trading.bplus.work15.sdk_broker_runtime import SDKBrokerRuntime

class TestAcklessRestMonitor(unittest.TestCase):
    def test_monitor_is_observer_and_rest_mismatch_stays_blocked(self):
        s=inspect.getsource(SDKBrokerRuntime.poll)
        self.assertIn('self.tc_store.reconcile_fill_ids(',s)
        self.assertIn('NO_EXECUTIONS_OBSERVED_STREAM_UNPROVEN',s)
        self.assertIn("errors.append('BROKER_REST_TC_FILL_RECONCILIATION_FAILED')",s)
        self.assertIn("if not self.tc_ack and not ackless_rest_observation:",s)
        self.assertIn("errors.append('BROKER_TC_SUBSCRIPTION_ACK_MISSING')",s)
        self.assertIn("self.rest_tc_crosscheck.get('status') in (",s)
        self.assertIn("'TC_BROKER_FILLS_AGREE_RESEARCH_ONLY'",s)
        self.assertNotIn('self.tc_ack=True',s)
    def test_monitor_status_no_trading(self):
        x=SDKBrokerRuntime('/tmp/work15-ackless-rest-offline')
        report=x.status()
        self.assertFalse(report['execution_permitted'])
        self.assertFalse(report['rest_tc_crosscheck']['execution_permitted'])
if __name__=='__main__':unittest.main()
