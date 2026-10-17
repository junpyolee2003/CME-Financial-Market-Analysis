"""Focused Work10 core tests and one end-to-end SDK strategy scenario."""
import asyncio
from copy import deepcopy
from datetime import datetime,timedelta
import json
from pathlib import Path
import sqlite3
import pytest
from scripts.validate_work10_strategy import scenario,assets,run
from services.trading.bplus.strategy.engine import Strategy,combine_candidates,news_context
from services.trading.bplus.strategy.models import JSONModel,infer
from services.trading.bplus.integration.files import parse_bars
from services.trading.bplus.quant.core_ml.portable import core_predict


def setup(tmp_path,model=None):
    plan=scenario();clock=[datetime.fromisoformat(plan['steps'][0]['completed_bar']['received_at'])]
    s=Strategy(tmp_path/'strategy.sqlite3',initialize=True,context=plan['context'],clock=lambda:clock[0],model_artifact=model)
    return s,plan,clock


@pytest.mark.parametrize('name',['lightgbm','xgboost'])
def test_existing_artifacts_deterministic_feature_order_missing_and_inference(name):
    p=scenario();at=p['steps'][0]['completed_bar']['received_at'];b=assets()[name];m=JSONModel(b)
    h=parse_bars(p['context']+[p['steps'][0]['completed_bar']],asof=at)
    kwargs={'contract':'MNQZ26','decision_at':at,'received_at':at}
    a=m.predict(h,**kwargs);again=m.predict(h,**kwargs)
    assert a==again and a['forecast']==core_predict(b,a['features'])
    assert list(a['features']['values'])==b['transform']['names']
    assert a['features']['missing_mask']['vix'] is True
    assert a['features']['values']['5m.return1']==pytest.approx(h[-1].close/h[-2].close-1)
    assert not a['performance_approved']
    with pytest.raises(ValueError):m.features(h,**{**kwargs,'received_at':(datetime.fromisoformat(at)+timedelta(seconds=1)).isoformat()})


@pytest.mark.parametrize('case',['opposite','protection','same'])
def test_candidate_combination_has_no_majority_or_arbitrary_weight(case):
    base={'family':'TREND','side':'LONG','stop_points':10.,'target_points':20.,'signal_id':'a'}
    other={**base,'family':'BREAKOUT','signal_id':'b'}
    if case=='opposite':other['side']='SHORT'
    if case=='protection':other['target_points']=30.
    selected,reason=combine_candidates([base,base,other])
    assert bool(selected) is (case=='same')
    if selected:assert selected['families']==['BREAKOUT','TREND']


def test_news_availability_conflict_and_inference_failure_fallback(tmp_path,monkeypatch):
    model=JSONModel(assets()['lightgbm']);s,p,clock=setup(tmp_path,model)
    try:
        monkeypatch.setattr(model,'predict',lambda *a,**kw:(_ for _ in ()).throw(ValueError('synthetic inference failure')))
        s.step(p['steps'][0]['completed_bar'])
        clock[0]=datetime.fromisoformat(p['steps'][1]['completed_bar']['received_at'])
        r=s.step(p['steps'][1]['completed_bar'],{'state':'SOURCE_ERROR','events':[]})
        assert r['decision']=='SHORT' and not r['model_used'] and r['model']['status']=='FAILED_PRICE_ONLY'
        assert r['state']['phase']=='ENTRY_PENDING'
        assert news_context({'state':'AVAILABLE','events':[{'available_at':(clock[0]+timedelta(seconds=1)).isoformat()}]},clock[0])['used'] is False
    finally:s.close()


def test_one_contract_stop_first_atomic_duplicate_and_integrity(tmp_path):
    s,p,clock=setup(tmp_path)
    try:
        for step in p['steps'][:2]:
            clock[0]=datetime.fromisoformat(step['completed_bar']['received_at']);r=s.step(step['completed_bar'])
        assert r['decision']=='SHORT' and r['state']['snapshot']['orders'][0]['quantity']==1
        assert s.step(p['steps'][1]['completed_bar'])==r
        conflict=deepcopy(p['steps'][1]['completed_bar']);conflict['volume']+=1
        assert s.step(conflict)['decision']=='HOLD'
        bar=deepcopy(p['steps'][2]['completed_bar']);bar['high']+=500;bar['low']-=500
        clock[0]=datetime.fromisoformat(bar['received_at']);r=s.step(bar)
        assert r['state']['phase']=='FLAT' and r['decision']=='HOLD'
        assert r['state']['snapshot']['equity_usd']<100000
        assert any(e.get('reason')=='HARD_STOP_FIRST_OR_GAP' for e in r['state']['snapshot']['events'])
        s.close()
        with sqlite3.connect(s.path) as db:db.execute("UPDATE paper_state SET value='1' WHERE key='cash'")
        before=s.path.read_bytes()
        with pytest.raises(ValueError,match='INTEGRITY'):Strategy(s.path,clock=lambda:clock[0])
        assert s.path.read_bytes()==before
    finally:s.close()


def test_invalid_price_and_stale_state_hold_without_financial_mutation(tmp_path):
    s,p,clock=setup(tmp_path)
    try:
        before=s.state();bad=deepcopy(p['steps'][0]['completed_bar']);bad['close']+=.1
        assert s.step(bad)['decision']=='HOLD' and s.state()==before
        assert s.step(p['steps'][0]['completed_bar'],state={'state_hash':'wrong'})['risk_blockers']==['STATE_CONFLICT']
        assert s.state()==before
        delayed=deepcopy(p['steps'][0]['completed_bar']);clock[0]+=timedelta(seconds=61)
        assert s.step(delayed)['accepted'] is False
    finally:s.close()


def test_one_complete_sdk_strategy_scenario(tmp_path):
    pytest.importorskip('programgarden',reason='Full scenario executes in dedicated SDK CI job')
    receipt,package=asyncio.run(run(tmp_path/'delivery'))
    assert receipt['phases']==['FLAT','ENTRY_PENDING','HOLDING','HOLDING','EXIT_PENDING','FLAT']
    assert receipt['model_inferences']==6 and receipt['external_orders']==0
    assert package['package_files']>20 and package['zip_bytes']>0


def test_late_signal_pending_news_veto_and_signal_availability(tmp_path):
    s,p,clock=setup(tmp_path)
    try:
        for step in p['steps'][:2]:
            clock[0]=datetime.fromisoformat(step['completed_bar']['received_at'])+timedelta(seconds=1)
            r=s.step(step['completed_bar'])
        assert r['decision']=='SHORT' and r['available_at']==clock[0].isoformat()
        assert r['signal_generated_at']>r['signal_bar_time']
        clock[0]=datetime.fromisoformat(p['steps'][2]['completed_bar']['received_at'])
        news={'state':'AVAILABLE','context_direction':'LONG','events':[{'available_at':clock[0].isoformat()}]}
        result=s.step(p['steps'][2]['completed_bar'],news)
        assert result['state']['phase']=='FLAT' and result['state']['snapshot']['fills']==[]
        assert 'PENDING_CONTEXT_CONFLICT_CANCELED' in result['reasons']
    finally:s.close()


def test_windows_owner_lock_branch_uses_msvcrt(tmp_path,monkeypatch):
    import sys,types
    from services.trading import paper
    calls=[]
    fake=types.SimpleNamespace(LK_NBLCK=1,LK_UNLCK=2,locking=lambda fd,operation,count:calls.append((operation,count)))
    monkeypatch.setitem(sys.modules,'msvcrt',fake);monkeypatch.setattr(paper,'fcntl',None)
    with paper.ProcessOwner(tmp_path/'windows-owner'):pass
    assert calls==[(1,1),(2,1)]
