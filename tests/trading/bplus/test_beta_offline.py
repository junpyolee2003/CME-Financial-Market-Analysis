"""Offline Beta acceptance. QA approvals here are fictitious fixtures only."""
import copy
from datetime import timedelta
import json
from pathlib import Path
import sqlite3
import threading
import time
from datetime import datetime, timezone
import urllib.request
import pytest

from services.trading.bplus.w3.supervisor import open_runtime, supervise, OfflineLoopbackServer
from services.trading.bplus.w3.shadow import input_gate, run as shadow, read_status
from services.trading.bplus.w3.audit_verify import verify
from services.trading.bplus.w3.storage import Audit
from services.trading.bplus.w2.storage import StorageBlocked
from services.trading.bplus.w2.contracts import make_request
from services.trading.bplus.w1.qa import T, H, qa_registry, qa_event, qa_inputs
from services.trading.bplus.validation import content_hash


def rt(path, *, owner='beta-QA', now=T, initialize=True, registry=None, lease_seconds=7200):
    return open_runtime(path, initialize=initialize, role='SYNTHETIC_QA', owner=owner,
        now=now, registry=[qa_registry()] if registry is None else registry, lease_seconds=lease_seconds)


def cycle(r, now=T, **kwargs):
    f,l,b=qa_inputs(now)
    return r.process(qa_event(now), frames=f,layers=l,bridge=b,**kwargs)


@pytest.mark.parametrize('equity,state', [(94000.,'SOFT_PAUSE'),(90000.,'HARD_LOCKOUT')])
def test_beta_restart_preserves_e0_and_risk_lock(tmp_path,equity,state):
    path=tmp_path/'qa.db';r=rt(path)
    with r.broker.db() as db:r.broker.set(db,'cash',equity)
    r.process(qa_event(kind='TICK'));r.store.checkpoint();r.store.close()
    r=rt(path,owner='B',now=T+timedelta(hours=3),initialize=False)
    assert r.broker.snapshot()['account_risk']['state']==state
    assert cycle(r,T+timedelta(hours=3,minutes=5))['decision']['quantity']==0
    assert r.broker.snapshot()['account_risk']['initial_equity']==100000.
    r.store.close()


def test_beta_unknown_stays_unknown_and_missing_audit_cannot_reset(tmp_path):
    path=tmp_path/'qa.db';r=rt(path);cycle(r,behavior='UNKNOWN');r.store.checkpoint();r.store.close()
    r=rt(path,owner='B',now=T+timedelta(hours=3),initialize=False)
    assert not r.broker.snapshot()['reconciled']
    assert len(r.broker.snapshot()['orders'])==1 and not r.broker.snapshot()['fills']
    cycle(r,T+timedelta(hours=3,minutes=5));assert len(r.broker.snapshot()['orders'])==1
    r.store.checkpoint();r.store.close()
    audit=Path(str(path)+'.audit.jsonl');audit.rename(tmp_path/'immutable.audit')
    digest=content_hash(path.read_bytes().hex())
    with pytest.raises(StorageBlocked,match='ORIGINAL_LEDGER_AND_AUDIT'):
        rt(path,owner='C',now=T+timedelta(minutes=10),initialize=False)
    assert not audit.exists() and digest==content_hash(path.read_bytes().hex())


def test_beta_corrupt_audit_rejected_before_owner_acquisition(tmp_path):
    path=tmp_path/'qa.db';r=rt(path);r.store.checkpoint();r.store.close()
    audit=Path(str(path)+'.audit.jsonl');audit.write_text(audit.read_text()+'{}\n')
    db=sqlite3.connect(path);before=db.execute('SELECT * FROM bplus_lease').fetchall();db.close()
    with pytest.raises((ValueError,KeyError,StorageBlocked)):
        rt(path,owner='bad',now=T+timedelta(hours=3),initialize=False)
    db=sqlite3.connect(path);assert db.execute('SELECT * FROM bplus_lease').fetchall()==before;db.close()


def test_owner_clock_is_sampled_after_audit_preflight(tmp_path,monkeypatch):
    from services.trading.bplus.w3 import supervisor as module
    path=tmp_path/'qa.db';old=rt(path,lease_seconds=1);old.store.checkpoint();old.store.close()
    phases=[];original=module.verify
    def preflight(audit):
        result=original(audit);phases.append('verified');return result
    def clock():
        assert phases==['verified'];phases.append('clock');return T+timedelta(seconds=2)
    monkeypatch.setattr(module,'verify',preflight)
    new=open_runtime(path,role='SYNTHETIC_QA',owner='B',registry=[qa_registry()],
        lease_seconds=1,clock=clock)
    assert phases==['verified','clock'] and new.broker.fence==2
    new.store.close()


@pytest.mark.parametrize('exit_kind', ['STOP','TP'])
def test_beta_rpc_duplicate_restart_protection_and_cplus(tmp_path,exit_kind):
    path=tmp_path/'qa.db';r=rt(path);cycle(r);cycle(r,T+timedelta(minutes=5),fill_limit=1)
    lot=r.broker.snapshot()['position']['lots'][0]
    r.store.checkpoint();r.store.close()
    r=rt(path,owner='B',now=T+timedelta(hours=3),initialize=False)
    server=OfflineLoopbackServer(('127.0.0.1',0),r,capability='x'*64,snapshot_root=tmp_path/'snapshots')
    thread=threading.Thread(target=server.serve_forever);thread.start()
    def post(op,rid,payload):
        value=make_request(op,payload,role=r.role,request_id=rid,manifest_hash=r.manifest_hash)
        req=urllib.request.Request('http://127.0.0.1:'+str(server.server_address[1])+'/w2/v1',
            data=json.dumps(value).encode(),headers={'Content-Type':'application/json','X-W2-Local-Capability':'x'*64})
        with urllib.request.urlopen(req,timeout=5) as response:return json.load(response)
    try:
        assert post('STATUS','status',{})['execution_permitted'] is False
        e=qa_event(T+timedelta(hours=3,seconds=1),kind='TICK',identity='exit',
            price=lot['stop_price']-1 if exit_kind=='STOP' else lot['target_price']+1)
        first=post('PROCESS','exit',{'event':e});assert post('PROCESS','exit',{'event':e})==first
        snap=r.broker.snapshot();assert snap['position'] is None and snap['cplus_required_after']
        assert len([f for f in snap['fills'] if f['kind']=='EXIT'])==1
        assert post('KILL','halt',{'at_utc':e['decision_time_utc']})['payload']['halted']
        assert post('SNAPSHOT','snap',{})['execution_permitted'] is False
    finally:server.shutdown();server.server_close();thread.join(5);r.store.checkpoint();r.store.close()
    audit=verify(Path(str(path)+'.audit.jsonl'));assert not audit['unclosed_transactions']


def test_beta_stale_owner_file_disappearance_and_no_initialization(tmp_path):
    path=tmp_path/'qa.db';old=rt(path)
    new=rt(path,owner='B',now=T+timedelta(hours=3),initialize=False)
    with pytest.raises(RuntimeError,match='STALE_EXECUTION_FENCE'):old.heartbeat(T+timedelta(hours=3,seconds=1))
    old.store.close();path.rename(tmp_path/'preserved.db')
    with pytest.raises(StorageBlocked):new.process(qa_event(T+timedelta(hours=3,seconds=1)))
    assert not path.exists()
    new.store.close()
    with pytest.raises(StorageBlocked):rt(path,initialize=True)


def test_owner_handoff_and_stale_rejection_cannot_fork_shared_audit(tmp_path):
    path=tmp_path/'qa.db';old=rt(path,lease_seconds=1)
    new=rt(path,owner='B',now=T+timedelta(seconds=2),initialize=False)
    with pytest.raises(RuntimeError,match='STALE_EXECUTION_FENCE'):
        old.heartbeat(T+timedelta(seconds=3))
    old.store.close();new.store.checkpoint();new.store.close()
    result=verify(Path(str(path)+'.audit.jsonl'))
    assert not result['unclosed_transactions'] and result['records']>10


def test_interleaved_audit_writers_preserve_one_chain_and_reject_replacement(tmp_path):
    path=tmp_path/'audit.jsonl';a=Audit(path);b=Audit(path)
    for i in range(10):a.record('QA_A',ordinal=i);b.record('QA_B',ordinal=i)
    a.close();b.close();assert verify(path)['records']==20
    a=Audit(path);path.rename(tmp_path/'preserved.audit');path.write_text('')
    with pytest.raises(StorageBlocked,match='AUDIT_REPLACED'):a.record('forbidden')
    a.close();assert path.read_text()==''


def test_finite_supervisor_stop_status_close_and_restart(tmp_path):
    path=tmp_path/'retrospective.db';status=tmp_path/'status.json';stop=tmp_path/'stop'
    stop.touch()
    r=supervise(path,owner='A',seconds=.1,status_path=status,stop_path=stop,
        initialize=True,source_hash=H,model_policy_hash=H,lease_seconds=.1,heartbeat_seconds=.01)
    assert r['reason']=='OPERATOR_STOP' and json.loads(status.read_text())['state']=='STOPPED'
    assert status.stat().st_mode&0o777==0o600
    with pytest.raises(StorageBlocked):supervise(path,owner='B',seconds=.1,status_path=status,
        initialize=True,source_hash=H,model_policy_hash=H)
    assert json.loads(status.read_text())['state']=='BLOCKED_REVIEW_REQUIRED'


def test_actual_finite_supervisor_loopback_all_operations_and_stop(tmp_path):
    path=tmp_path/'retrospective.db';status=tmp_path/'status.json';stop=tmp_path/'stop'
    capability=tmp_path/'cap';capability.write_text('x'*64);capability.chmod(0o600)
    result=[];errors=[]
    def owner():
        try:result.append(supervise(path,owner='finite-RPC',seconds=5,status_path=status,
            initialize=True,source_hash=H,model_policy_hash=H,serve_port=0,
            capability_file=capability,snapshot_root=tmp_path/'snaps',stop_path=stop))
        except BaseException as exc:errors.append(exc)
    thread=threading.Thread(target=owner);thread.start();deadline=time.monotonic()+5
    while time.monotonic()<deadline:
        try:
            observed=json.loads(status.read_text())
            if observed['state']=='ACTIVE':break
        except (FileNotFoundError,json.JSONDecodeError):pass
        time.sleep(.01)
    else:raise AssertionError(errors)
    def post(op,rid,payload):
        value=make_request(op,payload,role='RETROSPECTIVE',request_id=rid,
            manifest_hash=observed['manifest_hash'])
        req=urllib.request.Request('http://127.0.0.1:'+str(observed['rpc_port'])+'/w2/v1',
            data=json.dumps(value).encode(),headers={'Content-Type':'application/json','X-W2-Local-Capability':'x'*64})
        with urllib.request.urlopen(req,timeout=5) as response:return json.load(response)
    try:
        assert not post('STATUS','status',{})['execution_permitted']
        now=datetime.now(timezone.utc);event=qa_event(now,kind='HEARTBEAT',identity='heartbeat',role='RETROSPECTIVE')
        a=post('PROCESS','heartbeat',{'event':event})
        assert a==post('PROCESS','heartbeat',{'event':event})
        assert post('KILL','halt',{'at_utc':datetime.now(timezone.utc).isoformat()})['payload']['halted']
        assert post('SNAPSHOT','backup',{})['payload']['scope']=='OFFLINE_QA_RESTORE_ONLY'
    finally:stop.touch();thread.join(8)
    assert not thread.is_alive() and not errors and result[0]['reason']=='OPERATOR_STOP'
    assert json.loads(status.read_text())['state']=='STOPPED'
    assert not verify(Path(str(path)+'.audit.jsonl'))['unclosed_transactions']


def valid_inputs():
    return {name:dict(observed_at_utc=T.isoformat(),published_at_utc=T.isoformat(),
        received_at_utc=T.isoformat(),available_at_utc=T.isoformat(),pit_verified=True,
        source_id='EXPLICIT_SYNTHETIC_QA',source_hash=H,version='QA',event_id='event-QA',
        instrument_role='VERIFIED_NQ_CONTINUOUS_ANALYSIS_ONLY') for name in ('macro','nq','news','events')}


@pytest.mark.parametrize('name', ['macro','nq','news','events'])
@pytest.mark.parametrize('fault', ['missing','late','stale','pit','restored_receipt'])
def test_input_contract_missing_late_stale_and_restore_never_pass(name,fault):
    values=valid_inputs()
    if fault=='missing':values.pop(name)
    elif fault=='late':values[name]['available_at_utc']=(T+timedelta(seconds=1)).isoformat()
    elif fault=='stale':values[name]['observed_at_utc']=(T-timedelta(hours=1)).isoformat()
    elif fault=='pit':values[name]['pit_verified']=False
    else:
        values[name]['restored_at_utc']=values[name].pop('received_at_utc')
    result=input_gate(values,T.isoformat())
    assert any(b.startswith(name.upper()) for b in result['blockers'])
    assert result['strategy']=='NO_TRADE' and result['quantity']==0 and not result['execution_permitted']


def test_even_complete_synthetic_inputs_cannot_approve_or_unlock():
    result=input_gate(valid_inputs(),T.isoformat())
    assert 'G_INT3_BLOCKED' in result['blockers'] and 'MODEL_NOT_APPROVED' in result['blockers']
    assert result==input_gate(valid_inputs(),T.isoformat())


def test_shadow_bounded_lifecycle_missing_news_and_deterministic_decisions(tmp_path,monkeypatch):
    from services.trading.bplus.w3 import shadow as module
    def simulated(study,archive,out,**kwargs):
        for i in range(kwargs['limit']):
            kwargs['on_progress']({'phase':'BEFORE_EVENT','completed':i})
            kwargs['on_progress']({'phase':'AFTER_EVENT','completed':i+1,
                'decision_time_utc':T.isoformat(),'decision':{'side':'FLAT','quantity':0,
                'decision_id':str(i),'blockers':['MODEL_NOT_APPROVED']},
                'forecast_set_hash':H,'candidate_hash':H})
        return {'report_hash':H,'replay':{'source':{}},'restore_integrity':{'integrity_check':['ok']}}
    monkeypatch.setattr(module,'replay',simulated)
    a=shadow('SYNTHETIC_STUDY','SYNTHETIC_ARCHIVE',tmp_path/'one',max_events=2)
    b=shadow('SYNTHETIC_STUDY','SYNTHETIC_ARCHIVE',tmp_path/'two',max_events=2)
    assert a['completed']==2 and a['core_lineage_hash']==b['core_lineage_hash']
    # A cached/late ACTIVE heartbeat cannot override a completed immutable proof.
    (tmp_path/'one'/'status.json').write_text(json.dumps({'state':'ACTIVE'}))
    assert read_status(tmp_path/'one')==a
    assert read_status(tmp_path/'two')==b
    assert 'NEWS_UNAVAILABLE' in a['gate']['blockers']
    with pytest.raises(ValueError):shadow('x','x',tmp_path/'one')
    stop=tmp_path/'stop';stop.touch()
    stopped=shadow('x','x',tmp_path/'stopped',stop_path=stop)
    assert stopped['state']=='STOPPED_BY_OPERATOR_OR_DEADLINE' and stopped['completed']==0


def test_health_rejects_old_heartbeat_and_tampered_terminal(tmp_path):
    (tmp_path/'status.json').write_text(json.dumps(dict(state='ACTIVE',observed_at_utc=T.isoformat())))
    # Guaranteed old relative to this explicitly supplied fixture, no sleep.
    from services.trading.bplus.w3 import shadow as module
    class Clock:
        @staticmethod
        def now(tz):return T+timedelta(seconds=11)
    original=module.datetime;module.datetime=Clock
    try:assert read_status(tmp_path)['state']=='BLOCKED_STALE_OBSERVABILITY'
    finally:module.datetime=original
    (tmp_path/'terminal_receipt.json').write_text(json.dumps({'receipt_hash':'forged'}))
    with pytest.raises(ValueError,match='RECEIPT_HASH'):read_status(tmp_path)


@pytest.mark.parametrize('limit', [0,-1,2326,True])
def test_shadow_limits_never_unbounded(tmp_path,limit):
    with pytest.raises(ValueError):shadow('x','x',tmp_path/'never',max_events=limit)
    assert not (tmp_path/'never').exists()


def test_beta_gate_does_not_echo_news_text_or_provider_credentials():
    vals=valid_inputs()
    vals['news']['api_token']='PRIVATE_TEST_TOKEN_DO_NOT_LOG'
    vals['news']['body']='PRIVATE_TEST_ARTICLE_BODY'
    res=input_gate(vals,T.isoformat())
    assert 'NEWS_UNKNOWN_INPUT_FIELDS' in res['blockers']
    rendered=json.dumps(res,sort_keys=True)
    assert 'PRIVATE_TEST_TOKEN_DO_NOT_LOG' not in rendered
    assert 'PRIVATE_TEST_ARTICLE_BODY' not in rendered
    assert 'input_provenance' in res and 'inputs' not in res
    assert res['execution_permitted'] is False and res['quantity']==0


def test_beta_gate_only_reports_bounded_provenance():
    vals=valid_inputs()
    vals['nq']['source_id']='A'*300
    res=input_gate(vals,T.isoformat())
    assert 'source_id' not in res['input_provenance']['nq']
    assert res['strategy']=='NO_TRADE'


def test_beta_gate_unknown_top_level_component_name_is_never_logged():
    vals=valid_inputs()
    bad='SECRET_HEX_TEST_KEY_NOT_A_COMPONENT'
    vals[bad]={'token':'PRIVATE_SECRET_TEST_BLOB'}
    res=input_gate(vals,T.isoformat())
    assert 'UNKNOWN_INPUT_COMPONENT' in res['blockers']
    assert bad not in json.dumps(res)
    assert 'PRIVATE_SECRET_TEST_BLOB' not in json.dumps(res)
    assert set(res['input_components'])=={'macro','nq','news','events'}
    assert res['execution_permitted'] is False and res['quantity']==0
