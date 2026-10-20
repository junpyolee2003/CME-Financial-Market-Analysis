"""No-network execution-boundary regression checks for stop-risk binding."""
import asyncio
from unittest.mock import MagicMock
import pytest
from services.trading.bplus.work15.cloud_order_loop import (
    Work15CloudOrderLoop, BrokerExecutionInputs, TradingLoopBlocked)
from services.trading.bplus.work15.research_order_bridge import OrderCandidate
from services.trading.bplus.work15.ls_live_admission import LiveAdmission
from services.trading.bplus.work15.dynamic_sizing import BrokerSizingFacts, StrategyRiskLimits

def test_changed_stop_is_blocked_before_sdk_transmission(monkeypatch):
    loop=Work15CloudOrderLoop.__new__(Work15CloudOrderLoop)
    loop.expected_contract="MNQZ26"
    loop.adapter=MagicMock()
    loop.adapter.journal.state.return_value={"kill":False,"unknown_count":0}
    monkeypatch.setattr(loop,"_assert_active",lambda generation: None)
    monkeypatch.setattr("services.trading.bplus.work15.cloud_order_loop.protective_disposition",
                        lambda **kwargs:{"confirmed_flat":True})
    called=[]
    async def no_submit(*args,**kwargs):
        called.append(True)
        return {}
    monkeypatch.setattr("services.trading.bplus.work15.cloud_order_loop.submit_candidate",no_submit)
    candidate=OrderCandidate("a"*64,"b"*64,"MNQZ26","BUY",2,30.0,50.0,120,"c"*64)
    evidence=BrokerExecutionInputs(
        sdk_order_block=None,side_codes={"BUY":"2","SELL":"1"},
        admission=LiveAdmission(scope="LS_PAPER_ONLY",expected_contract="MNQZ26"),
        protective_snapshot=object(),
        sizing_facts=BrokerSizingFacts("10000","2000",0,0,True,True,True,True),
        risk_limits=StrategyRiskLimits("100","20","2","0","0",10,True))
    with pytest.raises(TradingLoopBlocked,match="CANDIDATE_STOP_RISK_POLICY_MISMATCH"):
        asyncio.run(loop.execute(candidate,generation=1,evidence=evidence))
    assert called==[]
