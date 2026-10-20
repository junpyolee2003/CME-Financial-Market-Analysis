"""No-network SDK runtime sizing integration checks."""
import time
import pytest
from services.trading.bplus.work15.sdk_broker_runtime import SDKBrokerRuntime
from services.trading.bplus.work15.dynamic_sizing import SizingBlocked

class FakeJournal:
    def __init__(self,kill=False,unknown_count=0):
        self.kill=kill;self.unknown_count=unknown_count
    def state(self):
        return {'kill':self.kill,'unknown_count':self.unknown_count}

def make_runtime():
    r=SDKBrokerRuntime.__new__(SDKBrokerRuntime)
    r.contract='MNQZ26'
    r.last_poll=time.monotonic()
    r.journal=FakeJournal()
    r.snapshot={'verified':True,'trade_date':'20261020','rows':{
        'CIDBQ01500':[{'IsuCodeVal':'MNQZ26','BalQty':3}],
        'CIDBQ01800':[{'IsuCodeVal':'MNQZ26','OrdDt':'20261020',
            'OvrsFutsOrdNo':'100','OrdQty':4,'ExecQty':1,
            'CancQty':0,'RjtQty':0}]}}
    return r

def sizing(r,**kwargs):
    opts=dict(available_funds_usd='25000',initial_margin_per_contract_usd='2500',
              funds_verified=True,margin_verified=True)
    opts.update(kwargs)
    return r.sizing_facts(**opts)

def test_runtime_fresh_snapshot_exposes_exposure_only():
    f=sizing(make_runtime())
    assert f.existing_position_contracts==3
    assert f.pending_entry_contracts==3
    assert f.account_verified and f.orders_verified

def test_stale_and_unverified_are_blocked():
    r=make_runtime()
    r.last_poll=time.monotonic()-60
    with pytest.raises(SizingBlocked,match='STALE'):sizing(r)
    r=make_runtime();r.snapshot['verified']=False
    with pytest.raises(SizingBlocked,match='VERIFIED'):sizing(r)

def test_unknown_broker_command_blocks():
    r=make_runtime();r.journal=FakeJournal(unknown_count=1)
    with pytest.raises(SizingBlocked,match='JOURNAL'):sizing(r)

def test_no_funds_attestation():
    with pytest.raises(SizingBlocked,match='ATTESTATION'):sizing(make_runtime(),funds_verified=False)

def test_runtime_balance_field_drives_private_sizing():
    r=make_runtime()
    r.snapshot['rows']['CIDBQ03000']=[
        {'CrcyObjCode':'TOT(USD)','AbrdFutsOrdAbleAmt':'12750',
         'EvalAssetAmt':'999999'}]
    facts=r.sizing_facts_from_ls_balance(
        initial_margin_per_contract_usd='2000',margin_verified=True)
    assert str(facts.available_funds_usd)=='12750'
    assert facts.existing_position_contracts==3
    assert facts.pending_entry_contracts==3

def test_runtime_balance_cannot_bypass_margin_attestation():
    r=make_runtime()
    r.snapshot['rows']['CIDBQ03000']=[
        {'CrcyObjCode':'TOT(USD)','AbrdFutsOrdAbleAmt':'12750'}]
    with pytest.raises(SizingBlocked,match='ATTESTATION'):
        r.sizing_facts_from_ls_balance(
            initial_margin_per_contract_usd='2000')

def test_runtime_margin_evidence_combines_with_existing_account_funds():
    from datetime import datetime, timezone
    r=make_runtime()
    r.snapshot['rows']['CIDBQ03000']=[
        {'CrcyObjCode':'TOT(USD)','AbrdFutsOrdAbleAmt':'12750'}]
    proof={'source':'LS_DEMO_CONTRACT_INITIAL_MARGIN','broker_verified':True,
           'contract':'MNQZ26','currency':'USD','basis':'PER_CONTRACT_INITIAL',
           'amount_usd':'2500','observed_at':datetime.now(timezone.utc).isoformat()}
    facts=r.sizing_facts_with_margin_evidence(margin_evidence=proof)
    assert str(facts.available_funds_usd)=='12750'
    assert str(facts.initial_margin_per_contract_usd)=='2500'
    assert facts.existing_position_contracts==3
    assert facts.pending_entry_contracts==3
    proof['basis']='TOTAL_POSITION_MARGIN'
    with pytest.raises(SizingBlocked):
        r.sizing_facts_with_margin_evidence(margin_evidence=proof)
