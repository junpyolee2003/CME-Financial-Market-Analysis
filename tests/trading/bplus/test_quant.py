"""Numeric evidence acceptance tests. All fits use synthetic fixtures only."""
from dataclasses import replace
from datetime import timedelta
import json
import numpy as np
import pytest
from services.trading.bplus.quant.contract import Cell,DICTIONARY,snapshot,timestamp
from services.trading.bplus.quant.news import NewsFact,news_cells,surprise_cell,ScheduledScenario,scenario_cells
from services.trading.bplus.quant.features import aggregate,technical_cells,targets
from services.trading.bplus.quant.learning import StudyConfig,fit_bundle,run_study,validate_rows,splits
from services.trading.bplus.quant.portable import infer
from services.trading.bplus.quant.registry import ModelRegistry,shadow_decision,run_shadow_cycle,status
from services.trading.bplus.quant.qa import synthetic_rows
from services.trading.bplus.validation import HoldoutLedger,content_hash

T='2026-10-16T12:00:00+00:00';H='a'*64

def cell(**kw):
    return Cell(**({'name':'vix','value':20.,'observed_at':T,'published_at':T,'received_at':T,'available_at':T,'source':'QA','source_hash':H,
                   'transform_version':'v1','revision':'1','unit':'source_declared','role':'VERIFIED_PIT'}|kw))

def fact(**kw):
    return NewsFact(**({'event_id':'CPI_2026_09','article_hash':H,'source':'QA','published_at':T,'received_at':T,
                       'extractor_version':'fixed-schema.v1','resolver_version':'canonical.v1','event_type':'MACRO',
                       'direction_score':-.8,'relevance':.9,'role':'SYNTHETIC_QA_ONLY'}|kw))

@pytest.fixture(scope='module')
def data():return synthetic_rows()
@pytest.fixture(scope='module')
def bundle(data):
    rows=data[0];return fit_bundle(rows[:400],sorted(rows[0]['features']['values']),'ridge',15,StudyConfig(),scope='SYNTHETIC_QA_ONLY',data_hash=H)

@pytest.mark.parametrize('delta',[{'value':float('nan')},{'value':True},{'available_at':'2026-10-16T11:59:59Z'},
                                  {'published_at':'2026-10-16T12:00:00'},{'unit':'probability'},{'source_hash':'invalid'}])
def test_strict_numeric_contract(delta):
    with pytest.raises(ValueError):cell(**delta)

def test_tnum01_deterministic_and_unknown_not_zero():
    a=snapshot([cell()],T,names=['vix','vxn']);b=snapshot([cell()],T,names=['vxn','vix'])
    assert a==b and a['values']['vxn'] is None and a['missing_mask']['vxn']

def test_tnum02_03_new_arrival_correction_and_old_period_revision():
    older=cell(observed_at='2026-10-15T12:00:00Z',value=15.)
    future=cell(value=30.,received_at='2026-10-16T12:01:00Z',available_at='2026-10-16T12:01:00Z',corrected_at='2026-10-16T12:00:30Z',revision='2')
    late_old=replace(older,value=99.,available_at='2026-10-16T12:02:00Z',received_at='2026-10-16T12:02:00Z',revision='3')
    assert snapshot([older,cell(),future,late_old],T,['vix'])['values']['vix']==20
    assert snapshot([older,cell(),future,late_old],'2026-10-16T12:03:00Z',['vix'])['values']['vix']==30

@pytest.mark.parametrize('c,reason',[(cell(received_at=None),'UNKNOWN_RECEIPT'),(cell(availability_basis='PUBLIC_RELEASE_PLUS_60S'),'ESTIMATED_AVAILABILITY'),
                                     (cell(observed_at='2025-01-01T00:00:00Z'),'STALE_OBSERVATION')])
def test_unknown_receipt_estimate_and_stale_excluded(c,reason):
    r=snapshot([c],T,['vix']);assert r['values']['vix'] is None and r['missing_reasons']['vix']==reason

def test_conflicting_revisions_quarantined():
    assert snapshot([cell(),cell(value=21)],T,['vix'])['missing_reasons']['vix']=='CONFLICTING_ASOF_RECORDS'

def test_tnum04_dedup_event_not_article_count():
    a,meta=news_cells([fact()],T);b,other=news_cells([fact(),fact(article_hash='b'*64)],T)
    av={c.name:c.value for c in a};bv={c.name:c.value for c in b}
    assert bv['news.event_count']==1 and bv['news.direction_score']==av['news.direction_score']
    assert other['copies_by_event']['CPI_2026_09']==2 and bv['news.source_reliability'] is None

def test_news_conflicts_and_unknown_receipts_not_fabricated():
    cells,meta=news_cells([fact(),fact(article_hash='b'*64,direction_score=.8)],T)
    assert not cells and meta['rejected'][0]['reason']=='CONFLICTING_EXTRACTIONS'
    assert news_cells([fact(received_at=None)],T)[0]==[]
    with pytest.raises(ValueError):fact(revision=1)
    with pytest.raises(TypeError):fact(order_side='LONG')

def test_tnum05_sentiment_and_market_reaction_independent():
    cells,meta=news_cells([fact()],T)
    reaction=Cell('news.observed_nq_return',.01,T,T,T,T,'ACTUAL_REACTION_FEED',H,'reaction.v1','1','fraction','SYNTHETIC_QA_ONLY')
    r=snapshot(cells+[reaction],T,['news.direction_score','news.observed_nq_return'])
    assert r['values']=={'news.direction_score':-.8,'news.observed_nq_return':.01}
    assert meta['score_is_probability'] is False

def test_surprise_requires_pre_release_consensus_and_real_receipt():
    args={'name':'cpi_surprise','actual':3.2,'consensus':3.1,'consensus_published_at':'2026-10-16T11:59:00Z',
          'consensus_received_at':'2026-10-16T11:59:10Z','published_at':T,'received_at':'2026-10-16T12:00:02Z',
          'source_hash':H,'source':'RELEASE','observed_at':T}
    c=surprise_cell(**args);assert c.value==pytest.approx(.1)
    assert snapshot([c],T,['cpi_surprise'])['values']['cpi_surprise'] is None
    with pytest.raises(ValueError):surprise_cell(**(args|{'consensus_received_at':T}))

def test_scenarios_known_at_not_future_actual():
    e=ScheduledScenario('FOMC','2026-11-01T12:00:00Z',T,T,H,.3)
    c=scenario_cells([e],T);assert {x.name:x.value for x in c}['events30.known_count']==1
    assert not scenario_cells([replace(e,received_at='2026-10-17T12:00:00Z')],T)
    assert not scenario_cells([],T)

def test_complete_frames_exclude_gap_roll_partial_and_unreceived(data):
    _,prices,_=data;p=prices[1:7];t=p[-1].close_time
    assert len(aggregate(p,15,t))==2
    assert len(aggregate(p[:-1],15,t))==1
    assert len(aggregate([*p[:2],replace(p[2],segment='NEW'),*p[3:]],15,t))==1
    assert len(aggregate([*p[:2],replace(p[2],received_at=None),*p[3:]],15,t))==1

def test_causal_technical_future_invariance_daily200_and_instrument_roles(data):
    _,p,m=data;t=p[219].close_time;a=technical_cells(p[:220],'5m',t);b=technical_cells(p,'5m',t)
    assert a==b and next(c for c in a if c.name=='5m.ma200_distance_atr').value is not None
    c=technical_cells(p[:100],'5m',p[99].close_time)
    assert next(c for c in c if c.name=='5m.ma200_distance_atr').value is None
    with pytest.raises(ValueError):technical_cells(m[:220],'5m',t)

def test_target_future_horizon_and_roll_boundary(data):
    _,n,m=data;changed=list(n);changed[10]=replace(n[10],segment='ROLL')
    assert n[9].close_time not in targets(changed,m,15)
    labels=targets(n,m,60);a=labels[n[20].close_time]
    assert timestamp(a['label_end_utc'])-timestamp(n[20].close_time)==timedelta(minutes=60)

@pytest.mark.parametrize('h',[5,15,60])
def test_split_purge_embargo_max_target_horizon(data,h):
    config=StudyConfig(horizons=(h,));folds,hold=splits(len(data[0]),config)
    for f in folds:
        assert f['train_end']+h//5+config.embargo_bars<=f['eval_start']
        assert f['eval_end']<=hold-h//5

def test_train_only_transform_no_future_mutation(data,bundle):
    rows=data[0];copy=json.loads(json.dumps(rows));names=sorted(rows[0]['features']['values'])
    for r in copy[400:]:r['features']['values']['vix']=1e12
    b=fit_bundle(copy[:400],names,'ridge',15,StudyConfig(),scope='SYNTHETIC_QA_ONLY',data_hash=H)
    assert b==bundle
    r=json.loads(json.dumps(rows[0]));r['features']['values']['vix']=1e12
    # Explicitly: transform fitting on train rows responds to train changes.
    b2=fit_bundle([r]+rows[1:400],names,'ridge',15,StudyConfig(),scope='SYNTHETIC_QA_ONLY',data_hash=H)
    assert b2['transform']!=bundle['transform']

def test_json_portable_calibration_uncertainty_and_tamper(data,bundle):
    f=data[0][-1]['features'];a=infer(bundle,f);b=infer(json.loads(json.dumps(bundle)),f)
    assert a==b and 0<a['calibrated_probability']<1 and a['raw_class_probability'] is None
    assert a['adverse_fraction']['LONG']>=0 and a['return_interval90'][0]<=a['raw_return_prediction']<=a['return_interval90'][1]
    with pytest.raises(ValueError):infer(bundle|{'alpha':999},f)

def test_tnum08_synthetic_registry_and_fake_metrics_cannot_approve(tmp_path,bundle,data):
    registry=ModelRegistry(tmp_path/'models.sqlite3')
    with pytest.raises(ValueError):registry.register_validated(bundle,{'scope':'SYNTHETIC_QA_ONLY'}, {},reviewer_attestation=H)
    m={'net_lcb_r':100,'cvar_loss_r':0,'mdd_fraction':0,'correlation_penalty_r':0,'churn_penalty_r':0}
    d=shadow_decision(bundle,data[0][-1]['features'],{'mnq_price':20000},validation_metrics=m)
    assert registry.list_validated()==[] and d['quantity']==0 and d['side']=='FLAT' and d['selection']['selected'] is None

def test_tnum01_deterministic_shadow_account_and_feature_hash(data,bundle):
    f=data[0][-1]['features'];account={'mnq_price':20000,'equity':100000}
    a=shadow_decision(bundle,f,account);b=shadow_decision(bundle,f,account)
    assert a==b and shadow_decision(bundle,f,account|{'equity':90000})['shadow_hash']!=a['shadow_hash']

def test_real_stage1_gate_and_false_scope_relabel(tmp_path,data):
    with pytest.raises(ValueError,match='STAGE1_REAL_TRAINING_BLOCKED'):
        run_study(data[0],scope='REAL_PIT_REVIEWED',stage1_manifest={},ledger=HoldoutLedger(tmp_path/'holdout.sqlite3'))
    with pytest.raises(ValueError):validate_rows(data[0],'REAL_PIT_REVIEWED')

def test_tnum09_common_ablations_holdout_once_and_replay(tmp_path,data):
    # Full runnable study, all 24 comparisons share exact folds/holdout.
    ledger=HoldoutLedger(tmp_path/'holdout.sqlite3');rows=data[0]
    report,models=run_study(rows,scope='SYNTHETIC_QA_ONLY',stage1_manifest={},ledger=ledger)
    assert len(report['comparisons'])==24 and report['holdout_used_for_selection'] is False
    assert report['real_model_adoptions']==0 and all(r['holdout']['metrics']['evaluated_rows']==len(rows)-report['plan']['holdout_start'] for r in report['comparisons'])
    # Reusing final holdout even with identical plan is rejected.
    with pytest.raises(ValueError,match='HOLDOUT_ALREADY_CONSUMED'):
        ledger.consume(report['data_hash'],report['plan_hash'],H)
    assert len({m['model_hash'] for m in models.values()})==24

def test_status_no_real_probability_or_execution():
    r=status();assert r['validated_models']==0 and r['calibrated_real_probability'] is None and r['execution_permitted'] is False

def test_tnum07_hard_exit_precedes_invalid_numeric_input(tmp_path,bundle):
    from .helpers import broker,order,inputs,T
    from services.trading.core import Bar
    from services.trading.bplus.engine import BPlusEngine
    b=broker(tmp_path);b.submit_bplus(order(entry_reference=29628),1,T,.001)
    t=T+timedelta(minutes=5)
    b.on_bar(Bar(t,29628,29629,29627,29628),fill_limit=1)
    assert b.snapshot()['position']
    t+=timedelta(minutes=5);frames,layers,bridge=inputs(t);bridge=replace(bridge,mnq_price=29000,active_nq_price=29000,continuous_price=28999)
    result=run_shadow_cycle(BPlusEngine(b,[],fixture=True),t,frames,layers,bridge,bundle=bundle,feature_snapshot={},regime='TREND')
    assert b.snapshot()['position'] is None
    assert result['numeric_shadow']['status']=='INVALID_NUMERIC_EVIDENCE'
    assert result['cplus']['required_after'] is not None
    assert result['quantity']==0 and result['execution_permitted'] is False

def test_tnum10_api_numeric_read_only_contract():
    from fastapi.testclient import TestClient
    from fastapi import FastAPI
    from services.api.trading import router
    # Keep isolated trading CI independent of the full dashboard/pandas stack.
    # Production FastAPI/Next routing is separately exercised in Chromium CI.
    app=FastAPI();app.include_router(router)
    r=TestClient(app).get('/api/v1/trading/bplus/numeric')
    assert r.status_code==200 and r.json()['execution_permitted'] is False and r.json()['calibrated_real_probability'] is None

def test_inference_rejects_tampered_features_and_pretraining_asof(data,bundle):
    f=json.loads(json.dumps(data[0][-1]['features']));f['values']['vix']=999
    with pytest.raises(ValueError,match='FEATURE_HASH_MISMATCH'):infer(bundle,f)
    with pytest.raises(ValueError,match='MODEL_NOT_YET_AVAILABLE'):infer(bundle,data[0][0]['features'])

def test_holdout_window_cannot_be_reused_by_changing_dataset_hash(tmp_path,data):
    from services.trading.bplus.quant.learning import reserve_holdout_samples
    ledger=HoldoutLedger(tmp_path/'holdout.sqlite3');rows=data[0][-20:]
    reserve_holdout_samples(ledger,rows,H)
    # Different plan/data/labels cannot erase that the same observation window was exposed.
    changed=json.loads(json.dumps(rows));changed[0]['labels']['5']['return']=.99
    with pytest.raises(ValueError,match='HOLDOUT_WINDOW_ALREADY_RESERVED'):reserve_holdout_samples(ledger,changed,'b'*64)

def test_single_class_calibration_absent_not_neutral_probability(data):
    rows=json.loads(json.dumps(data[0][:400]))
    for r in rows[-60:]:r['labels']['15']['return']=.001
    b=fit_bundle(rows,sorted(rows[0]['features']['values']),'ridge',15,StudyConfig(),scope='SYNTHETIC_QA_ONLY',data_hash=H)
    assert b['calibrator'] is None
    assert infer(b,data[0][-1]['features'])['calibrated_probability'] is None

def test_unified_pipeline_new_arrival_only_affects_later_snapshots(data):
    from services.trading.bplus.quant.pipeline import build_snapshot
    _,p,_=data;t=p[499].close_time
    article=fact(published_at=t,received_at=(timestamp(t)+timedelta(minutes=1)).isoformat())
    a,_=build_snapshot(decision_time_utc=t,nq_5m=p[:500],external=[])
    b,_=build_snapshot(decision_time_utc=t,nq_5m=p,external=[],news=[article])
    assert a==b  # Future records/news cannot change even the effective hash.
    c,_=build_snapshot(decision_time_utc=article.received_at,nq_5m=p,news=[article])
    assert c['values']['news.direction_score']==-.8 and c['feature_vector_hash']!=a['feature_vector_hash']

def test_daily_frame_uses_daily_history_and_ma200(data):
    _,p,_=data;base=timestamp(p[0].close_time)
    daily=[replace(x,close_time=(base+timedelta(days=i)).isoformat(),received_at=(base+timedelta(days=i)).isoformat()) for i,x in enumerate(p[:210])]
    cells=technical_cells(daily,'1d',daily[-1].close_time)
    assert next(c.value for c in cells if c.name=='1d.ma200_distance_atr') is not None

def test_raw_dataset_builder_respects_receipt_delay_and_common_targets(data):
    from services.trading.bplus.quant.dataset import build_dataset
    _,p,m=data
    # Receipts after close are available at the explicitly fixed decision delay.
    p=[replace(x,received_at=(timestamp(x.close_time)+timedelta(seconds=2)).isoformat()) for x in p[:65]]
    rows,meta=build_dataset(nq_5m=p,mnq_5m=m[:65],decision_delay_seconds=3)
    assert rows and meta['source_scope']=='SYNTHETIC_QA_ONLY' and not meta['training_approval_granted']
    validate_rows(rows,'SYNTHETIC_QA_ONLY')
    assert all(set(r['labels'])=={'5','15','60'} for r in rows)
    assert all(timestamp(c['available_at'])<=timestamp(r['decision_time_utc']) for r in rows for c in r['features']['provenance'].values())

def test_raw_dataset_builder_cannot_promote_conditional_prices(data):
    from services.trading.bplus.quant.dataset import build_dataset
    _,p,m=data;p=[replace(x,role='CONDITIONAL') for x in p[:65]]
    rows,meta=build_dataset(nq_5m=p,mnq_5m=m[:65])
    assert rows and meta['source_scope']=='CONDITIONAL'
    with pytest.raises(ValueError):validate_rows(rows,'SYNTHETIC_QA_ONLY')

def test_holdout_protects_equivalent_utc_and_overlapping_targets(tmp_path,data):
    from services.trading.bplus.quant.learning import reserve_holdout_samples
    ledger=HoldoutLedger(tmp_path/'holdout.sqlite3');rows=data[0][-20:]
    reserve_holdout_samples(ledger,rows[:1],H)
    same=json.loads(json.dumps(rows[:1]));same[0]['decision_time_utc']=same[0]['decision_time_utc'].replace('+00:00','Z')
    with pytest.raises(ValueError,match='HOLDOUT_WINDOW_ALREADY_RESERVED'):reserve_holdout_samples(ledger,same,'b'*64)
    # Different decision, but its price outcome overlaps the exposed 60m label.
    with pytest.raises(ValueError,match='HOLDOUT_WINDOW_ALREADY_RESERVED'):reserve_holdout_samples(ledger,rows[1:2],'c'*64)
