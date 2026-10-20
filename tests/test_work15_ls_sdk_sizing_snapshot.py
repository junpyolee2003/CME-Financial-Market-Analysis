import pytest
from services.trading.bplus.work15.ls_sdk_sizing_snapshot import sizing_facts_from_verified_snapshot, verified_usd_orderable_funds
from services.trading.bplus.work15.dynamic_sizing import SizingBlocked,StrategyRiskLimits,calculate_mnq_quantity

def snapshot():
    return dict(verified=True,contract='MNQZ26',rows={
        'CIDBQ01500':[dict(IsuCodeVal='MNQZ26',BalQty='3')],
        'CIDBQ01800':[dict(IsuCodeVal='MNQZ26',OrdDt='20261020',OvrsFutsOrdNo='102',
                            OrdQty=5,ExecQty=1,CancQty=1,RjtQty=0)]})

def convert(s,**kw):
    a=dict(available_funds_usd='25000',initial_margin_per_contract_usd='2500',
           funds_verified=True,margin_verified=True,expected_contract='MNQZ26')
    a.update(kw)
    return sizing_facts_from_verified_snapshot(s,**a)

def test_counts_existing_and_pending_without_order_calls():
    f=convert(snapshot())
    assert f.existing_position_contracts==3
    assert f.pending_entry_contracts==3
    p=StrategyRiskLimits('600','20','2','10','5000',12,True)
    assert calculate_mnq_quantity(f,p)['quantity']==6

@pytest.mark.parametrize('mutation',[
    lambda s:s.update(verified=False),
    lambda s:s['rows'].pop('CIDBQ01800'),
    lambda s:s['rows']['CIDBQ01500'][0].update(BalQty='NaN'),
    lambda s:s['rows']['CIDBQ01800'][0].update(ExecQty=10),
    lambda s:s['rows']['CIDBQ01800'][0].update(IsuCodeVal='MNQU26'),
])
def test_bad_snapshot_fails_closed(mutation):
    s=snapshot();mutation(s)
    with pytest.raises(SizingBlocked):convert(s)

def test_missing_verified_orderable_funds_fails():
    with pytest.raises(SizingBlocked):convert(snapshot(),funds_verified=False)

def test_valuation_is_not_buying_power():
    s=snapshot();s['rows']['CIDBQ03000']=[dict(EvalAssetAmt='300000')]
    with pytest.raises(SizingBlocked):convert(s,available_funds_usd=None)

def test_verified_usd_orderable_funds_from_balance_not_assets():
    s=snapshot()
    s['rows']['CIDBQ03000']=[
        {'CrcyObjCode':'TOT(USD)','AbrdFutsOrdAbleAmt':'12000.50','EvalAssetAmt':'999999'}]
    assert str(verified_usd_orderable_funds(s))=='12000.50'

@pytest.mark.parametrize('balances',[
    [],
    [{'CrcyObjCode':'USD','AbrdFutsOrdAbleAmt':'1000'}],
    [{'CrcyObjCode':'TOT(USD)','EvalAssetAmt':'9999'}],
    [{'CrcyObjCode':'TOT(USD)','AbrdFutsOrdAbleAmt':'NaN'}],
    [{'CrcyObjCode':'TOT(USD)','AbrdFutsOrdAbleAmt':'100'},
     {'CrcyObjCode':'TOT(USD)','AbrdFutsOrdAbleAmt':'200'}],
])
def test_orderable_funds_fail_closed(balances):
    s=snapshot()
    s['rows']['CIDBQ03000']=balances
    with pytest.raises(SizingBlocked):
        verified_usd_orderable_funds(s)
