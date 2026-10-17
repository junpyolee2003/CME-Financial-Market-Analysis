import copy
import gzip
import hashlib
import json
import stat
import zipfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pytest

from services.trading.bplus.validation import content_hash
from services.trading.bplus.w1.contracts import validate_envelope
from services.trading.bplus.w1.data import (retrospective_snapshot, market_event_from_bar,
    MarketEventAdapter, signed_forward_event, bridge_cells, iter_archive_rows)
from services.trading.bplus.w1.package import load_r1_package

H='a'*64
T='2026-10-17T12:00:00+00:00'


def features():
    p={'version':'bplus.r1.cfa.v1','scope':'EXPLORATORY_RETROSPECTIVE',
       'decision_time_utc':T,'values':{'5m.return1':.001,'news.relevance':None},
       'missing_mask':{'5m.return1':False,'news.relevance':True},
       'provenance':{'5m.return1':{'source':'MNQ_ARCHIVE','source_hash':H,'contract':'MNQZ26',
           'observation_time':T,'available_at':T,'published_at':None,
           'received_at':'2026-10-18T00:00:00+00:00',
           'role':'RETROSPECTIVE_NOT_PIT_VERIFIED','availability_basis':'BACKFILL_CLOSE_TIME_HYPOTHESIS_NOT_HISTORICAL_RECEIPT'}},
       'all_requested_features_pit_verified':False,'execution_permitted':False}
    p['feature_vector_hash']=content_hash(p)
    return {'contract':'MNQZ26','decision_time_utc':T,'features':p,'labels':{'5':{'return':99}}}


def bar(at=T,contract='MNQZ26',**updates):
    result=dict(contract=contract,bar_close_time_utc=at,complete=True,interval_minutes=1,
                open=20000,high=20001,low=19999,close=20000.25,volume=4,session_date='2026-10-17')
    result.update(updates)
    return result


def make_zip(tmp_path,items,*,entries=None,extra_info=None):
    entries=entries if entries is not None else [{'path':n,'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()} for n,b in items.items()]
    manifest=json.dumps({'version':'r1.package.entries.v1','entries':entries}).encode()
    archive=tmp_path/'package.zip'
    with zipfile.ZipFile(archive,'w') as z:
        for n,b in items.items():
            if extra_info and n in extra_info:z.writestr(extra_info[n],b)
            else:z.writestr(n,b)
        z.writestr('package_manifest.json',manifest)
    return archive,hashlib.sha256(archive.read_bytes()).hexdigest(),len(items)+1


def test_retrospective_feature_original_payload_hash_and_labels_isolation():
    row=features();original=copy.deepcopy(row)
    value=retrospective_snapshot(row,H)
    assert value['payload']==original['features'] and row==original
    assert value['payload']['feature_vector_hash']==original['features']['feature_vector_hash']
    assert value['received_at_utc'] is value['available_at_utc'] is None
    assert value['payload']['provenance']['5m.return1']['received_at']>'2026-10-17'
    assert value['identity']['historical_receipt_verified'] is False
    assert 'labels' not in value['payload']
    validate_envelope(value,kind='FeatureSnapshot',role='RETROSPECTIVE')


@pytest.mark.parametrize('field,value', [('available_at','2026-10-18T00:00:00+00:00'),('published_at','2026-10-18T00:00:00+00:00'),('observation_time','2026-10-18T00:00:00+00:00'),('contract','MNQH27'),('role','SYNTHETIC_QA_ONLY')])
def test_retrospective_future_or_wrong_lineage_rejected(field,value):
    row=features();row['features']['provenance']['5m.return1'][field]=value
    row['features']['feature_vector_hash']=content_hash({k:v for k,v in row['features'].items() if k!='feature_vector_hash'})
    with pytest.raises(ValueError):retrospective_snapshot(row,H)


def test_retrospective_hash_corruption_rejected():
    row=features();row['features']['values']['5m.return1']=2
    with pytest.raises(ValueError,match='HASH'):retrospective_snapshot(row,H)


@pytest.mark.parametrize('role',['SEALED_FORWARD','SYNTHETIC_QA'])
def test_foreign_role_cannot_enter_archive_features(role):
    row=features();row['dataset_role']=role
    with pytest.raises(ValueError,match='ROLE'):retrospective_snapshot(row,H)


def test_archive_bar_receipt_unknown_and_runtime_contract():
    value=market_event_from_bar(bar(received_at='2026-10-18T00:00:00+00:00'),'RETROSPECTIVE',H)
    assert value['received_at_utc'] is None and value['available_at_utc'] is None
    p=value['payload'];assert p['event_type']==p['kind']=='BAR' and p['completed'] is True
    assert p['archive_received_at']=='2026-10-18T00:00:00+00:00'
    assert p['interval']=='1m' and p['revision']==0


@pytest.mark.parametrize('changes',[{'contract':'NQZ26'},{'complete':False},{'high':19998},{'close':20000.1},{'volume':1.5},{'volume':-1},{'open':True},{'close':float('nan')},{'bar_close_time_utc':'2026-10-17T12:00:01+00:00'}])
def test_bad_actual_bar_rejected(changes):
    with pytest.raises(ValueError):market_event_from_bar(bar(**changes),'RETROSPECTIVE',H)


def test_csv_completed_5m_adapter():
    b=bar();b.pop('complete');b.pop('interval_minutes');b['input_bars']='5'
    value=market_event_from_bar(b,'RETROSPECTIVE',H,interval_minutes=5)
    assert value['payload']['interval_minutes']==5
    b['bar_close_time_utc']='2026-10-17T12:01:00+00:00'
    with pytest.raises(ValueError,match='GRID'):market_event_from_bar(b,'RETROSPECTIVE',H,interval_minutes=5)


def test_forward_cannot_be_claimed_by_archive_adapter():
    with pytest.raises(ValueError,match='AUTHENTICATED'):market_event_from_bar(bar(),'SEALED_FORWARD',H)


def test_dedup_correction_gap_session_roll_and_restart(tmp_path):
    state=tmp_path/'retrospective'/'state.json'
    adapter=MarketEventAdapter('RETROSPECTIVE','ARCHIVE',H,state_path=state)
    assert adapter.push(bar())['status']=='ACCEPTED'
    again=MarketEventAdapter('RETROSPECTIVE','ARCHIVE',H,state_path=state)
    assert again.push(bar())['status']=='DUPLICATE'
    correction=again.push(bar(close=20000.5))
    assert correction['status']=='QUARANTINED_CORRECTION' and correction['tainted_segments']==[0]
    missing=again.push(bar('2026-10-17T12:02:00+00:00'))
    assert missing['segment_id']==1 and 'MISSING_OR_INTERVAL_BOUNDARY' in missing['boundaries']
    session=again.push(bar('2026-10-17T12:03:00+00:00',session_date='2026-10-18'))
    assert session['segment_id']==2 and 'SESSION_BOUNDARY' in session['boundaries']
    roll=again.push(bar('2026-10-17T12:04:00+00:00',contract='MNQH27',session_date='2026-10-18'))
    assert roll['segment_id']==3 and 'CONTRACT_ROLL' in roll['boundaries']
    assert again.push(bar('2026-10-17T12:01:00+00:00'))['status']=='QUARANTINED_TIME_REGRESSION'
    assert all(not x for x in [missing['forward_countable'],session['forward_countable'],roll['forward_countable']])
    with pytest.raises(ValueError,match='ROLE_OR_SOURCE'):MarketEventAdapter('SEALED_FORWARD','ARCHIVE',H,state_path=state)


def test_state_corruption_and_event_source_mismatch(tmp_path):
    p=tmp_path/'state.json';adapter=MarketEventAdapter('RETROSPECTIVE','ARCHIVE',H,state_path=p)
    adapter.push(bar());d=json.loads(p.read_text());d['segment']=999;p.write_text(json.dumps(d))
    with pytest.raises(ValueError,match='STATE_HASH'):MarketEventAdapter('RETROSPECTIVE','ARCHIVE',H,state_path=p)
    other=market_event_from_bar(bar(),'RETROSPECTIVE',H,source_id='OTHER')
    with pytest.raises(ValueError,match='SOURCE_MISMATCH'):adapter.push_event(other)


def test_archive_iterator_cannot_be_forward_or_unordered(tmp_path):
    path=tmp_path/'rows.jsonl.gz'
    with gzip.open(path,'wt') as f:
        for row in [features(),features()]:f.write(json.dumps(row)+'\n')
    with pytest.raises(ValueError,match='CHRONOLOGY'):list(iter_archive_rows(path))
    with pytest.raises(ValueError,match='NOT_FORWARD'):list(iter_archive_rows(path,expected_role='SEALED_FORWARD'))


def test_empty_news_missing_not_neutral_and_no_probability():
    snap,audit=bridge_cells([],decision_time_utc=T,names=['news.relevance'])
    assert snap['values']['news.relevance'] is None and snap['missing_mask']['news.relevance']
    assert not audit['score_is_probability'] and not audit['events']


def test_package_verify_extract_no_execution(tmp_path):
    path,digest,n=make_zip(tmp_path,{'study/model.json':b'{"scope":"EXPLORATORY_RETROSPECTIVE","execution_permitted":false}','study/native/model.txt':b'tree\n'})
    receipt=load_r1_package(path,tmp_path/'out',expected_sha256=digest,expected_files=n)
    assert receipt['files']==3 and receipt['role']=='SYNTHETIC_QA' and not receipt['is_canonical_r1']
    assert not receipt['source_code_executed'] and (tmp_path/'out/study/model.json').exists()
    with pytest.raises(ValueError,match='NEW_ISOLATED'):load_r1_package(path,tmp_path/'out',expected_sha256=digest,expected_files=n)


@pytest.mark.parametrize('name',['../escape.json','/abs.json','C:/drive.json','sub/../x.json','sub\\escape.json','run.py','model.pkl','.env','credentials/x.json'])
def test_package_unsafe_paths_and_code_types_rejected(tmp_path,name):
    path,digest,n=make_zip(tmp_path,{name:b'{}'})
    with pytest.raises(ValueError):load_r1_package(path,tmp_path/'out',expected_sha256=digest,expected_files=n)
    assert not (tmp_path/'out').exists()


def test_package_symlink_rejected(tmp_path):
    info=zipfile.ZipInfo('link.json');info.create_system=3;info.external_attr=(stat.S_IFLNK|0o777)<<16
    path,digest,n=make_zip(tmp_path,{'link.json':b'{}'},extra_info={'link.json':info})
    with pytest.raises(ValueError,match='LINK'):load_r1_package(path,tmp_path/'out',expected_sha256=digest,expected_files=n)


@pytest.mark.parametrize('body',[b'{"api_key":"synthetic-do-not-save"}',b'{"nested":[{"client_secret":"fixture"}]}',b'{"text":"-----BEGIN PRIVATE KEY-----"}'])
def test_package_credentials_rejected_before_output(tmp_path,body):
    path,digest,n=make_zip(tmp_path,{'study/data.json':body})
    with pytest.raises(ValueError,match='CREDENTIAL|PRIVATE_KEY'):load_r1_package(path,tmp_path/'out',expected_sha256=digest,expected_files=n)
    assert not (tmp_path/'out').exists()


def test_package_hash_entry_and_count_rejected(tmp_path):
    path,digest,n=make_zip(tmp_path,{'data.json':b'{}'},entries=[{'path':'data.json','bytes':2,'sha256':'0'*64}])
    with pytest.raises(ValueError,match='ZIP_SHA'):load_r1_package(path,tmp_path/'a',expected_sha256='0'*64,expected_files=n)
    with pytest.raises(ValueError,match='COUNT'):load_r1_package(path,tmp_path/'b',expected_sha256=digest,expected_files=n+1)
    with pytest.raises(ValueError,match='ENTRY_HASH'):load_r1_package(path,tmp_path/'c',expected_sha256=digest,expected_files=n)


def test_package_manifest_set_and_duplicate_paths_rejected(tmp_path):
    path,digest,n=make_zip(tmp_path,{'data.json':b'{}'},entries=[])
    with pytest.raises(ValueError,match='ENTRY_SET'):load_r1_package(path,tmp_path/'out',expected_sha256=digest,expected_files=n)
    with zipfile.ZipFile(path,'a') as z:z.writestr('data.json',b'{}')
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError,match='DUPLICATE'):load_r1_package(path,tmp_path/'out',expected_sha256=digest,expected_files=n+1)


def signing_fixture():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    from services.trading.bplus.quant.r1.signatures import message_bytes
    key=Ed25519PrivateKey.generate()
    public=key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex()
    source={'source_id':'SYNTHETIC_PROTOCOL_QA','source_url':'https://example.test/market-only',
            'license_reference':'SYNTHETIC_QA_NO_RIGHTS_CLAIM','evidence_sha256':H,
            'fixture':False,'rights_reviewed':True,'max_lag_seconds':30,'producer_public_key_hex':public}
    original=bar();original.update(source_id=source['source_id'],revision=0,provider_published_at=T)
    original.pop('session_date')
    original['signature_hex']=key.sign(message_bytes(original)).hex()
    measured=original|{'received_at':'2026-10-17T12:00:02+00:00',
        'first_seen_at':'2026-10-17T12:00:02+00:00','producer_signature_verified':True,
        'session_date':'2026-10-17','segment_id':0}
    return source,original,measured


def test_signed_measured_protocol_adapter_and_tamper():
    source,original,record=signing_fixture()
    # Entirely synthetic protocol fixture, isolated tmp state; no real source.
    value=signed_forward_event(record,original,source,H,decision_time_utc='2026-10-17T12:00:03+00:00')
    assert value['role']=='SEALED_FORWARD' and not value['payload']['provider_verified']
    assert value['payload']['producer_signature_verified'] and value['received_at_utc']==record['received_at']
    with pytest.raises(ValueError,match='SIGNATURE'):
        signed_forward_event(record,original|{'close':20000.5},source,H,decision_time_utc='2026-10-17T12:00:03+00:00')
    with pytest.raises(ValueError,match='BINDING'):
        signed_forward_event(record|{'close':20000.5},original,source,H,decision_time_utc='2026-10-17T12:00:03+00:00')


@pytest.mark.parametrize('change,reason',[
    ({'received_at':None},'MEASURED'),({'producer_signature_verified':False},'AUTHENTICATION'),
    ({'first_seen_at':'2026-10-17T12:00:04+00:00'},'MEASURED'),
    ({'received_at':'2026-10-17T12:01:00+00:00','first_seen_at':'2026-10-17T12:01:00+00:00'},'HISTORICAL_OR_LATE'),
    ({'segment_id':None},'SESSION')])
def test_forward_adapter_rejects_unmeasured_late_or_untrusted(change,reason):
    source,original,record=signing_fixture()
    with pytest.raises(ValueError,match=reason):
        signed_forward_event(record|change,original,source,H,decision_time_utc='2026-10-17T12:01:03+00:00')


def test_forward_source_must_be_authorized_data_only():
    source,original,record=signing_fixture()
    for update in ({'fixture':True},{'rights_reviewed':False},{'source_url':'https://openapi.ls-sec.co.kr/account'}):
        with pytest.raises(ValueError):signed_forward_event(record,original,source|update,H,decision_time_utc='2026-10-17T12:00:03+00:00')


def frozen_minimal_models():
    result={}
    for h in (5,15,60):
        b={'version':'SYNTHETIC_QA_ONLY','horizon_minutes':h,'feature_version':'bplus.retrospective.v1',
           'scope':'EXPLORATORY_RETROSPECTIVE','release_status':'RESEARCH','execution_permitted':False,
           'transform':{},'config':{'commission_side_usd':1,'slippage_ticks_side':1}}
        b['model_hash']=content_hash(b);result[str(h)]=b
    return result


def test_fixture_collector_bridge_restart_dedup_never_real_count(tmp_path):
    from services.trading.bplus.quant.r1.collector import Collector
    from services.trading.bplus.w1.data import ForwardEventBridge
    start=datetime.fromisoformat(T)-timedelta(minutes=1)
    source={'source_id':'SYNTHETIC_QA','source_url':'https://example.test/market-only',
            'license_reference':'FIXTURE_NOT_LICENSE','evidence_sha256':H,'fixture':True,'rights_reviewed':True}
    calendar={'timezone':'America/Chicago','source_url':'https://example.test/calendar','source_sha256':H,
              'sessions':[{'session_date':'2026-10-17','week_id':'QA','intervals_utc':[[start.isoformat(),(start+timedelta(hours=1)).isoformat()]]}]}
    c=Collector(tmp_path/'capture',frozen_minimal_models(),source,calendar,now=start)
    bridge=ForwardEventBridge(c,state_path=tmp_path/'qa'/'adapter.json')
    record=bar();record.pop('session_date');record['source_id']='SYNTHETIC_QA'
    now=datetime.fromisoformat(T)+timedelta(seconds=2)
    first=bridge.observe(record,now=now)
    assert first['event']['role']=='SYNTHETIC_QA' and not first['forward_countable']
    second=bridge.observe(record,now=now+timedelta(seconds=1))
    assert second['status']=='DUPLICATE' and second['event'] is None
    assert bridge.status()['forward_live_received_rows']==0
    assert bridge.status()['forward_predictions_preregistered']==bridge.status()['matured_future_outcomes']==0
    with pytest.raises(ValueError,match='FIXTURE'):bridge.outcomes(now=now)
    c.stop(now=now+timedelta(seconds=2))
    c2=Collector(tmp_path/'capture',frozen_minimal_models(),source,calendar,now=now+timedelta(seconds=3))
    recovered=ForwardEventBridge(c2,state_path=tmp_path/'qa'/'adapter.json')
    assert recovered.observe(record,now=now+timedelta(seconds=4))['status']=='DUPLICATE'
    # Crash window: Collector persisted original but outbound checkpoint absent.
    retry=ForwardEventBridge(c2,state_path=tmp_path/'qa'/'fresh-adapter.json')
    assert retry.observe(record,now=now+timedelta(seconds=5))['status']=='ACCEPTED'
    assert not retry.status()['forward_live_received_rows']
    c2.stop(now=now+timedelta(seconds=6))


def test_existing_source_segment_boundary_preserved():
    adapter=MarketEventAdapter('RETROSPECTIVE','ARCHIVE',H)
    adapter.push(bar(segment_id=7))
    value=adapter.push(bar('2026-10-17T12:01:00+00:00',segment_id=8))
    assert value['segment_id']==1 and 'SOURCE_SEGMENT_BOUNDARY' in value['boundaries']
    assert value['event']['payload']['source_segment_id']==8


def test_event_path_cannot_bypass_structure_or_timestamp_binding():
    from services.trading.bplus.w1.contracts import envelope
    adapter=MarketEventAdapter('RETROSPECTIVE','ARCHIVE',H)
    p=market_event_from_bar(bar(),'RETROSPECTIVE',H,source_id='ARCHIVE')['payload']
    for change in ({'close':float('inf')},{'close':20000.1},{'completed':False,'complete':False},{'bar_close_time_utc':'2026-10-17T11:59:00+00:00'}):
        with pytest.raises((ValueError,TypeError)):
            value=envelope('MarketEvent',p|change,role='RETROSPECTIVE',contract='MNQZ26',source_id='ARCHIVE',source_hash=H,decision_time_utc=T,event_time_utc=T)
            adapter.push_event(value)


def test_utc_alias_dedup_event_path():
    from services.trading.bplus.w1.contracts import envelope
    adapter=MarketEventAdapter('RETROSPECTIVE','ARCHIVE',H)
    value=market_event_from_bar(bar(),'RETROSPECTIVE',H,source_id='ARCHIVE')
    assert adapter.push_event(value)['status']=='ACCEPTED'
    alias=envelope('MarketEvent',value['payload'],role='RETROSPECTIVE',contract='MNQZ26',source_id='ARCHIVE',source_hash=H,decision_time_utc=T,event_time_utc=T.replace('+00:00','Z'))
    assert adapter.push_event(alias)['status']=='DUPLICATE'


def test_incomplete_bar_not_saved_by_full_input_count():
    with pytest.raises(ValueError,match='COMPLETED_BAR'):
        market_event_from_bar(bar(complete=False,input_bars=1),'RETROSPECTIVE',H)
