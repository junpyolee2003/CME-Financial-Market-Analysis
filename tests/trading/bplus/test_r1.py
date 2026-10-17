"""All live collector inputs here are SYNTHETIC; never counted as real receipts."""
import copy,json,math,sqlite3
from datetime import datetime,timezone,timedelta
from dataclasses import replace
import pandas as pd,numpy as np
import pytest
from services.trading.bplus.quant.core_ml.portable import core_digest
from services.trading.bplus.quant.core_ml.learning import fit,CoreConfig
from services.trading.bplus.quant.core_ml.forward import ForwardLedger
from services.trading.bplus.quant.core_ml.exposure import assert_training_archive_only
from services.trading.bplus.quant.qa import synthetic_rows
from services.trading.bplus.quant.retrospective import VERSION
from services.trading.bplus.quant.r1.collector import Collector
from services.trading.bplus.quant.r1.sessions import SessionCalendar,session_bars,daily_ma200,audit_rolls
from services.trading.bplus.quant.r1.features import feature_frame,augment,NAMES
from services.trading.bplus.quant.core_ml.nq_import import paired_asof

T=datetime(2026,10,16,12,tzinfo=timezone.utc)
SOURCE={'source_id':'SYNTHETIC_QA','source_url':'https://example.test/market-data','license_reference':'FIXTURE_NOT_LICENSE',
        'evidence_sha256':'a'*64,'fixture':True,'rights_reviewed':True,'max_lag_seconds':30}
CAL={'timezone':'America/Chicago','source_url':'https://example.test/calendar','source_sha256':'b'*64,
     'sessions':[{'session_date':'2026-10-16','week_id':'2026-W42','intervals_utc':[[T.isoformat(),(T+timedelta(hours=6)).isoformat()]]}],
     'complete_weeks':{'2026-W42':['2026-10-16']}}

def bar(i,**kw):
    at=T+timedelta(minutes=i+1);c=20000+round((3*math.sin(i/7)+i*.01)*4)/4
    return {'source_id':'SYNTHETIC_QA','contract':'MNQZ26','bar_close_time_utc':at.isoformat(),'provider_published_at':(at+timedelta(seconds=1)).isoformat(),
            'open':c,'high':c+1,'low':c-1,'close':c,'volume':100+i%10,'revision':0,'complete':True,'interval_minutes':1}|kw

@pytest.fixture(scope='module')
def models():
    rows=copy.deepcopy(synthetic_rows()[0])
    for r in rows:
        f=r['features'];f.update(scope='EXPLORATORY_RETROSPECTIVE',version=VERSION)
        for p in f['provenance'].values():p['role']='RETROSPECTIVE_NOT_PIT_VERIFIED'
        f['feature_vector_hash']=core_digest({k:v for k,v in f.items() if k!='feature_vector_hash'})
    return {str(h):fit(rows[:500],sorted(rows[0]['features']['values']),'ridge',h,CoreConfig(trees=8,calibration_size=60,max_features=5),data_hash='a'*64) for h in (5,15,60)}

@pytest.mark.parametrize('change,reason',[
 ({'contract':'NQZ26'},'UNKNOWN_OR_ROLLED_CONTRACT'),({'complete':False},'INCOMPLETE'),({'source_id':'other'},'UNIDENTIFIED'),
 ({'revision':1},'CORRECTION'),({'provider_published_at':(T+timedelta(hours=1)).isoformat()},'PUBLISH_CLOCK'),
 ({'producer_received_at':(T+timedelta(hours=1)).isoformat()},'RECEIVER_CLOCK'),({'close':20000.1},'TICK_ERROR')])
def test_forward_reject_faults(tmp_path,models,change,reason):
    c=Collector(tmp_path,models,SOURCE,CAL,now=T);result=c.observe(bar(0,**change),now=T+timedelta(minutes=1,seconds=2))
    assert reason in result and not c.status()['forward_live_received_rows'];c.stop(now=T+timedelta(minutes=2))

def test_missing_source_untrusted_endpoint_and_contract_horizon(tmp_path,models):
    for change in ({'rights_reviewed':False},{'source_url':'https://openapi.ls-sec.co.kr/account'},{'evidence_sha256':''},{'source_url':'https://example.test/market-data?api_key=hidden'}):
        if '?' in change.get('source_url',''):
            with pytest.raises(ValueError,match='NO_CREDENTIALS'):Collector(tmp_path/'query',models,SOURCE|change,CAL,now=T)
            continue
        c=Collector(tmp_path/str(len(str(change))),models,SOURCE|change,CAL,now=T)
        assert not c.source_allowed()
        with pytest.raises(ValueError,match='AUTHORIZED'):c.observe(bar(0),now=T+timedelta(minutes=1,seconds=2))
        c.stop(now=T)
    with pytest.raises(ValueError,match='HORIZONS'):Collector(tmp_path/'bad',models|{'5':models['15']},SOURCE,CAL,now=T)

def test_live_pipeline_warmup_predictions_separate_maturity_and_restart(tmp_path,models):
    c=Collector(tmp_path,models,SOURCE,CAL,now=T)
    for i in range(175):assert c.observe(bar(i),now=T+timedelta(minutes=i+1,seconds=2))=='ACCEPTED'
    assert all(l.status()['predictions']==1 for l in c.ledgers.values())
    assert all(l.status()['matured_horizon_outcomes']==0 for l in c.ledgers.values())
    for i in range(175,181):c.observe(bar(i),now=T+timedelta(minutes=i+1,seconds=2))
    assert c.ledgers['5'].status()['matured_horizon_outcomes']==1
    assert c.ledgers['15'].status()['matured_horizon_outcomes']==0
    tip=c.verify_audit();assert len(tip)==64
    with pytest.raises(ValueError,match='WRITER_ACTIVE'):Collector(tmp_path,models,SOURCE,CAL,now=T+timedelta(minutes=181,seconds=3))
    c.stop(now=T+timedelta(minutes=181,seconds=3));c2=Collector(tmp_path,models,SOURCE,CAL,now=T+timedelta(minutes=181,seconds=4))
    assert c2.observe(bar(180),now=T+timedelta(minutes=181,seconds=5))=='DUPLICATE'
    assert c2.accepted()[-1]['received_at']==(T+timedelta(minutes=181,seconds=2)).isoformat()
    for i in range(181,241):c2.observe(bar(i),now=T+timedelta(minutes=i+1,seconds=2))
    assert all(l.status()['matured_horizon_outcomes']>0 for l in c2.ledgers.values())
    s=c2.status();assert s['forward_live_received_rows']==s['forward_predictions_preregistered']==s['matured_future_outcomes']==0
    assert s['fixture_received_rows']==241 and not s['provider_verified']
    with c2.db() as db:
        with pytest.raises(sqlite3.IntegrityError):db.execute("UPDATE raw SET status='ACCEPTED'")
    c2.stop(now=T+timedelta(minutes=242))

def test_forward_duplicate_timestamp_alias_revision_and_unknown_session(tmp_path,models):
    c=Collector(tmp_path,models,SOURCE,CAL,now=T);r=bar(0);at=T+timedelta(minutes=1,seconds=2)
    assert c.observe(r,now=at)=='ACCEPTED'
    assert c.observe(r|{'bar_close_time_utc':r['bar_close_time_utc'].replace('+00:00','Z')},now=at+timedelta(seconds=1))=='DUPLICATE'
    assert c.observe(r|{'close':20000.25},now=at+timedelta(seconds=2))=='QUARANTINED_REVISION_CONFLICT'
    assert c.observe(bar(3),now=T+timedelta(minutes=4,seconds=2))=='ACCEPTED'
    assert c.accepted()[-1]['segment_id']==1
    assert c.observe(bar(2),now=T+timedelta(minutes=4,seconds=3))=='NONMONOTONE_OR_LATE'
    assert c.observe(bar(360),now=T+timedelta(minutes=361,seconds=2))=='UNKNOWN_SESSION_OR_SPECIAL_CLOSURE'
    with pytest.raises(ValueError,match='SCHEMA_FIELDS'):c.observe(r|{'api_key':'DO_NOT_STORE'},now=at)
    c.stop(now=T+timedelta(minutes=362))

def test_forward_outcomes_excluded_even_with_alias():
    r={'decision_time_utc':T.isoformat(),'source_scope':'RENAMED','labels':{'5':{'label_start_utc':T.isoformat(),'label_end_utc':(T+timedelta(minutes=5)).isoformat()}}}
    with pytest.raises(ValueError,match='FORWARD_OR_POST'):assert_training_archive_only([r])

def test_cfa_features_causal_gap_reset_and_constant_zero_vol():
    stamps=pd.date_range('2026-09-01T00:00:00Z',periods=100,freq='5min')
    df=pd.DataFrame({'decision_time_utc':[t.isoformat() for t in stamps],'segment_id':0,'close':20000+np.sin(np.arange(100)),'volume':np.arange(100)+1})
    a=feature_frame(df);changed=df.copy();changed.loc[90:,'close']*=3
    b=feature_frame(changed);assert all(a[t]==b[t] for t in df.decision_time_utc[:90])
    changed=df.copy();changed.loc[50:,'segment_id']=1;c=feature_frame(changed)
    assert all(c[df.decision_time_utc[50]][n] is None for n in NAMES)
    df['close']=20000.;v=feature_frame(df);assert v[df.decision_time_utc.iloc[-1]]['cfa.risk_momentum15'] is None

def nqrow(t,**kw):return {'close_time_utc':t,'received_at':t,'available_at':t,'instrument':'NQ_CONTINUOUS','underlying_contract':'NQZ26','adjustment_policy_id':'UNADJUSTED','open':20000,'high':20001,'low':19999,'close':20000,'volume':1}|kw

def test_session_day_week_no_utc_midnight_or_incomplete_roll():
    cal={'timezone':'America/Chicago','source_url':'https://example.test','source_sha256':'a'*64,'sessions':[{'session_date':'2026-03-09','week_id':'W1','intervals_utc':[['2026-03-08T23:59:00Z','2026-03-09T00:01:00Z']]}],'complete_weeks':{'W1':['2026-03-09']}}
    c=SessionCalendar(cal);rs=[nqrow('2026-03-09T00:00:00Z'),nqrow('2026-03-09T00:01:00Z')]
    daily=session_bars(rs,c);assert len(daily)==1 and len(session_bars(rs,c,'1w'))==1
    assert daily[0]['session_date']=='2026-03-09' and daily[0]['input_bars']==2
    assert not session_bars(rs[:-1],c) and not session_bars([rs[0],rs[1]|{'underlying_contract':'NQH27'}],c)
    assert daily_ma200(daily) is None
    fake=[daily[0]|{'session_date':t.date().isoformat()} for t in pd.bdate_range('2025-01-01',periods=200)];assert daily_ma200(fake)==20000
    with pytest.raises(ValueError):session_bars([rs[0],rs[0]],c)

def test_roll_manifest_and_same_expiry_not_carry():
    a=nqrow('2026-10-16T12:00:00Z');b=nqrow('2026-10-16T12:01:00Z',underlying_contract='NQH27',close=20100)
    manifest={'source_sha256':'a'*64,'policy_id':'QA','rolls':[{'effective_at_utc':b['close_time_utc'],'from_contract':'NQZ26','to_contract':'NQH27','adjustment':100}]}
    r=audit_rolls([a,b],manifest);assert r['changes'][0]['raw_gap_points']==100 and not r['changes'][0]['same_time_roll_gap_verified']
    with pytest.raises(ValueError,match='UNEXPLAINED'):audit_rolls([a,b],manifest|{'rolls':[]})
    with pytest.raises(ValueError,match='SAME_EXPIRY'):paired_asof(a,a|{'instrument':'MNQ_CONTRACT','contract':'MNQH27'},a['close_time_utc'])

@pytest.mark.parametrize('day,start,end',[('2026-03-06','2026-03-05T23:00:00Z','2026-03-06T22:00:00Z'),('2026-03-09','2026-03-08T22:00:00Z','2026-03-09T21:00:00Z'),('2026-11-02','2026-11-01T23:00:00Z','2026-11-02T22:00:00Z')])
def test_explicit_chicago_dst_session_windows(day,start,end):
    from services.trading.bplus.quant.contract import timestamp
    cal=SessionCalendar({'timezone':'America/Chicago','source_url':'https://example.test/SYNTHETIC','source_sha256':'a'*64,'sessions':[{'session_date':day,'week_id':'fixture','intervals_utc':[[start,end]]}]})
    assert len(cal.minute_map)==23*60 and cal.at(end)['session_date']==day
    assert cal.at(start) is None and cal.at((timestamp(end)+timedelta(minutes=1)).isoformat()) is None


def test_collector_correction_blocks_pending_label(tmp_path,models):
    c=Collector(tmp_path,models,SOURCE,CAL,now=T)
    for i in range(175):c.observe(bar(i),now=T+timedelta(minutes=i+1,seconds=2))
    c.observe(bar(174,close=bar(174)['close']+.25),now=T+timedelta(minutes=175,seconds=3))
    for i in range(175,181):c.observe(bar(i),now=T+timedelta(minutes=i+1,seconds=2))
    assert c.ledgers['5'].status()['matured_horizon_outcomes']==0 and c.status()['rejected_outcomes']>0


def test_partial_freeze_restart_and_immutable_prediction(tmp_path,models):
    c=Collector(tmp_path,models,SOURCE,CAL,now=T);c.stop(now=T)
    # Simulate interrupted startup after freezing models but before config row.
    with c.db() as db:
        db.execute('DROP TRIGGER immutable_config_DELETE');db.execute('DELETE FROM config')
    recovered=Collector(tmp_path,models,SOURCE,CAL,now=T+timedelta(seconds=1));assert recovered.status()['raw_records']==0
    recovered.stop(now=T+timedelta(seconds=2))

def test_r1_api_readonly():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from services.api.trading import router
    app=FastAPI();app.include_router(router);c=TestClient(app)
    r=c.get('/api/v1/trading/bplus/r1');assert r.status_code==200 and r.json()['execution_permitted'] is False and r.json()['approved_models']==0
    assert c.post('/api/v1/trading/bplus/r1').status_code==405


def test_raw_numeric_counterfactual_equals_validated_inference(models):
    from services.trading.bplus.quant.r1.research import raw
    from services.trading.bplus.quant.core_ml.portable import core_predict
    rows=copy.deepcopy(synthetic_rows()[0]);f=rows[-1]['features'];f.update(scope='EXPLORATORY_RETROSPECTIVE',version=VERSION)
    for p in f['provenance'].values():p['role']='RETROSPECTIVE_NOT_PIT_VERIFIED'
    f['feature_vector_hash']=core_digest({k:v for k,v in f.items() if k!='feature_vector_hash'})
    for b in models.values():assert raw(b,f['values'])==core_predict(b,f)['raw_return_prediction']

def test_multihorizon_policy_keeps_15m_target_and_rejects_return_pooling():
    from services.trading.bplus.quant.r1.portable import combine
    p={'decision_time_utc':T.isoformat(),'feature_vector_hash':'a'*64,'model_hash':'b'*64,'release_status':'RESEARCH','execution_permitted':False,
       'return_interval90':[-.01,.01],'out_of_distribution':False,'adverse_fraction':{'LONG':.01,'SHORT':.01},'raw_class_probability':.6,'calibrated_probability':.55}
    ps=[p|{'horizon_minutes':h,'raw_return_prediction':r} for h,r in [(5,-.001),(15,.002),(60,.005)]]
    with pytest.raises(ValueError,match='DIFFERENT_TARGET'):combine(ps,'SAME_TARGET_EQUAL_MEAN','c'*64)
    r=combine(ps,'15M_PAYOFF_SIGN_CONSENSUS','c'*64)
    assert r['policy_abstain'] is True and r['raw_return_prediction']==.002 and r['horizon_minutes']==15 and not r['execution_permitted']
    assert r['prediction_hash']==core_digest({k:v for k,v in r.items() if k!='prediction_hash'})
    with pytest.raises(ValueError):combine([ps[0],ps[1]|{'feature_vector_hash':'d'*64}],'SAME_TARGET_EQUAL_MEAN','c'*64)

def test_nq_pipeline_end_to_end_explicit_synthetic_manifest(tmp_path):
    import csv,hashlib
    from services.trading.bplus.quant.r1.nq_pipeline import run
    rows=[]
    for i in range(15):
        t=(T+timedelta(minutes=i+1)).isoformat();rows.append(nqrow(t,roll_policy_id='QA'))
    path=tmp_path/'nq.csv'
    with path.open('w') as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    manifest={'provider':'SYNTHETIC_FIXTURE','source_url':'https://example.test','license_reference':'QA','source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
        'roll_policy_id':'QA','adjustment_policy_id':'UNADJUSTED','bar_label':'UTC_CLOSE','source_role':'NQ_CONTINUOUS_ANALYTICAL'}
    calendar=copy.deepcopy(CAL);calendar['sessions'][0]['intervals_utc']=[[T.isoformat(),(T+timedelta(minutes=15)).isoformat()]]
    frames,status=run(path,manifest,calendar,{'source_sha256':'c'*64,'policy_id':'QA','rolls':[]})
    assert status['rows']==15 and status['intraday_rows']['5m']==3 and len(frames['1d'])==1 and len(frames['1w'])==1
    assert status['daily_ma200'] is None and not status['continuous_verified']

def test_source_model_freeze_rejects_mutation_and_receipt_is_immutable(tmp_path,models):
    c=Collector(tmp_path,models,SOURCE,CAL,now=T);c.stop(now=T)
    with pytest.raises(ValueError,match='FROZEN_SOURCE_MODEL'):Collector(tmp_path,models,SOURCE|{'source_id':'changed'},CAL,now=T+timedelta(seconds=1))
    c=Collector(tmp_path,models,SOURCE,CAL,now=T+timedelta(seconds=2))
    for i in range(175):c.observe(bar(i),now=T+timedelta(minutes=i+1,seconds=2))
    with sqlite3.connect(c.ledgers['15'].path) as db:
        with pytest.raises(sqlite3.IntegrityError):db.execute("UPDATE predictions SET recorded='2020-01-01'")
    c.stop(now=T+timedelta(minutes=176))

def test_legacy_forward_entry_also_rejects_shortened_60m_labels(tmp_path,models):
    rows=copy.deepcopy(synthetic_rows()[0]);f=rows[-1]['features'];at=T+timedelta(minutes=5)
    f.update(scope='EXPLORATORY_RETROSPECTIVE',version=VERSION,decision_time_utc=at.isoformat())
    for p in f['provenance'].values():p.update(role='RETROSPECTIVE_NOT_PIT_VERIFIED',received_at=at.isoformat(),available_at=at.isoformat(),availability_basis='MEASURED_RECEIPT')
    f['feature_vector_hash']=core_digest({k:v for k,v in f.items() if k!='feature_vector_hash'})
    l=ForwardLedger(tmp_path/'legacy.sqlite3');l.freeze(models['60'],{'fixture':True},clock=T);l.record(models['60'],f,clock=at)
    bad={'decision_time_utc':at.isoformat(),'labels':{'60':{'label_start_utc':at.isoformat(),'label_end_utc':(at+timedelta(minutes=5)).isoformat()}}}
    with pytest.raises(ValueError,match='TARGET_CLOCK'):l.outcome(bad,clock=at+timedelta(minutes=6))
    assert l.status()['outcomes']==0

def test_real_mode_unsigned_or_tampered_producer_records_rejected():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from services.trading.bplus.quant.r1.signatures import verify_record,message_bytes
    # New ephemeral QA key, not user credentials; no Collector/live-row counter.
    key=Ed25519PrivateKey.generate();source={'fixture':False,'producer_public_key_hex':key.public_key().public_bytes_raw().hex()};record=bar(0)
    with pytest.raises(ValueError,match='UNSIGNED'):verify_record(source,record)
    signed=record|{'signature_hex':key.sign(message_bytes(record)).hex()};assert verify_record(source,signed)
    with pytest.raises(ValueError,match='INVALID_SOURCE'):verify_record(source,signed|{'close':20001})
    assert verify_record({'fixture':True},record) is False


def test_source_config_credentials_rejected_before_persistence(tmp_path,models):
    with pytest.raises(ValueError,match='NO_CREDENTIALS'):Collector(tmp_path/'secret',models,SOURCE|{'api_key':'SYNTHETIC_DO_NOT_PERSIST'},CAL,now=T)
    assert not (tmp_path/'secret').exists()
    with pytest.raises(ValueError,match='NO_CREDENTIALS'):Collector(tmp_path/'url',models,SOURCE|{'source_url':'https://user:synthetic@example.test/feed'},CAL,now=T)
    assert not (tmp_path/'url').exists()


def test_s0_nq_mnq_pair_rejects_post_decision_receipt_even_if_available_forged():
    from services.trading.bplus.quant.core_ml.nq_import import paired_asof
    at=T+timedelta(minutes=1)
    s=at.isoformat()
    nq=nqrow(s)
    mnq={'instrument':'MNQ_CONTRACT','contract':'MNQZ26','close_time_utc':s,
         'received_at':s,'available_at':s,'close':20000.25}
    assert paired_asof(nq,mnq,s)['order_price_mapping_approved'] is False
    future=(at+timedelta(seconds=3)).isoformat()
    with pytest.raises(ValueError,match='PAIR_RECEIPT_AVAILABILITY_CLOCK_INVALID'):
        paired_asof(nq|{'received_at':future},mnq,s)
    with pytest.raises(ValueError,match='PAIR_RECEIPT_AVAILABILITY_CLOCK_INVALID'):
        paired_asof(nq,mnq|{'received_at':future},s)
    with pytest.raises(ValueError,match='PAIR_RECEIPT_AVAILABILITY_CLOCK_INVALID'):
        paired_asof(nq|{'available_at':(at-timedelta(seconds=1)).isoformat()},mnq,s)


def test_s0_roll_manifest_rejects_duplicate_and_unobserved_contract_changes():
    from services.trading.bplus.quant.r1.sessions import audit_rolls
    now=T+timedelta(minutes=2)
    a=nqrow((T+timedelta(minutes=1)).isoformat())
    b=nqrow(now.isoformat(),underlying_contract='NQH27')
    roll={'policy_id':'QA','source_sha256':'c'*64,
          'rolls':[{'effective_at_utc':now.isoformat(),
                    'from_contract':'NQZ26','to_contract':'NQH27'}]}
    assert len(audit_rolls([a,b],roll)['changes'])==1
    with pytest.raises(ValueError,match='DUPLICATE_ROLL_EFFECTIVE_TIME'):
        audit_rolls([a,b],{**roll,'rolls':roll['rolls']*2})
    with pytest.raises(ValueError,match='UNOBSERVED_ROLL_DECLARATION'):
        audit_rolls([a],roll)
    with pytest.raises(ValueError,match='INVALID_ROLL_CONSTITUENT_PAIR'):
        audit_rolls([a,b],{**roll,'rolls':[roll['rolls'][0]|{'to_contract':'NQZ26'}]})


def test_s0_nq_historical_backfill_never_promotes_close_time_as_live_model_input(tmp_path):
    import csv,hashlib
    from services.trading.bplus.quant.r1.nq_pipeline import run
    rows=[]
    for i in range(15):
        dt=T+timedelta(minutes=i+1)
        rows.append(nqrow(dt.isoformat(),roll_policy_id='QA',
                          received_at=(dt+timedelta(minutes=30)).isoformat(),
                          available_at=(dt+timedelta(minutes=31)).isoformat()))
    path=tmp_path/'historical-nq.csv'
    with path.open('w') as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    m={'provider':'SYNTHETIC_FIXTURE','source_url':'https://example.test',
       'license_reference':'QA','source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
       'roll_policy_id':'QA','adjustment_policy_id':'UNADJUSTED','bar_label':'UTC_CLOSE',
       'source_role':'NQ_CONTINUOUS_ANALYTICAL'}
    cal=copy.deepcopy(CAL)
    cal['sessions'][0]['intervals_utc']=[[T.isoformat(),(T+timedelta(minutes=15)).isoformat()]]
    frames,status=run(path,m,cal,{'source_sha256':'c'*64,'policy_id':'QA','rolls':[]})
    assert status['late_at_close_source_rows']==15
    assert status['online_nq_feature_promotion_approved'] is False
    assert (frames['5m']['pit_usable_at_close']==False).all()
    assert (frames['5m']['research_scope']=='RETROSPECTIVE_NQ_NOT_PIT_APPROVED').all()
    assert not status['execution_permitted']
