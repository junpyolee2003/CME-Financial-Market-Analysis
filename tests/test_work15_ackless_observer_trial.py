import unittest
from types import SimpleNamespace
from services.trading.bplus.work15.sdk_broker_runtime import SDKBrokerRuntime

class AcklessObserverTests(unittest.TestCase):
    def test_ackless_trial_does_not_enable_execution_or_evidence(self):
        x=SDKBrokerRuntime('/tmp/work15-ackless-offline-test')
        x.real=SimpleNamespace()
        x.tc_diagnostic['sdk_registration_requested']=True
        x.tc_diagnostic['listener_channels']=['TC1','TC2','TC3']
        x.report={'status':'CONNECTED_EVIDENCE_BLOCKED',
                  'blockers':['BROKER_TC_SUBSCRIPTION_ACK_MISSING']}
        state=x.status()
        trial=state['tc_ackless_observer_trial']
        self.assertTrue(trial['would_remove_only_ack_blocker'])
        self.assertFalse(trial['actual_broker_verified'])
        self.assertFalse(trial['execution_permitted'])
        self.assertFalse(state['execution_permitted'])
        self.assertFalse(state['tc_subscription_acknowledged'])
    def test_no_registration_no_trial(self):
        x=SDKBrokerRuntime('/tmp/work15-ackless-offline-test')
        x.report={'blockers':['BROKER_TC_SUBSCRIPTION_ACK_MISSING']}
        self.assertFalse(x.status()['tc_ackless_observer_trial']['eligible_from_sdk_registration'])

if __name__=='__main__':unittest.main()
