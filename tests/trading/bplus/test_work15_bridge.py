import json,sqlite3
import pandas as pd
import pytest
from services.trading.bplus.work15.ledger import Ledger
from services.trading.bplus.work15.fake_broker import FakeBroker
from services.trading.bplus.work15.features import validate_observation
from services.trading.bplus.work15.contracts import InferRequest
from services.trading.bplus.work15.workflow import build,GUARD

def bar(at='2026-10-18T00:01:00Z',**kw):
    return dict(kind='bar',contract='MNQZ26',start_at=at,received_at='2026-10-18T00:03:00Z',completed=True,source='LS_DEMO',actual_contract=True,provider_clock_verified=True,roll_verified=True,open=100.,high=101.,low=99.,close=100.,volume=5,**kw)

def test_workflow_no_endpoint_secret_orders_and_known_nodes():
    s=build();assert s['credentials'][0]['data'][0]['value']==''
    assert not any(any(x in n.get('url','') for x in ['127.0.0.1','localhost','https://','http://']) for n in s['nodes'])
    assert all(n['type'] in ['StartNode','HTTPRequestNode','CodeNode','IfNode','SummaryDisplayNode'] for n in s['nodes'])
    assert 'joblib' not in GUARD and 'requests' not in GUARD
    assert all(n.get('resilience',{}).get('retry',{}).get('enabled') is False for n in s['nodes'] if n['type']=='HTTPRequestNode')

def test_order_policy_cannot_be_true_or_extra_field():
    with pytest.raises(ValueError):InferRequest(event_id='a'*64,execution_permitted=True)
    with pytest.raises(ValueError):InferRequest(event_id='a'*64,execution_permitted=False,order='BUY')

def test_bar_future_unverified_and_wrong_contract_blocked():
    b=bar();validate_observation(b,'2026-10-18T00:04:00Z')
    for key,val in [('completed',False),('contract','NQZ26'),('provider_clock_verified',False),('roll_verified',False),('received_at','2026-10-19T00:04:00Z')]:
        bad={**b,key:val}
        with pytest.raises(ValueError):validate_observation(bad,'2026-10-18T00:04:00Z')

def test_macro_latest_and_backdated_receipt_rejected():
    r=dict(kind='macro',series='CPIAUCSL',source='LATEST_SNAPSHOT',vintage_verified=False,value=100,vintage_date='2026-10-16',observation_date='2026-09-01',received_at='2026-10-17T09:00:00Z',available_at='2026-10-17T00:00:00Z')
    with pytest.raises(ValueError):validate_observation(r,'2026-10-18T00:00:00Z')
    r.update(source='ALFRED_VINTAGE',vintage_verified=True)
    with pytest.raises(ValueError):validate_observation(r,'2026-10-18T00:00:00Z')
    r['available_at']=r['received_at'];validate_observation(r,'2026-10-18T00:00:00Z')

def test_news_edits_not_backdated():
    r=dict(kind='news',channel='test',message_id='1',revision=1,published_at='2026-10-17T00:00:00Z',edited_at='2026-10-17T00:02:00Z',received_at='2026-10-17T00:03:00Z',available_at='2026-10-17T00:00:00Z')
    with pytest.raises(ValueError):validate_observation(r,'2026-10-18T00:00:00Z')

def test_journal_restart_idempotency_conflict_and_circuit(tmp_path):
    p=tmp_path/'work15_test.sqlite';a=Ledger(p);a.append('x','REPLAY',{'v':1});a.trip('QA_FAULT');before=a.verify();a.close()
    b=Ledger(p);assert b.verify()==before;assert b.append('x','REPLAY',{'v':1})['duplicate'];assert b.circuit()['status']=='OPEN'
    with pytest.raises(ValueError):b.append('x','REPLAY',{'v':2})
    assert b.verify()==before;b.close()

def test_journal_tampering_detected(tmp_path):
    p=tmp_path/'work15_test.sqlite';a=Ledger(p);a.append('x','REPLAY',{'v':1});a.close();db=sqlite3.connect(p);db.execute("UPDATE entries SET payload='{}'");db.commit();db.close()
    with pytest.raises(ValueError):Ledger(p)

def test_existing_frozen_database_filename_rejected(tmp_path):
    with pytest.raises(ValueError):Ledger(tmp_path/'forward.sqlite')

def test_fake_only_entry_exit_and_restart(tmp_path):
    p=tmp_path/'work15_fake.sqlite';a=Ledger(p);f=FakeBroker(a);f.signal('s',dict(side='LONG',stop_points=2.,target_points=4.,horizon_minutes=60),'MNQZ26','2026-10-18T00:00:00Z')
    first=f.bar('b1',bar());assert first['fills'][0]['kind']=='FAKE_ENTRY';a.close()
    a=Ledger(p);f=FakeBroker(a);b=bar('2026-10-18T00:02:00Z');b.update(high=105.,low=100.,close=104.)
    second=f.bar('b2',b);assert second['fills'][0]['net_usd']==4.;assert second['state']['cash_usd']==100004.;assert second['real_orders']==0
    count=a.verify()['rows'];f.bar('b2',b);assert a.verify()['rows']==count;a.close()

def test_fake_stop_first_when_both_hit(tmp_path):
    a=Ledger(tmp_path/'work15_fake.sqlite');f=FakeBroker(a);f.signal('s',dict(side='LONG',stop_points=2.,target_points=4.,horizon_minutes=60),'MNQZ26','2026-10-18T00:00:00Z');b=bar();b.update(high=105.,low=97.)
    r=f.bar('b',b);assert r['fills'][-1]['reason']=='STOP';assert r['fills'][-1]['net_usd']==-8.;a.close()
