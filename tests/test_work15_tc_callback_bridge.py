"""Verify SDK sync listener callbacks actually schedule async receipt handling."""
import asyncio
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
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
    def test_sync_callbacks_schedule_receipt_and_ack(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as d:
                runtime=SDKBrokerRuntime(d)
                real=Real()
                runtime.session=SimpleNamespace(overseas_futureoption=lambda:SimpleNamespace(real=lambda:real))
                await runtime.connect_tc()
                self.assertFalse(runtime.tc_ack)
                cb=real.channels['TC1'].callback
                self.assertIsNotNone(cb)
                self.assertIsNone(cb(SimpleNamespace(body=None,rsp_cd='00000')))
                tasks=tuple(runtime._tc_tasks)
                self.assertEqual(len(tasks),1)
                await asyncio.gather(*tasks)
                # asyncio done callbacks run on the next event-loop turn.
                await asyncio.sleep(0)
                self.assertTrue(runtime.tc_ack)
                self.assertEqual(runtime.tc_counts,{'TC1':0,'TC2':0,'TC3':0})
                self.assertEqual(runtime._tc_tasks,set())
        asyncio.run(scenario())

if __name__=='__main__':unittest.main()
