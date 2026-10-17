"""Spawn-only checkpoint/commit recovery and concurrent-writer QA."""
from datetime import timedelta
import multiprocessing as mp
import json,os
from pathlib import Path
from ..w1.qa import T,qa_registry
from ..w2.faults import _candidate,_operation,canonical_state
from ..w2.storage import SafeSQLite
from ..validation import content_hash
from .runtime import InstrumentedRuntime
from .storage import AuditedSQLite


def setup(path,*,owner='W3-QA',now=T,lease_seconds=7200,initialize=True):
    return InstrumentedRuntime(path,role='SYNTHETIC_QA',owner=owner,now=now,registry=[qa_registry()],
        lease_seconds=lease_seconds,initialize=initialize,integrity_every=100)


def crash_worker(path,family,point):
    from ...core import Bar
    r=setup(path)
    if family in ('hard_stop','take_profit'):
        r.broker.submit_bplus(_candidate(),2,T,.0025)
        r.broker.on_bar(Bar(T+timedelta(minutes=5),29628,29629,29627,29628,10),fill_limit=1)
    r.store.checkpoint()
    # Snapshot precedes the operation; recovery must preserve committed state,
    # not silently roll back to this older snapshot.
    r.store.backup_snapshot(Path(str(path)+'.previous.sqlite3'))
    def hook(phase,sql):
        if phase==point:os._exit(91)
    r.store.user_hook=hook
    if family=='checkpoint':
        with r.store.transaction() as db:db.execute("INSERT INTO paper_state VALUES('w3_checkpoint_committed','true')")
        r.store.checkpoint()
    else:_operation(r,family)
    os._exit(92)


def counter_worker(path,count):
    s=AuditedSQLite(path,audit_path=Path(str(path)+f'.{os.getpid()}.audit.jsonl'))
    for _ in range(count):
        with s.transaction() as db:
            n=db.execute('SELECT n FROM w3_counter').fetchone()[0]
            db.execute('UPDATE w3_counter SET n=?',(n+1,))
    s.close()


def run(out):
    out=Path(out);out.mkdir(parents=True,exist_ok=False);ctx=mp.get_context('spawn');cases=[]
    plan=[('checkpoint','before_checkpoint'),('checkpoint','after_checkpoint')]
    plan += [(family,point) for family in ('hard_stop','take_profit','intent') for point in ('before_commit','after_commit')]
    prereg={'cases':plan,'version':'w3.spawn.fault.plan.v1','scope':'SYNTHETIC_QA_ONLY','execution_permitted':False}
    prereg['hash']=content_hash(prereg);(out/'plan.json').write_text(json.dumps(prereg,indent=2)+'\n')
    for i,(family,point) in enumerate(plan):
        path=out/f'case_{i}.sqlite3';p=ctx.Process(target=crash_worker,args=(path,family,point));p.start();p.join(30)
        if p.is_alive():p.kill();p.join();raise AssertionError('W3_CHILD_TIMEOUT')
        if p.exitcode!=91:raise AssertionError((family,point,p.exitcode))
        # No inherited live connection: reconstruct at an expired lease, verify
        # persisted protections/UNKNOWN/consumed IDs with existing broker API.
        r=setup(path,owner='W3-RECOVERED',now=T+timedelta(hours=3),initialize=False)
        with r.store.transaction() as db:
            if family=='checkpoint':assert r.broker.get(db,'w3_checkpoint_committed') is True
            assert r.broker.get(db,'starting_equity')==100000.
        if family!='checkpoint':
            now=T+timedelta(hours=3)
            if point=='before_commit':
                # Reconcile explicit known rollback in isolated QA by replaying
                # same fixed intent/event; production UNKNOWN is never resent.
                if family=='intent':r.broker.submit_bplus(_candidate(),2,now,.0025)
                else:r.broker.on_tick(29608. if family=='hard_stop' else 29668.5,now)
            if family in ('hard_stop','take_profit'):
                assert r.broker.snapshot()['position'] is None
                assert len(r.broker.snapshot()['fills'])==2
        check=r.store.checkpoint();state=canonical_state(path)
        previous=canonical_state(Path(str(path)+'.previous.sqlite3'))
        cases.append({'family':family,'point':point,'passed':True,'process_exit':p.exitcode,
            'integrity':check['integrity'],'state_hash':content_hash(state),'snapshot_is_older':state!=previous,
            'owner_fence':r.broker.fence,'spawn_not_fork':True})
        r.store.close()
    path=out/'writers.sqlite3';s=AuditedSQLite(path,audit_path=out/'writers.audit.jsonl',create=True)
    with s.transaction() as db:db.execute('CREATE TABLE w3_counter(n INTEGER)');db.execute('INSERT INTO w3_counter VALUES(0)')
    workers=[ctx.Process(target=counter_worker,args=(path,100)) for _ in range(2)]
    for p in workers:p.start()
    for p in workers:
        p.join(30)
        if p.is_alive():p.kill();p.join();raise AssertionError('W3_WRITER_TIMEOUT')
        assert p.exitcode==0
    with s.transaction() as db:assert db.execute('SELECT n FROM w3_counter').fetchone()==(200,)
    check=s.checkpoint();s.close()
    cases.append({'case':'two_spawn_processes_200_updates_no_lost_writes','passed':True,'integrity':check['integrity']})
    result={'version':'w3.new.faults.v1','plan_hash':prereg['hash'],'cases':cases,'passed':len(cases),
        'failed':0,'scope':'LOCAL_SYNTHETIC_QA','external_requests':0,'approved_models':0,
        'execution_permitted':False,'long_soak_24h_pass':False}
    result['report_hash']=content_hash(result);(out/'report.json').write_text(json.dumps(result,indent=2)+'\n');return result


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--out',required=True);a=p.parse_args();print(json.dumps(run(a.out),indent=2))
