"""SDK 2.0.6 dispatches coroutine listeners on its running event loop."""
import asyncio
import inspect
import tempfile
import unittest
from types import SimpleNamespace
from services.trading.bplus.work15.sdk_broker_runtime import SDKBrokerRuntime

class Channel:
    def __init__(self):self.callback=None
    def on_tc1_message(self,cb):self.callback=cb
    def on_tc2_message(self,cb):self.callback=cb
    def on_tc3_message(self,cb):self.callback=cb

class Real:
    def __init__(self):self.channels={k:Channel() for k in ('TC1','TC2','TC3')}
    async def connect(self):return None
    def TC1(self):return self.channels['TC1']
    def TC2(self):return self.channels['TC2']
    def TC3(self):return self.channels['TC3']

class BridgeTests(unittest.TestCase):
    def test_all_listeners_are_async_and_tc_ack_is_handled(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as d:
                runtime=SDKBrokerRuntime(d)
                real=Real()
                runtime.session=SimpleNamespace(overseas_futureoption=lambda:SimpleNamespace(real=lambda:real))
                await runtime.connect_tc()
                self.assertFalse(runtime.tc_ack)
                self.assertEqual(runtime.tc_diagnostic['listener_channels'],['TC1','TC2','TC3'])
                self.assertFalse(runtime.tc_diagnostic['sdk_registration_requested'])
                for key,channel in real.channels.items():
                    with self.subTest(channel=key):
                        self.assertTrue(inspect.iscoroutinefunction(channel.callback))
                await real.channels['TC1'].callback(SimpleNamespace(body=None,rsp_cd='00000'))
                self.assertTrue(runtime.tc_ack)
                self.assertEqual(runtime.tc_diagnostic['callback_count'],1)
                self.assertEqual(runtime.tc_diagnostic['ack_candidate_count'],1)
                self.assertEqual(runtime.tc_diagnostic['last_response_code'],'00000')
                self.assertFalse(runtime.tc_diagnostic['last_body_present'])
                self.assertEqual(runtime.tc_counts,{'TC1':0,'TC2':0,'TC3':0})
        asyncio.run(scenario())

if __name__=='__main__':unittest.main()
