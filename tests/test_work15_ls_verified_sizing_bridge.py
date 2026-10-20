import pytest
from services.trading.bplus.work15.ls_verified_sizing_bridge import calculate_from_verified_broker
from services.trading.bplus.work15.dynamic_sizing import SizingBlocked

def evidence(**overrides):
    e=dict(source='LS_DEMO_VERIFIED_BROKER_SIZING',contract='MNQZ26',
           available_funds_usd='25000',initial_margin_per_contract_usd='2500',
           existing_position_contracts=2,pending_entry_contracts=1,
           account_verified=True,margin_verified=True,
           positions_verified=True,orders_verified=True)
    e.update(overrides)
    return e

def policy(**overrides):
    p=dict(contract='MNQZ26',risk_budget_usd='600',stop_distance_points='20',
           tick_value_per_point_usd='2',round_trip_cost_per_contract_usd='10',
           margin_reserve_usd='5000',max_total_contracts=12,
           risk_policy_approved=True)
    p.update(overrides)
    return p

def test_verified_broker_fields_produce_sized_research_result():
    result=calculate_from_verified_broker(evidence(),policy())
    assert result['quantity']==8
    assert result['execution_permitted'] is False

@pytest.mark.parametrize('change',[
    {'source':'CIDBQ03000'},{'available_funds_usd':None},
    {'account_verified':False},{'margin_verified':False},
    {'pending_entry_contracts':-1},
])
def test_unverified_or_invalid_broker_blocked(change):
    with pytest.raises(SizingBlocked):
        calculate_from_verified_broker(evidence(**change),policy())

def test_asset_amount_is_not_a_substitute_for_available_funds():
    e=evidence()
    del e['available_funds_usd']
    e['EvalAssetAmt']='500000'
    with pytest.raises(SizingBlocked,match='BROKER_SIZING_FIELDS_INCOMPLETE'):
        calculate_from_verified_broker(e,policy())

def test_unapproved_risk_policy_blocked():
    with pytest.raises(SizingBlocked):
        calculate_from_verified_broker(evidence(),policy(risk_policy_approved=False))

def test_mismatched_contract_blocked():
    with pytest.raises(SizingBlocked):
        calculate_from_verified_broker(evidence(),policy(contract='MNQU26'))
