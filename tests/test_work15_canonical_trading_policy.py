from services.trading.bplus.work15.canonical_trading_policy import (
    manifest, sized_candidate_facts, technical_context, CanonicalPolicyBlocked)
from services.trading.bplus.work15.dynamic_sizing import BrokerSizingFacts, StrategyRiskLimits
import pytest

def test_canonical_policy_has_no_one_contract_rule():
    m=manifest()
    assert m["fixed_one_contract_rule"] is False
    assert set(("ma","fibonacci","atr14")) <= set(m["technical_features"])
    assert m["fibonacci_entry_gate_specified"] is False
    assert m["order_permission"] is False

def test_account_and_risk_not_one_lot_determine_quantity():
    facts=BrokerSizingFacts("50000","2500",0,0,True,True,True,True)
    limits=StrategyRiskLimits("1000","20","2","10","0",100,True)
    result=sized_candidate_facts(facts,limits)
    assert result["quantity"]==20
    assert result["execution_permitted"] is False

def test_incomplete_price_history_never_invents_technical_signal():
    with pytest.raises(CanonicalPolicyBlocked,match="COMPLETED_TECHNICAL_HISTORY_REQUIRED"):
        technical_context([])
