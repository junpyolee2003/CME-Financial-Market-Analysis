"""New instrumented real MNQ replay. Historical successes are never counted."""
import argparse,gzip,hashlib,json,sqlite3,traceback
from pathlib import Path
from ..w1.replay import run as replay
from ..w2.replay import EXPECTED_CORE,EXPECTED_FORECAST
from ..w2.storage import SafeSQLite,sha256
from ..validation import content_hash
from .runtime import InstrumentedRuntime
from .probe import environment,isolated_header


def logical_digest(path):
    db=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)
    h=hashlib.sha256();counts={}
    try:
        db.execute('BEGIN')
        names=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        for name in names:
            h.update(name.encode());counts[name]=0
            safe='"'+name.replace('"','""')+'"'
            for row in db.execute('SELECT * FROM '+safe+' ORDER BY rowid'):
                h.update((json.dumps(list(row),sort_keys=True,separators=(',',':'))+'\n').encode());counts[name]+=1
        db.commit()
        return {'hash':h.hexdigest(),'table_rows':counts}
    finally:db.close()


def run(study,archive,out,*,lifetime=True,limit=None,ledger_root=None,integrity_every=100,on_progress=None):
    out=Path(out);study=Path(study);archive=Path(archive);runtimes=[]
    plan=json.loads((study/'plan.json').read_text())
    ledger_root=Path(ledger_root) if ledger_root else out
    if ledger_root!=out:
        if not ledger_root.is_dir():raise ValueError('W3_EXPLICIT_EXISTING_CONTROL_ROOT')
        ledger_root=ledger_root/out.name
        ledger_root.mkdir(exist_ok=False)
    ledger=ledger_root/'RETROSPECTIVE.sqlite3'
    def factory(ignored,**kwargs):
        r=InstrumentedRuntime(ledger,**kwargs,initialize=True,lifetime=lifetime,integrity_every=integrity_every,
            audit_path=out/'transactions.audit.jsonl',source_hash=plan['source_data_hash'],model_policy_hash=content_hash(plan))
        runtimes.append(r);return r
    scope='VOLATILE_CONTROL' if str(ledger_root.resolve()).startswith('/dev/shm/') else 'WORKSPACE_MOUNT_LOCAL_REPLAY'
    try:
        result=replay(study,archive,out,limit=limit,runtime_factory=factory,on_progress=on_progress)
        runtime=runtimes[0];final=runtime.store.checkpoint()
        if limit is None and (result['actual_archive_rows_processed']!=2325 or result['core_result_hash']!=EXPECTED_CORE or result['forecast_trajectory_hash']!=EXPECTED_FORECAST):raise AssertionError('W3_FROZEN_CORE_OR_FORECAST_MISMATCH')
        before=logical_digest(ledger)
        snapshot=runtime.store.backup_snapshot(out/'snapshot.sqlite3')
        # Restore exclusively to new offline QA paths, no new ownership/release.
        restore=SafeSQLite.restore_snapshot(out/'snapshot.sqlite3',out/'restored_qa.sqlite3',review_approved=True)
        after=logical_digest(restore.path)
        if before!=after:raise AssertionError('W3_RESTORE_AUTHORITATIVE_STATE_MISMATCH')
        receipt=dict(version='w3.actual.replay.v1',status='PASS_FINITE_REPLAY_NOT_G_INT3_APPROVAL',
            lifetime_connection=lifetime,scope=scope,complete_replay=limit is None,replay=result,
            runtime_environment=environment(ledger),periodic_checks=runtime.checks,final_check=final,
            pre_backup_state=before,restored_state=after,restore_integrity=restore.integrity(),
            snapshot=snapshot,real_forward_rows=0,new_model_fits=0,approved_models=0,
            external_requests=0,execution_permitted=False,long_soak_24h_pass=False)
        runtime.store.close();receipt['after_close_probe']=isolated_header(ledger)
        receipt['audit_tail_hash']=runtime.store.audit.previous
        receipt['report_hash']=content_hash(receipt)
        (out/'w3_report.json').write_text(json.dumps(receipt,indent=2)+'\n');return receipt
    except BaseException as exc:
        out.mkdir(parents=True,exist_ok=True)
        (out/'traceback.txt').write_text(traceback.format_exc())
        failure={'version':'w3.failed.replay.v1','status':'FAILED_PRESERVED_NO_RETRY','error_type':type(exc).__name__,'error':str(exc),
            'sqlite_error':getattr(exc,'sqlite_errorname',None),'lifetime_connection':lifetime,'scope':scope,
            'logged_completed_events':runtimes[0].events_completed if runtimes else None,'execution_permitted':False,'automatic_repair':False}
        # Closing lifetime mode explicitly disables checkpoint-on-close.
        for runtime in runtimes:
            try:runtime.store.close()
            except Exception:pass
        if ledger.exists():failure['failed_main_sha256']=sha256(ledger)
        (out/'w3_failure.json').write_text(json.dumps(failure,indent=2)+'\n')
        raise


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('study','archive','out'):p.add_argument('--'+name,required=True)
    p.add_argument('--per-transaction',action='store_true');p.add_argument('--limit',type=int)
    p.add_argument('--ledger-root');p.add_argument('--integrity-every',type=int,default=100)
    a=p.parse_args();r=run(a.study,a.archive,a.out,lifetime=not a.per_transaction,limit=a.limit,ledger_root=a.ledger_root,integrity_every=a.integrity_every)
    print(json.dumps({k:r[k] for k in ('status','scope','complete_replay','lifetime_connection','report_hash')},indent=2))

