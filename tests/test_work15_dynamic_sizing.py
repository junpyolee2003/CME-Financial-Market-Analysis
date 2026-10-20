import pytest
from services.trading.bplus.work15.dynamic_sizing import (
    BrokerSizingFacts,StrategyRiskLimits,SizingBlocked,calculate_mnq_quantity
)

def inputs(**kw):
    a=dict(available_funds_usd='25000',initial_margin_per_contract_usd='2500',
           existing_position_contracts=2,pending_entry_contracts=1,
           account_verified=True,margin_verified=True,
           positions_verified=True,orders_verified=True)
    a.update(kw)
    return BrokerSizingFacts(**a)

def limits(**kw):
    a=dict(risk_budget_usd='600',stop_distance_points='20',
           tick_value_per_point_usd='2',round_trip_cost_per_contract_usd='10',
           margin_reserve_usd='5000',max_total_contracts=12,
           risk_policy_approved=True)
    a.update(kw)
    return StrategyRiskLimits(**a)

def test_dynamic_sizing_more_than_one_contract_and_all_three_caps():
    out=calculate_mnq_quantity(inputs(),limits())
    assert out['margin_limit_contracts']==8
    assert out['risk_limit_contracts']==12
    assert out['exposure_limit_contracts']==9
    assert out['quantity']==8
    assert out['execution_permitted'] is False

def test_margin_reserve_and_exposure():
    assert calculate_mnq_quantity(inputs(available_funds_usd='5500'),limits())['quantity']==0
    assert calculate_mnq_quantity(inputs(existing_position_contracts=11),limits())['quantity']==0

def test_fractional_risk_floors_down():
    assert calculate_mnq_quantity(inputs(),limits(risk_budget_usd='149'))['quantity']==2

@pytest.mark.parametrize('change',[
    {'account_verified':False},{'margin_verified':False},
    {'existing_position_contracts':-1},{'pending_entry_contracts':True},
    {'available_funds_usd':'NaN'}, {'initial_margin_per_contract_usd':0}
])
def test_bad_broker_facts_block(change):
    with pytest.raises(SizingBlocked):
        calculate_mnq_quantity(inputs(**change),limits())

def test_missing_policy_blocks():
    with pytest.raises(SizingBlocked):
        calculate_mnq_quantity(inputs(),limits(risk_policy_approved=False))
