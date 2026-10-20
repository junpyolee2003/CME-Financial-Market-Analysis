"""Installed SDK 2.0.6 TR transport contract; no network or orders."""
import inspect
import unittest
from programgarden_finance import LS
from services.trading.bplus.work15.sdk_broker_runtime import SDKBrokerRuntime,blocks

class BrokerTransportContract(unittest.TestCase):
    def test_asset_query_is_single_response_and_runtime_uses_req_async(self):
        sdk=LS()
        sdk.set_token_provider(provider=lambda **kw:('SYNTHETIC_TEST_TOKEN',4102444800.0))
        self.assertTrue(sdk.login(appkey=None,appsecretkey=None,paper_trading=True))
        acc=sdk.overseas_futureoption().accno()
        req=acc.CIDBQ03000(body=blocks('MNQZ26','20261020')['CIDBQ03000'])
        self.assertTrue(callable(getattr(req,'req_async',None)))
        self.assertFalse(callable(getattr(req,'occurs_req_async',None)))
        source=inspect.getsource(SDKBrokerRuntime.poll)
        self.assertIn("if tr=='CIDBQ03000':",source)
        self.assertIn("replies=[await asyncio.wait_for(request.req_async(),timeout=25)]",source)
        self.assertIn("part,issues=page_evidence(replies,expected_account_hash=self.expected,tr=tr)",source)
    def test_other_trs_support_page_collection(self):
        sdk=LS()
        sdk.set_token_provider(provider=lambda **kw:('SYNTHETIC_TEST_TOKEN',4102444800.0))
        self.assertTrue(sdk.login(appkey=None,appsecretkey=None,paper_trading=True))
        acc=sdk.overseas_futureoption().accno()
        for name,block in blocks('MNQZ26','20261020').items():
            if name=='CIDBQ03000':continue
            with self.subTest(tr=name):
                self.assertTrue(callable(getattr(getattr(acc,name)(body=block),'occurs_req_async',None)))

if __name__=='__main__':unittest.main()
