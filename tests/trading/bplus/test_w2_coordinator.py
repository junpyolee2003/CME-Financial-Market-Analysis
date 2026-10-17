"""Offline local-process HA and loopback hybrid tests, synthetic prices only."""
from datetime import datetime,timedelta,timezone
import json
import multiprocessing as mp
import os
from pathlib import Path
import signal
import sqlite3
import threading
import time
import urllib.error
import urllib.request
import pytest
from services.trading.bplus.w2.coordinator import ManagedRuntime
from services.trading.bplus.w2.storage import StorageBlocked
from services.trading.bplus.w2.supervisor import supervise,deployment_preflight
from services.trading.bplus.w2.server import LoopbackServer,context_to_wire
from services.trading.bplus.w2.contracts import make_request
from services.trading.bplus.w1.qa import T,H,qa_event,qa_inputs,qa_registry
from services.trading.bplus.w1.contracts import envelope
from services.trading.bplus.broker import BPlusFakeBroker


def runtime(tmp_path,*,now=T,owner='QA-A',initialize=True,lease_seconds=3600,**kw):
    return ManagedRuntime(tmp_path/'Q.sqlite3',role='SYNTHETIC_QA',owner=owner,now=now,
        registry=[qa_registry()],initialize=initialize,lease_seconds=lease_seconds,**kw)


def cycle(r,t=T,**kw):
    frames,layers,bridge=qa_inputs(t)
    return r.process(qa_event(t),frames=frames,layers=layers,bridge=bridge,**kw)


def race_worker(path,barrier,queue,owner):
    barrier.wait(10)
    try:
        r=ManagedRuntime(path,role='SYNTHETIC_QA',owner=owner,now=T+timedelta(seconds=2),
            registry=[qa_registry()],initialize=False,lease_seconds=30)
        queue.put({'owner':owner,'acquired':True,'fence':r.broker.fence})
    except RuntimeError as exc:queue.put({'owner':owner,'acquired':False,'error':str(exc)})


HA_TEST_LEASE_SECONDS=5.


def supervise_worker(path,status,owner):
    supervise(path,owner=owner,role='SYNTHETIC_QA',registry=[qa_registry()],
        seconds=30,lease_seconds=HA_TEST_LEASE_SECONDS,heartbeat_seconds=.1,status_path=status)


def wait_state(path,state,timeout=8):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        try:
            data=json.loads(Path(path).read_text())
            if data['state']==state:return data
        except (OSError,json.JSONDecodeError):pass
        time.sleep(.03)
    raise AssertionError('PROCESS_STATE_TIMEOUT:'+state)


def test_missing_ledger_never_auto_initializes(tmp_path):
    with pytest.raises(StorageBlocked,match='MISSING'):runtime(tmp_path,initialize=False)
    assert not (tmp_path/'Q.sqlite3').exists()


def test_managed_runtime_exact_existing_fake_engine_and_wal(tmp_path):
    r=runtime(tmp_path);result=cycle(r)
    assert type(r.broker) is BPlusFakeBroker
    assert result['decision']['quantity']>1 and result['execution_permitted'] is False
    assert r.store.integrity()['journal_mode']=='wal'
    assert r.w2_status()['cloud_state']=='CLOUD_HOSTING_PENDING_COUPON'


def test_two_process_owner_race_one_winner_monotonic_fence(tmp_path):
    old=runtime(tmp_path,lease_seconds=1)
    ctx=mp.get_context('spawn');barrier=ctx.Barrier(2);queue=ctx.Queue()
    workers=[ctx.Process(target=race_worker,args=(str(old.path),barrier,queue,owner)) for owner in ('A','B')]
    for p in workers:p.start()
    results=[queue.get(timeout=15) for _ in workers]
    for p in workers:p.join(10);assert p.exitcode==0
    assert sum(r['acquired'] for r in results)==1
    assert next(r for r in results if r['acquired'])['fence']==2
    assert 'EXECUTION_OWNER_ALREADY_ACTIVE' in next(r for r in results if not r['acquired'])['error']
    with pytest.raises(RuntimeError,match='STALE_EXECUTION_FENCE'):old.heartbeat(T+timedelta(seconds=3))


def test_heartbeat_renews_and_expired_owner_cannot_callback(tmp_path):
    a=runtime(tmp_path,lease_seconds=3)
    a.heartbeat(T+timedelta(seconds=2))
    with pytest.raises(RuntimeError,match='ALREADY_ACTIVE'):runtime(tmp_path,initialize=False,owner='B',now=T+timedelta(seconds=4),lease_seconds=3)
    b=runtime(tmp_path,initialize=False,owner='B',now=T+timedelta(seconds=6),lease_seconds=3)
    assert b.broker.fence==2
    with pytest.raises(RuntimeError,match='STALE_EXECUTION_FENCE'):a.process(qa_event(T+timedelta(seconds=6),kind='HEARTBEAT'))


def test_active_sigkill_standby_takeover_and_restart_blocks(tmp_path):
    now=datetime.now(timezone.utc)-timedelta(seconds=3)
    r=runtime(tmp_path,now=now,lease_seconds=.2)
    ctx=mp.get_context('spawn')
    active=ctx.Process(target=supervise_worker,args=(str(r.path),str(tmp_path/'A.json'),'A'))
    standby=ctx.Process(target=supervise_worker,args=(str(r.path),str(tmp_path/'B.json'),'B'))
    try:
        active.start();a=wait_state(tmp_path/'A.json','ACTIVE')
        standby.start();wait_state(tmp_path/'B.json','STANDBY')
        os.kill(active.pid,signal.SIGKILL);active.join(5);assert active.exitcode==-signal.SIGKILL
        b=wait_state(tmp_path/'B.json','ACTIVE');assert b['fence']>a['fence']
        # This is a SIGKILL/takeover integration test, not a subsecond latency
        # benchmark. Five seconds allows CI spawn/fsync scheduling; exact
        # expiry/stale-owner rules remain covered by virtual-clock unit tests.
        observed_heartbeat=datetime.fromisoformat(b['at_utc'])
        with pytest.raises(RuntimeError,match='ALREADY_ACTIVE'):
            runtime(tmp_path,initialize=False,owner='A-restart',now=observed_heartbeat,lease_seconds=HA_TEST_LEASE_SECONDS)
        standby.terminate();standby.join(5)
        assert standby.exitcode==0
    finally:
        # A failed assertion must not leave finite owner processes competing
        # for disk/CPU with unrelated tests or retaining a local ledger.
        for child in (active,standby):
            if child.pid is not None:
                if child.is_alive():child.terminate()
                child.join(5)
                if child.is_alive():child.kill();child.join(5)


@pytest.mark.parametrize('changed', ['source_hash','model_policy_hash','starting_equity','contract'])
def test_source_model_e0_contract_pins_cannot_change_on_handoff(tmp_path,changed):
    r=runtime(tmp_path,source_hash=H,model_policy_hash='b'*64,lease_seconds=1)
    kw=dict(source_hash=H,model_policy_hash='b'*64)
    kw[changed]={'source_hash':'c'*64,'model_policy_hash':'d'*64,'starting_equity':99999,'contract':'MNQH27'}[changed]
    with pytest.raises(StorageBlocked,match='PIN_MISMATCH'):
        runtime(tmp_path,initialize=False,owner='B',now=T+timedelta(seconds=2),**kw)
    with r.store.transaction() as db:assert db.execute('SELECT fence FROM bplus_lease').fetchone()[0]==1


def test_unknown_intent_after_restart_stays_unreconciled_no_retransmit(tmp_path):
    a=runtime(tmp_path);cycle(a,behavior='UNKNOWN')
    b=runtime(tmp_path,initialize=False,owner='B',now=T+timedelta(seconds=3601))
    result=b.process(qa_event(T+timedelta(seconds=3601),kind='HEARTBEAT'))
    snap=b.broker.snapshot();assert not snap['reconciled'] and len(snap['orders'])==1 and snap['fills']==[]
    assert result['decision'] is None


def test_partial_fill_stop_and_cplus_survive_takeover(tmp_path):
    a=runtime(tmp_path);cycle(a);cycle(a,T+timedelta(minutes=5),fill_limit=1)
    pos=a.broker.snapshot()['position'];assert pos['quantity']==1
    b=runtime(tmp_path,initialize=False,owner='B',now=T+timedelta(seconds=3901))
    b.process(qa_event(T+timedelta(seconds=3901),kind='TICK',price=pos['lots'][0]['stop_price']-1))
    snap=b.broker.snapshot();assert snap['position'] is None and snap['cplus_required_after']
    assert snap['reconciled'] and len([f for f in snap['fills'] if f['kind']=='EXIT'])==1


@pytest.mark.parametrize('cash,state',[(94000,'SOFT_PAUSE'),(90000,'HARD_LOCKOUT')])
def test_e0_soft_hard_and_kill_persist_handoff(tmp_path,cash,state):
    a=runtime(tmp_path)
    with a.broker.db() as db:a.broker.set(db,'cash',cash)
    a.process(qa_event(kind='TICK'));a.broker.halt('QA_KILL',now=T)
    b=runtime(tmp_path,initialize=False,owner='B',now=T+timedelta(seconds=3601))
    snap=b.broker.snapshot()
    assert snap['account_risk']['state']==state and snap['account_risk']['initial_equity']==100000
    assert snap['state']['halted']
    assert cycle(b,T+timedelta(minutes=65))['decision']['quantity']==0


def test_source_session_roll_and_stale_boundary_preserved(tmp_path):
    r=runtime(tmp_path)
    for i in range(1,6):
        e=qa_event(T+timedelta(minutes=i),interval=1,session_id='S1' if i<5 else 'S2',segment_id='segment')
        result=r.process(e)
    assert result['decision'] is None
    bad=qa_event(T+timedelta(minutes=6),kind='HEARTBEAT');bad['contract']='MNQH27'
    from services.trading.bplus.validation import content_hash
    bad['envelope_hash']=content_hash({k:v for k,v in bad.items() if k!='envelope_hash'})
    with pytest.raises(ValueError,match='ROLLOVER'):r.process(bad)
    future=qa_event(T+timedelta(minutes=7));future['received_at_utc']=(T+timedelta(minutes=8)).isoformat()
    future['envelope_hash']=content_hash({k:v for k,v in future.items() if k!='envelope_hash'})
    with pytest.raises(ValueError,match='FUTURE'):r.process(future)


def test_storage_disappearance_partition_and_no_empty_recreate(tmp_path):
    r=runtime(tmp_path);path=r.store.path;path.rename(tmp_path/'detached.sqlite3')
    with pytest.raises(StorageBlocked,match='DISAPPEARED'):r.process(qa_event())
    assert not path.exists()
    with pytest.raises(StorageBlocked):runtime(tmp_path,initialize=False)


def test_duplicate_scheduler_requests_return_persisted_result(tmp_path):
    r=runtime(tmp_path);event=qa_event(identity='same-scheduler')
    request=make_request('PROCESS',{'event':event},role=r.role,request_id='same-scheduler',manifest_hash=r.manifest_hash)
    a=r.dispatch(request);b=r.dispatch(request)
    assert a==b and r.broker.snapshot()['fills']==[]
    with r.store.transaction() as db:assert db.execute('SELECT count(*) FROM w2_requests').fetchone()[0]==1


def test_slow_model_does_not_hold_protective_tick_and_stale_callback_blocked(tmp_path):
    r=runtime(tmp_path);cycle(r);cycle(r,T+timedelta(minutes=5))
    lot=r.broker.snapshot()['position']['lots'][0];waiting=threading.Event();release=threading.Event();results=[]
    def analysis():waiting.set();assert release.wait(5);return {'forecasts':None,'candidates':[]}
    def worker():results.append(cycle(r,T+timedelta(minutes=10),analysis_factory=analysis))
    thread=threading.Thread(target=worker);thread.start();assert waiting.wait(5)
    r.process(qa_event(T+timedelta(minutes=10,seconds=1),kind='TICK',price=lot['stop_price']-1))
    assert r.broker.snapshot()['position'] is None
    release.set();thread.join(5);assert not thread.is_alive()
    assert 'SUPERSEDED' in str(results[0]['risk_decision']['payload']['blockers'])


def test_loopback_rpc_hybrid_existing_risk_engine_auth_and_idempotence(tmp_path):
    r=runtime(tmp_path);cap='ephemeral-local-QA-only-'+'x'*32
    server=LoopbackServer(('127.0.0.1',0),r,capability=cap,snapshot_root=tmp_path/'snapshots')
    thread=threading.Thread(target=server.serve_forever);thread.start()
    url='http://127.0.0.1:'+str(server.server_address[1])+'/w2/v1'
    def post(value,key=cap):
        req=urllib.request.Request(url,data=json.dumps(value).encode(),headers={'Content-Type':'application/json','X-W2-Local-Capability':key})
        with urllib.request.urlopen(req,timeout=5) as response:return json.load(response)
    try:
        f,l,b=qa_inputs();event=qa_event(identity='hybrid-first')
        request=make_request('PROCESS',{'event':event,'context':context_to_wire({'frames':f,'layers':l,'bridge':b})},
            role=r.role,request_id='hybrid-first',manifest_hash=r.manifest_hash)
        with pytest.raises(urllib.error.HTTPError) as exc:post(request,'wrong')
        assert exc.value.code==403
        first=post(request);assert first['payload']['decision']['quantity']>1 and not first['execution_permitted']
        assert post(request)==first
        kill=make_request('KILL',{'at_utc':T.isoformat()},role=r.role,request_id='kill',manifest_hash=r.manifest_hash)
        assert post(kill)['payload']['halted']
        assert r.broker.snapshot()['state']['halted']
    finally:server.shutdown();server.server_close();thread.join(5)


def test_public_bind_and_unpaid_cloud_preflight_blocked(tmp_path):
    r=runtime(tmp_path)
    with pytest.raises(ValueError,match='LOOPBACK'):LoopbackServer(('0.0.0.0',0),r,capability='x'*32)
    p=deployment_preflight();assert p['cloud_state']=='CLOUD_HOSTING_PENDING_COUPON'
    assert not p['actual_cloud_deployed'] and p['paid_resources_created']==0


def test_journal_pin_mismatch_does_not_change_pragma(tmp_path):
    r=runtime(tmp_path,journal_mode='WAL')
    with pytest.raises(StorageBlocked,match='PIN_MISMATCH'):
        runtime(tmp_path,initialize=False,owner='B',now=T+timedelta(seconds=3601),journal_mode='DELETE')
    assert r.store.integrity()['journal_mode']=='wal'


def test_restored_path_does_not_unlatch_fatal_owner(tmp_path):
    r=runtime(tmp_path);original=r.store.path;detached=tmp_path/'detached.sqlite3'
    original.rename(detached)
    with pytest.raises(StorageBlocked,match='DISAPPEARED'):r.process(qa_event())
    detached.rename(original)
    with pytest.raises(StorageBlocked,match='FATAL_STORAGE_OWNER'):r.process(qa_event())
    with pytest.raises(StorageBlocked,match='FATAL_STORAGE_OWNER'):r.heartbeat(T)


def test_stale_dispatch_cannot_insert_or_finish_requests_status_readonly(tmp_path):
    old=runtime(tmp_path)
    current=runtime(tmp_path,initialize=False,owner='B',now=T+timedelta(seconds=3601))
    status=make_request('STATUS',{},role=old.role,request_id='read-only',manifest_hash=old.manifest_hash)
    assert old.dispatch(status)['payload']['owner']=='B'
    event=qa_event(T+timedelta(seconds=3601),kind='HEARTBEAT',identity='stale-write')
    request=make_request('PROCESS',{'event':event},role=old.role,request_id='stale-write',manifest_hash=old.manifest_hash)
    with pytest.raises(RuntimeError,match='STALE_EXECUTION_FENCE'):old.dispatch(request)
    with current.store.transaction() as db:assert db.execute('SELECT count(*) FROM w2_requests').fetchone()[0]==0


def test_concurrent_duplicate_rpc_requests_do_not_poison_ledger(tmp_path):
    r=runtime(tmp_path);event=qa_event(kind='HEARTBEAT',identity='raced-request')
    request=make_request('PROCESS',{'event':event},role=r.role,request_id='raced-request',manifest_hash=r.manifest_hash)
    barrier=threading.Barrier(2);outputs=[];errors=[]
    def worker():
        try:barrier.wait(5);outputs.append(r.dispatch(request))
        except Exception as exc:errors.append(type(exc).__name__+':'+str(exc))
    workers=[threading.Thread(target=worker) for _ in range(2)]
    for worker_ in workers:worker_.start()
    for worker_ in workers:worker_.join(5);assert not worker_.is_alive()
    assert not errors and len(outputs)==2 and outputs[0]==outputs[1]
    assert not r._fatal_storage_error and r.store.integrity()['integrity_check']==['ok']


def test_late_rpc_callback_cannot_commit_after_owner_takeover(tmp_path):
    old=runtime(tmp_path);waiting=threading.Event();release=threading.Event();errors=[]
    event=qa_event(kind='HEARTBEAT',identity='late-rpc')
    request=make_request('PROCESS',{'event':event},role=old.role,request_id='late-rpc',manifest_hash=old.manifest_hash)
    process=old.process
    def blocked_process(*args,**kwargs):
        value=process(*args,**kwargs);waiting.set();assert release.wait(5);return value
    old.process=blocked_process
    def worker():
        try:old.dispatch(request)
        except RuntimeError as exc:errors.append(str(exc))
    thread=threading.Thread(target=worker);thread.start();assert waiting.wait(5)
    current=runtime(tmp_path,initialize=False,owner='B',now=T+timedelta(seconds=3601))
    release.set();thread.join(5);assert not thread.is_alive()
    assert errors==['STALE_EXECUTION_FENCE']
    with current.store.transaction() as db:assert db.execute('SELECT status FROM w2_requests WHERE request_id=?',('late-rpc',)).fetchone()[0]=='PENDING'
    assert current.dispatch(request)['payload']['decision'] is None
    with current.store.transaction() as db:assert db.execute('SELECT status FROM w2_requests WHERE request_id=?',('late-rpc',)).fetchone()[0]=='DONE'


