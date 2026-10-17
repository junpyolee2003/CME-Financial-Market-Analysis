"""Engineering tests use synthetic prices only, never profitability evidence."""
import copy,json,hashlib,csv
from datetime import timedelta
from dataclasses import replace
import pytest
from services.trading.bplus.quant.qa import synthetic_rows
from services.trading.bplus.quant.retrospective import VERSION
from services.trading.bplus.quant.core_ml.learning import fit,CoreConfig
from services.trading.bplus.quant.core_ml.portable import core_predict,core_digest
from services.trading.bplus.quant.core_ml.exposure import assert_unexposed,purged_before,reserve_global
from services.trading.bplus.quant.core_ml.forward import ForwardLedger
from services.trading.bplus.quant.core_ml.integration import shadow,cycle
from services.trading.bplus.quant.core_ml.news_contract import ContextExtraction,NumericEvidence,EventClock
from services.trading.bplus.quant.core_ml.nq_import import load_nq,aggregate,paired_asof
from services.trading.bplus.quant.contract import timestamp
from services.trading.bplus.quant.registry import ModelRegistry

H='a'*64
@pytest.fixture(scope='module')
def rows():
    data=copy.deepcopy(synthetic_rows()[0])
    for r in data:
        r.update(source_scope='EXPLORATORY_RETROSPECTIVE',contract='MNQZ26',segment_id=0,clean21=True,session_date=r['decision_time_utc'][:10])
        f=r['features'];f.update(version=VERSION,scope='EXPLORATORY_RETROSPECTIVE')
        for p in f['provenance'].values():p['role']='RETROSPECTIVE_NOT_PIT_VERIFIED'
        f['feature_vector_hash']=core_digest({k:v for k,v in f.items() if k!='feature_vector_hash'})
    return data

@pytest.fixture(scope='module',params=['ridge','logistic','lightgbm','xgboost'])
def fitted(request,rows):
    config=CoreConfig(calibration_size=60,max_features=5,trees=8)
    b=fit(rows[:500],sorted(rows[0]['features']['values']),request.param,15,config,data_hash=H)
    return b,config

def test_actual_fit_native_and_json_reload(rows,fitted):
    b,_=fitted;p=core_predict(b,rows[-1]['features']);assert p==core_predict(json.loads(json.dumps(b)),rows[-1]['features'])
    assert p['execution_permitted'] is False and p['pit_certified'] is False and p['validated_real_probability'] is None
    assert len(b['inner_search'])==2 and all(len(s['folds'])==2 for s in b['inner_search'])
    for s in b['inner_search']:
        for f in s['folds']:assert timestamp(f['train_last_label'])+timedelta(minutes=60)<timestamp(f['validation_start'])
    if b['kind'] in ('lightgbm','xgboost'):
        assert set(b['persistence_parity'])=={'return','direction'}
        assert all(p['native_reload_max_error']==0 for p in b['persistence_parity'].values())

def test_refit_reproducible_train_only(rows,fitted):
    b,c=fitted;new=copy.deepcopy(rows)
    for r in new[500:]:r['features']['values']['vix']=1e9
    again=fit(new[:500],sorted(rows[0]['features']['values']),b['kind'],15,c,data_hash=H)
    assert b==again
    assert core_predict(b,rows[-1]['features'])['prediction_hash']==core_predict(again,rows[-1]['features'])['prediction_hash']

def test_research_cannot_promote_or_override_selector(tmp_path,rows,fitted):
    b,_=fitted;r=ModelRegistry(tmp_path/'registry.sqlite3');report={'scope':b['scope']};report['report_hash']=core_digest(report)
    with pytest.raises(ValueError,match='REAL_PIT'):r.register_validated(b,report,{},reviewer_attestation=H)
    setups=[{'family':s,'side':'LONG','stop_points':10,'setup_id':'fresh','news_available':False} for s in ('TREND','BREAKOUT','PULLBACK','MEAN_REVERSION','EVENT')]
    account={'mnq_price':20000,'contract':'MNQZ26','regime':'TREND','equity':100000}
    a=shadow(b,rows[-1]['features'],account,setups);assert a==shadow(b,rows[-1]['features'],account,setups)
    assert a['quantity']==0 and a['selection']['selected'] is None and len(a['candidates'])==5
    assert a['candidates'][-1]['event_blocker']=='NEWS_UNAVAILABLE_NO_TRADE'
    with pytest.raises(ValueError):shadow(b,rows[-1]['features'],account|{'contract':'NQZ26'},setups)

def test_tamper_and_future_revisions(rows,fitted):
    b,_=fitted;f=copy.deepcopy(rows[-1]['features']);f['values']['vix']=999
    with pytest.raises(ValueError,match='FEATURE_HASH'):core_predict(b,f)
    with pytest.raises(ValueError,match='MODEL_HASH'):core_predict(b|{'kind':'bad'},rows[-1]['features'])
    f=copy.deepcopy(rows[-1]['features']);next(iter(f['provenance'].values()))['available_at']='2027-01-01T00:00:00+00:00'
    f['feature_vector_hash']=core_digest({k:v for k,v in f.items() if k!='feature_vector_hash'})
    with pytest.raises(ValueError,match='FUTURE_FEATURE'):core_predict(b,f)

def test_spent_966_and_target_overlap_cannot_change_scope_or_instrument(rows,tmp_path):
    r=copy.deepcopy(rows[0]);r['decision_time_utc']='2026-10-08T16:00:00Z';r['source_scope']='REAL_PIT_REVIEWED';r['contract']='RENAMED'
    for h,l in r['labels'].items():l.update(label_start_utc=r['decision_time_utc'],label_end_utc=(timestamp(r['decision_time_utc'])+timedelta(minutes=int(h))).isoformat())
    with pytest.raises(ValueError,match='EXPOSED_966'):assert_unexposed([r])
    reserve_global(tmp_path/'sealed.sqlite3',rows[:1],H)
    other=copy.deepcopy(rows[:1]);other[0]['source_scope']='RENAMED'
    with pytest.raises(ValueError,match='ALREADY_RESERVED'):reserve_global(tmp_path/'sealed.sqlite3',other,'b'*64)

def test_gap_and_event_aware_purge(rows):
    cutoff=rows[300]['decision_time_utc'];copyrows=copy.deepcopy(rows[:300]);copyrows[0]['event_ids']=['same-event']
    train=purged_before(copyrows,cutoff,forbidden_events=['same-event'])
    assert copyrows[0] not in train
    assert all(max(timestamp(l['label_end_utc']) for l in r['labels'].values())+timedelta(minutes=60)<timestamp(cutoff) for r in train)

def test_forward_no_backfill_or_postdiction(tmp_path,rows,fitted):
    b,_=fitted;ledger=ForwardLedger(tmp_path/'forward.sqlite3');freeze=timestamp('2026-10-16T12:00:00Z')
    ledger.freeze(b,{'test':'SYNTHETIC'},clock=freeze)
    with pytest.raises(Exception):ledger.freeze(b,{},clock=freeze)
    with pytest.raises(ValueError,match='BACKFILL'):ledger.record(b,rows[-1]['features'],clock=freeze)
    r=copy.deepcopy(rows[-1]);f=r['features'];f['decision_time_utc']='2026-10-16T12:05:00+00:00';r['decision_time_utc']=f['decision_time_utc']
    for p in f['provenance'].values():p.update(availability_basis='MEASURED_RECEIPT',received_at=f['decision_time_utc'], available_at=f['decision_time_utc'])
    f['feature_vector_hash']=core_digest({k:v for k,v in f.items() if k!='feature_vector_hash'})
    ledger.record(b,f,clock=timestamp(f['decision_time_utc']))
    for h,l in r['labels'].items():l.update(label_start_utc=f['decision_time_utc'],label_end_utc=(timestamp(f['decision_time_utc'])+timedelta(minutes=int(h))).isoformat())
    with pytest.raises(ValueError,match='NOT_MATURE'):ledger.outcome(r,clock=timestamp(f['decision_time_utc']))
    ledger.outcome(r,clock=timestamp('2026-10-16T13:06:00Z'))
    with pytest.raises(Exception):ledger.outcome(r,clock=timestamp('2026-10-16T13:07:00Z'))
    assert ledger.status()['outcomes']==1

def test_news_context_conflict_missing_and_evidence():
    body='Revenue beats; guidance cut 10%';h=hashlib.sha256(body.encode()).hexdigest()
    n=ContextExtraction('Revenue beats',body,None,'2026-10-16T12:00:00Z','2026-10-16T12:00:01Z',None,'fixture.v1',h,1,-1,False,
        evidence=(NumericEvidence('guidance_change',-10,'percent',23,30,'TELEGRAM_BODY'),))
    assert n.at('2026-10-16T12:00:02Z')['reason']=='CONTEXT_CONFLICT'
    assert replace(n,received_at=None).at('2026-10-16T12:00:02Z')['decision']=='NO_TRADE'
    with pytest.raises(ValueError):replace(n,body_hash=H).at('2026-10-16T12:00:02Z')
    e=EventClock('e',n.published_at,n.received_at,'INITIAL_SHOCK')
    assert e.transition('2026-10-16T12:05:00Z','REVERSION')=='REVERSION'
    assert replace(e,received_at=None).transition('2026-10-16T12:05:00Z','REVERSION')=='UNCERTAIN'

def test_hard_stop_runs_before_invalid_core_model(tmp_path):
    from .helpers import broker,order,inputs,T
    from services.trading.core import Bar
    from services.trading.bplus.engine import BPlusEngine
    b=broker(tmp_path);b.submit_bplus(order(entry_reference=29628),1,T,.001)
    t=T+timedelta(minutes=5);b.on_bar(Bar(t,29628,29629,29627,29628),fill_limit=1)
    t+=timedelta(minutes=5);frames,layers,bridge=inputs(t);bridge=replace(bridge,mnq_price=29000,active_nq_price=29000,continuous_price=28999)
    result=cycle(BPlusEngine(b,[],fixture=True),t,frames,layers,bridge,bundle={},feature_snapshot={},regime='TREND')
    assert b.snapshot()['position'] is None and result['core_ml_shadow']['status']=='BLOCKED'
    assert result['quantity']==0 and result['cplus']['required_after'] is not None

def test_nq_offline_ingest_roll_gap_aggregation_and_basis(tmp_path):
    start=timestamp('2026-10-16T12:01:00Z');rs=[]
    for i in range(15):
        t=(start+timedelta(minutes=i)).isoformat()
        rs.append(dict(close_time_utc=t,received_at=t,available_at=t,instrument='NQ_CONTINUOUS',underlying_contract='NQZ26',
            roll_policy_id='vendor.v1',adjustment_policy_id='UNADJUSTED',open=20000,high=20001,low=19999,close=20000,volume=10))
    p=tmp_path/'vendor.csv'
    def write(rows):
        with p.open('w') as f:
            w=csv.DictWriter(f,fieldnames=rs[0].keys(),extrasaction='ignore');w.writeheader();w.writerows(rows)
    write(rs);manifest=dict(provider='SYNTHETIC_FIXTURE_NOT_REAL_CME',source_url='https://example.test',license_reference='QA',
        source_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),roll_policy_id='vendor.v1',adjustment_policy_id='UNADJUSTED',bar_label='UTC_CLOSE',source_role='NQ_CONTINUOUS_ANALYTICAL')
    loaded,info=load_nq(p,manifest)
    assert info['rows']==15 and not info['continuous_verified'] and not info['six_month_coverage']
    assert len(aggregate(loaded,5))==3 and len(aggregate(loaded,10))==1 and len(aggregate(loaded,15))==1
    assert len(aggregate(loaded[:-1],15))==0 and not aggregate(loaded,60)
    changed=copy.deepcopy(loaded);changed[4]['underlying_contract']='NQH27';assert len(aggregate(changed,5))==2
    changed=copy.deepcopy(loaded);changed[0]['instrument']='MNQZ26';write(changed);manifest['source_sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
    with pytest.raises(ValueError,match='GENUINE_NQ'):load_nq(p,manifest)
    n=loaded[-1];m=n|{'instrument':'MNQ_CONTRACT','contract':'MNQZ26','close':20000.25}
    assert paired_asof(n,m,n['close_time_utc'])['analytical_basis_points']==.25
    with pytest.raises(ValueError):paired_asof(n|{'adjustment_policy_id':'BACK_ADJUSTED'},m,n['close_time_utc'])
    with pytest.raises(ValueError):paired_asof(n,m,'2026-10-16T12:20:00Z')

def test_api_core_ml_read_only():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from services.api.trading import router
    app=FastAPI();app.include_router(router);client=TestClient(app)
    r=client.get('/api/v1/trading/bplus/core-ml');assert r.status_code==200
    assert r.json()['approved_models']==0 and r.json()['old_966_reused'] is False and r.json()['execution_permitted'] is False
    assert client.post('/api/v1/trading/bplus/core-ml').status_code==405

def test_codenode_float32_rounding_matches_native():
    import numpy as np
    from services.trading.bplus.quant.core_ml.portable import float32
    values=np.random.default_rng(20261016).normal(0,10,10000).tolist()+[0.,-0.,2**-149,2**-150,1+2**-24,1+3*2**-24]
    assert all(float32(v)==float(np.float32(v)) for v in values)

def test_core_outer_intervals_have_no_outcome_overlap():
    import pathlib
    p=pathlib.Path('docs/competition2026/core_ml_a_plan.json')
    if not p.is_file():pytest.skip('Actual frozen plan is created after the archive fit')
    plan=json.loads(p.read_text());previous=None
    for fold in plan['folds']:
        assert timestamp(fold['train_last_label'])+timedelta(minutes=60)<timestamp(fold['eval_start'])
        if previous:assert timestamp(previous)+timedelta(minutes=60)<timestamp(fold['eval_start'])
        previous=fold['eval_end']

def test_ohlc_without_prior_bar_abstains_safely(rows,fitted):
    import pandas as pd
    from services.trading.bplus.quant.retrospective.shadow import ohlc_replay
    b,c=fitted;r=rows[-1]
    bar={'decision_time_utc':r['decision_time_utc'],'session_date':r['session_date'],'segment_id':0,'open':20000.,'high':20001.,'low':19999.,'close':20000.,'volume':10}
    result=ohlc_replay(b,[r],pd.DataFrame([bar]),r['decision_time_utc'],c,predictor=core_predict)
    assert result['trade_count']==0 and result['execution_permitted'] is False


def test_s0_core_model_rejects_future_first_receipt_even_when_availability_is_forged(rows, fitted):
    b,_=fitted
    f=copy.deepcopy(rows[-1]['features'])
    at=timestamp(f['decision_time_utc'])
    p=next(iter(f['provenance'].values()))
    p['received_at']=(at+timedelta(seconds=1)).isoformat()
    f['feature_vector_hash']=core_digest({k:v for k,v in f.items() if k!='feature_vector_hash'})
    with pytest.raises(ValueError,match='FUTURE_FEATURE'):
        core_predict(b,f)
    p['received_at']=(at-timedelta(seconds=1)).isoformat()
    p['available_at']=(at-timedelta(seconds=2)).isoformat()
    f['feature_vector_hash']=core_digest({k:v for k,v in f.items() if k!='feature_vector_hash'})
    with pytest.raises(ValueError,match='FEATURE_RECEIPT_AVAILABILITY_INVERSION'):
        core_predict(b,f)


def test_s0_aggregated_nq_tracks_latest_receipt_and_availability():
    from datetime import datetime,timezone
    at=datetime(2026,10,15,12,tzinfo=timezone.utc)
    base=[]
    for i in range(5):
        clock=(at+timedelta(minutes=i+1)).isoformat()
        base.append(dict(close_time_utc=clock,received_at=clock,available_at=clock,
                         underlying_contract='NQZ26',roll_policy_id='QA',
                         adjustment_policy_id='UNADJUSTED',open=20000.,high=20001.,
                         low=19999.,close=20000.,volume=2))
    base[0]['received_at']=(at+timedelta(minutes=30)).isoformat()
    base[0]['available_at']=(at+timedelta(minutes=31)).isoformat()
    frame=aggregate(base,5)
    assert len(frame)==1
    assert frame[0]['received_at']==base[0]['received_at']
    assert frame[0]['available_at']==base[0]['available_at']
    assert frame[0]['available_at']>frame[0]['close_time_utc']



def test_retrospective_backfill_is_explicit_and_cannot_hide_future_observation(rows,fitted):
    from services.trading.bplus.quant.core_ml.portable import research_predict
    b,_=fitted;f=copy.deepcopy(rows[-1]['features']);at=timestamp(f['decision_time_utc'])
    p=next(iter(f['provenance'].values()))
    p.update(received_at=(at+timedelta(days=2)).isoformat(),availability_basis='BACKFILL_CLOSE_TIME_HYPOTHESIS_NOT_HISTORICAL_RECEIPT',status='RETROSPECTIVE_NOT_PIT_VERIFIED')
    f['feature_vector_hash']=core_digest({k:v for k,v in f.items() if k!='feature_vector_hash'})
    with pytest.raises(ValueError,match='FUTURE_FEATURE'):core_predict(b,f)
    assert research_predict(b,f)['execution_permitted'] is False
    p['observation_time']=(at+timedelta(minutes=1)).isoformat()
    f['feature_vector_hash']=core_digest({k:v for k,v in f.items() if k!='feature_vector_hash'})
    with pytest.raises(ValueError,match='FUTURE_FEATURE'):research_predict(b,f)
