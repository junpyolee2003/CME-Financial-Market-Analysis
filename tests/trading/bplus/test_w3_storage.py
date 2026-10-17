import json,os,sqlite3
from datetime import timedelta
import pytest
from services.trading.bplus.w3.storage import AuditedSQLite,Audit,EVENT
from services.trading.bplus.w3.probe import isolated_header
from services.trading.bplus.w3.runtime import InstrumentedRuntime
from services.trading.bplus.w3.faults import setup,run
from services.trading.bplus.w2.storage import StorageBlocked,SafeSQLite
from services.trading.bplus.w2.faults import _candidate
from services.trading.bplus.w1.qa import T,qa_event
from services.trading.bplus.validation import content_hash
from services.trading.ledger import OrderLedger


def store(tmp_path):return AuditedSQLite(tmp_path/'qa.db',audit_path=tmp_path/'audit.jsonl',create=True)


def test_explicit_connection_lifetime_and_no_implicit_checkpoint(tmp_path):
    s=store(tmp_path)
    with s.transaction() as db:db.execute('CREATE TABLE q(n)');db.execute('INSERT INTO q VALUES(1)');first=id(db)
    with s.transaction() as db:
        assert id(db)==first and db.getconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE)
        assert db.execute('PRAGMA wal_autocheckpoint').fetchone()==(0,)
    before=isolated_header(s.path);assert before['reader_pid']!=os.getpid()
    assert before['files']['-wal']['bytes']>0
    result=s.checkpoint();assert result['consistent'] and result['integrity']==['ok']
    assert result['probe']['physical_pages']==result['logical_pages']
    s.close()
    with pytest.raises(StorageBlocked,match='CLOSED'):s.transaction().__enter__()


def test_audit_chains_event_tx_sql_success_and_failure_without_parameters(tmp_path):
    s=store(tmp_path);token=EVENT.set({'identity':'qa-event'})
    try:
        with s.transaction() as db:db.execute('CREATE TABLE q(n)');db.execute('INSERT INTO q VALUES(?)',('PRIVATE_QA_VALUE',))
        with pytest.raises(sqlite3.DatabaseError):
            with s.transaction() as db:db.execute('INSERT INTO absent VALUES(1)')
    finally:EVENT.reset(token);s.close()
    records=[json.loads(x) for x in (tmp_path/'audit.jsonl').read_text().splitlines()]
    assert any(x['phase']=='after_commit' for x in records)
    assert any(x['phase']=='TX_ERROR_OR_ROLLBACK' for x in records)
    assert any(x.get('event',{}).get('identity')=='qa-event' for x in records)
    assert 'PRIVATE_QA_VALUE' not in (tmp_path/'audit.jsonl').read_text()
    assert (tmp_path/'qa.db.blocked.json').exists()
    a=Audit(tmp_path/'audit.jsonl');a.close()
    with (tmp_path/'audit.jsonl').open('a') as f:f.write('{}\n')
    with pytest.raises((StorageBlocked,KeyError)):Audit(tmp_path/'audit.jsonl')


def test_failed_audit_after_commit_blocks_retry_with_unknown_ack(tmp_path):
    s=store(tmp_path)
    with s.transaction() as db:db.execute('CREATE TABLE q(n)')
    original=s.audit.record
    def broken(phase,**kwargs):
        if phase=='TX_COMMITTED':raise OSError('simulated audit device failure')
        return original(phase,**kwargs)
    s.audit.record=broken
    with pytest.raises(OSError):
        with s.transaction() as db:db.execute('INSERT INTO q VALUES(1)')
    s.audit.record=original
    with pytest.raises(StorageBlocked):
        with s.transaction():pass
    s.close()
    db=sqlite3.connect(tmp_path/'qa.db');assert db.execute('SELECT n FROM q').fetchall()==[(1,)];db.close()


def test_missing_and_truncated_ledger_not_recreated(tmp_path):
    with pytest.raises(StorageBlocked):AuditedSQLite(tmp_path/'missing.db',audit_path=tmp_path/'audit.jsonl')
    path=tmp_path/'bad.db';path.write_bytes(b'broken');before=path.read_bytes()
    with pytest.raises(StorageBlocked):AuditedSQLite(path,audit_path=tmp_path/'bad.audit.jsonl')
    assert path.read_bytes()==before


def test_source_policy_and_owner_handoff_remain_pinned(tmp_path):
    path=tmp_path/'r.db';old=setup(path,lease_seconds=1)
    with pytest.raises(StorageBlocked,match='POLICY_CHANGE'):
        InstrumentedRuntime(path,role='SYNTHETIC_QA',owner='bad',now=T+timedelta(seconds=2),lifetime=False)
    new=setup(path,owner='new',now=T+timedelta(seconds=2),initialize=False)
    with pytest.raises(RuntimeError,match='STALE_EXECUTION_FENCE'):
        old.broker.submit_bplus(_candidate(),1,T+timedelta(seconds=2),.0025)
    with new.store.transaction() as db:assert new.broker.get(db,'starting_equity')==100000.
    old.store.close();new.store.close()


@pytest.mark.parametrize('equity,state',[(94000.,'SOFT_PAUSE'),(90000.,'HARD_LOCKOUT')])
def test_e0_unknown_and_loss_state_survive_storage_restart(tmp_path,equity,state):
    path=tmp_path/'r.db';r=setup(path,lease_seconds=1)
    with r.store.transaction() as db:
        risk=r.broker.risk(db);risk.mark(equity);r.broker.set(db,'bplus_risk',risk.to_dict())
    r.store.checkpoint();r.store.close()
    new=setup(path,owner='new',now=T+timedelta(seconds=2),initialize=False)
    with new.store.transaction() as db:assert new.broker.risk(db).state==state
    assert new.process(qa_event(T+timedelta(seconds=3),kind='HEARTBEAT'))['execution_permitted'] is False
    new.store.close()


def test_spawn_checkpoint_stop_tp_commit_and_multiwriter_matrix(tmp_path):
    r=run(tmp_path/'matrix');assert r['passed']==9 and r['failed']==0


def test_legacy_ledger_connections_are_explicitly_closed(tmp_path,monkeypatch):
    connections=[];original=sqlite3.connect
    class Tracked(sqlite3.Connection):
        closed=False
        def close(self):self.closed=True;super().close()
    def connect(*a,**kw):
        kw['factory']=Tracked;c=original(*a,**kw);connections.append(c);return c
    monkeypatch.setattr(sqlite3,'connect',connect)
    ledger=OrderLedger(tmp_path/'legacy.db');ledger.status('x');ledger.outstanding()
    assert ledger.prepare('x','MNQZ26','LONG',1);ledger.transition('x','SENT');ledger.status('x')
    assert connections and all(c.closed for c in connections)


def test_unknown_intent_does_not_get_resent_after_pool_restart(tmp_path):
    path=tmp_path/'r.db';r=setup(path,lease_seconds=1)
    assert r.broker.submit_bplus(_candidate(),2,T,.0025,behavior='UNKNOWN')=='UNKNOWN'
    r.store.checkpoint();r.store.close()
    new=setup(path,owner='new',now=T+timedelta(seconds=2),initialize=False)
    before=new.broker.snapshot();assert len(before['orders'])==1 and before['orders'][0]['status']=='UNKNOWN'
    other={**_candidate(),'signal_id':'NEW-SIGNAL'}
    assert new.broker.submit_bplus(other,1,T+timedelta(seconds=3),.0025)=='BLOCKED'
    assert len(new.broker.snapshot()['orders'])==1
    new.store.close()


def test_checkpoint_is_never_an_automatic_repair_for_blocked_store(tmp_path):
    s=store(tmp_path)
    with s.transaction() as db:db.execute('CREATE TABLE q(n)')
    s._block(sqlite3.DatabaseError('simulated corruption'))
    with pytest.raises(StorageBlocked,match='NO_CHECKPOINT_REPAIR'):s.checkpoint()
    s.close()


def test_inherited_connection_pid_is_rejected_before_any_sql(tmp_path,monkeypatch):
    s=store(tmp_path);identity=s.pid
    monkeypatch.setattr(os,'getpid',lambda:identity+100)
    with pytest.raises(StorageBlocked,match='CROSS_FORK'):
        with s.transaction():raise AssertionError('unreachable')
    with pytest.raises(StorageBlocked,match='CHILD_MUST_NOT_CLOSE'):s.close()
    monkeypatch.undo();s.close()


def test_transaction_ids_remain_unique_when_pid_and_audit_path_are_reused(tmp_path):
    s=store(tmp_path)
    with s.transaction() as db:db.execute('CREATE TABLE q(n)')
    s.close()
    s=AuditedSQLite(tmp_path/'qa.db',audit_path=tmp_path/'audit.jsonl')
    with s.transaction() as db:db.execute('INSERT INTO q VALUES(1)')
    s.close()
    records=[json.loads(line) for line in (tmp_path/'audit.jsonl').read_text().splitlines()]
    ids=[r['tx'] for r in records if r['phase']=='TX_BEGIN_REQUEST']
    assert len(ids)==len(set(ids))
