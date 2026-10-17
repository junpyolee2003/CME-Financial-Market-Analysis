"""Isolated process-death matrix using the actual W1 runtime/FakeBroker.

No real observations, model approvals, accounts, network, or external orders.
The crash child inherits only an isolated QA object and is killed via os._exit.
SQLite file is reopened and W1 operation resumed against its persisted state.
Ownership failover is tested separately by the W2 coordinator, not inferred from
this single-owner same-host transaction recovery matrix.
"""
from datetime import timedelta
import copy
import json
import os
from pathlib import Path
import sqlite3
import time
from .storage import SafeSQLite,StorageBlocked,sha256
from ..w1.runtime import W1Runtime
from ..w1.qa import T,H,qa_event,qa_inputs,qa_registry
from ..w1.contracts import envelope
from ..validation import content_hash
from ...core import Bar


def _candidate():
    return {'contract':'MNQZ26','side':'LONG','entry_reference':29628.,'stop_points':20.,'target_points':40.,
        'setup_id':'W2-SYNTHETIC-SETUP','signal_id':'W2-SYNTHETIC-SIGNAL','strategy_id':'W2-QA','version':'QA-v1'}


def _setup(path,family):
    r=W1Runtime(path,role='SYNTHETIC_QA',owner='W2-FAULT-QA',now=T,registry=[qa_registry()],lease_seconds=7200)
    store=SafeSQLite(path);r.broker.db=store.transaction
    if family in ('partial_fill','hard_stop','take_profit'):
        assert r.broker.submit_bplus(_candidate(),2,T,.0025)=='ACKNOWLEDGED'
    if family in ('hard_stop','take_profit'):
        r.broker.on_bar(Bar(T+timedelta(minutes=5),29628,29629,29627,29628,10),fill_limit=1)
        assert r.broker.snapshot()['position']['quantity']==1
    return r,store


def _operation(r,family):
    if family=='receiver':return r.enqueue(qa_event(identity='W2-INGRESS'))
    if family=='model_result':
        forecast=envelope('ModelForecast',{'decision_time_utc':T.isoformat(),'horizon_minutes':15,
            'model_hash':H,'feature_vector_hash':H,'release_status':'RESEARCH','expected_return':0.},
            role='SYNTHETIC_QA',contract='MNQZ26',decision_time_utc=T.isoformat(),source_id='W2-SYNTHETIC',source_hash=H)
        return r.process(qa_event(kind='HEARTBEAT',identity='W2-MODEL'),forecast=forecast)
    if family=='intent':return r.broker.submit_bplus(_candidate(),2,T,.0025)
    if family=='partial_fill':return r.broker.on_bar(Bar(T+timedelta(minutes=5),29628,29629,29627,29628,10),fill_limit=1)
    if family in ('hard_stop','take_profit'):
        return r.broker.on_tick(29608. if family=='hard_stop' else 29668.5,T+timedelta(minutes=5,seconds=1))
    raise ValueError('UNKNOWN_FAULT_FAMILY')


def canonical_state(path):
    db=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=rw',uri=True)
    try:
        result={}
        for table,order in [('paper_state','key'),('paper_orders','id'),('bplus_fills','execution_id'),('bplus_consumed','kind,id'),('w1_queue','identity')]:
            rows=[list(r) for r in db.execute(f'SELECT * FROM {table} ORDER BY {order}')]
            result[table]=rows
        # w1_inputs result contains measured elapsed time; compare semantic
        # payload only, preserving exact immutable input identity/hash/status.
        rows=[]
        for eid,digest,payload,status,protected,raw in db.execute('SELECT * FROM w1_inputs ORDER BY identity'):
            value=json.loads(raw) if raw else None
            if value:value.pop('timing',None)
            rows.append([eid,digest,payload,status,protected,value])
        result['w1_inputs']=rows
        result['integrity_check']=[r[0] for r in db.execute('PRAGMA integrity_check')]
        return result
    finally:db.close()


def _reopen_same_owner(r,path):
    # Reconstruct a Python object and new managed connections, retaining the
    # still-valid existing QA owner token. No new lease or execution authority
    # is granted by storage reopening. Multi-owner takeover is a separate test.
    recovered=copy.copy(r);recovered.broker=copy.copy(r.broker)
    recovered.engine=copy.copy(r.engine);recovered.engine.broker=recovered.broker
    recovered._fatal_ledger_error=False
    store=SafeSQLite(path);recovered.broker.db=store.transaction
    return recovered,store


def run_crash_matrix(out,*,sites_per_family=10):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    if (out/'plan.json').exists():raise ValueError('FAULT_MATRIX_NEW_OUTPUT_REQUIRED')
    families=('receiver','model_result','intent','partial_fill','hard_stop','take_profit')
    plans=[];baselines={}
    for family in families:
        r,store=_setup(out/f'baseline_{family}.sqlite3',family)
        trace=[];store.hook=lambda phase,sql:trace.append({'phase':phase,'sql':sql})
        _operation(r,family);store.hook=None
        baselines[family]=canonical_state(store.path)
        # Distinct concrete phase+SQL ordinal sites, selected deterministically
        # before any crashing trial or recovery results are observed.
        count=min(sites_per_family,len(trace))
        indices=sorted({round(i*(len(trace)-1)/(count-1)) for i in range(count)}) if count>1 else [0]
        for index in indices:plans.append({'family':family,'site_index':index,**trace[index]})
    plan={'schema_version':'w2.fault.plan.v1','scope':'SYNTHETIC_QA_ONLY','families':list(families),
        'sites':plans,'distinct_site_count':len(plans),'termination':'CHILD_OS_EXIT_73',
        'state_compare':'EXACT_AUTHORITATIVE_JSON_EXCLUDING_MEASURED_RESULT_TIMING_AND_LEASE_AUDIT_METADATA',
        'new_execution_authority_on_reopen':False,'execution_permitted':False}
    plan['plan_hash']=content_hash(plan)
    (out/'plan.json').write_text(json.dumps(plan,indent=2,sort_keys=True)+'\n')
    records=[];start=time.perf_counter()
    for number,site in enumerate(plans):
        path=out/f'crash_{number:03d}_{site["family"]}.sqlite3'
        r,store=_setup(path,site['family']);pre=canonical_state(path)
        pid=os.fork()
        if pid==0:
            n=[-1]
            def terminate(phase,sql):
                n[0]+=1
                if n[0]==site['site_index']:os._exit(73)
            store.hook=terminate
            try:_operation(r,site['family'])
            except BaseException:os._exit(75)
            os._exit(74)
        _,status=os.waitpid(pid,0);exitcode=os.waitstatus_to_exitcode(status)
        recovered,managed=_reopen_same_owner(r,path)
        after=canonical_state(path)
        # Some W1 operations consist of multiple separately atomic phases.
        # Such intermediate ingress/model states are resumed, never mistaken
        # for an atomic all-or-nothing whole coordinator transaction.
        _operation(recovered,site['family'])
        final=canonical_state(path);expected=baselines[site['family']]
        match=final==expected
        record={'family':site['family'],'site_index':site['site_index'],'phase':site['phase'],
            'child_exit_code':exitcode,'terminated_at_requested_site':exitcode==73,
            'immediate_state_class':'PRE_OPERATION' if after==pre else 'POST_OPERATION' if after==expected else 'COMMITTED_INTERMEDIATE_PHASE',
            'recovered_authoritative_state_equal':match,'integrity_ok':final['integrity_check']==['ok'],
            'baseline_state_hash':content_hash(expected),'recovered_state_hash':content_hash(final),
            'execution_permitted':False}
        record['pass']=exitcode==73 and match and record['integrity_ok']
        if not match:
            record['differing_tables']=[key for key in expected if expected[key]!=final[key]]
            (out/f'difference_{number:03d}.json').write_text(json.dumps({'expected':expected,'actual':final},indent=2,sort_keys=True)+'\n')
        records.append(record)
    report={'schema_version':'w2.fault.matrix.v1','scope':'SYNTHETIC_QA_ONLY','plan_hash':plan['plan_hash'],
        'distinct_failure_sites':len(plans),'independent_operation_families':len(families),'termination_recovery_cycles':len(records),
        'passed':sum(r['pass'] for r in records),'failed':sum(not r['pass'] for r in records),
        'elapsed_seconds':time.perf_counter()-start,'records':records,'historical_corruption_reproduced':False,
        'multi_host_tested':False,'long_soak_24h_pass':False,'external_requests':0,'execution_permitted':False}
    report['report_hash']=content_hash(report)
    (out/'crash_matrix.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    return report


def run_storage_errors(out):
    """Real SQLite errors and explicit simulations, accurately distinguished."""
    out=Path(out);out.mkdir(parents=True,exist_ok=True);records=[]
    def passed(name,**facts):records.append({'case':name,'pass':True,**facts})
    path=out/'errors.sqlite3';store=SafeSQLite(path,create=True)
    with store.transaction() as db:
        db.execute('CREATE TABLE state(id INTEGER PRIMARY KEY,payload BLOB)')
        db.execute('INSERT INTO state VALUES(1,?)',(b'committed',))
    # URI read-only is enforced by SQLite even when QA user can chmod files.
    db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)
    try:
        try:db.execute('INSERT INTO state VALUES(2,?)',(b'forbidden',));raise AssertionError('READONLY_WRITE_SUCCEEDED')
        except sqlite3.OperationalError as exc:
            assert exc.sqlite_errorname=='SQLITE_READONLY';passed('sqlite_readonly_uri_actual_error',sqlite_errorname=exc.sqlite_errorname)
    finally:db.close()
    full=SafeSQLite(out/'capacity.sqlite3',create=True,journal_mode='DELETE')
    with full.transaction() as db:db.execute('CREATE TABLE limited(payload BLOB)')
    try:
        with full.transaction() as db:
            pages=db.execute('PRAGMA page_count').fetchone()[0]
            db.execute(f'PRAGMA max_page_count={pages+1}')
            db.execute('INSERT INTO limited VALUES(?)',(b'x'*100000,))
        raise AssertionError('CAPACITY_LIMIT_DID_NOT_FAIL')
    except sqlite3.OperationalError as exc:
        assert exc.sqlite_errorname=='SQLITE_FULL';passed('sqlite_page_quota_actual_full_not_os_enospc',sqlite_errorname=exc.sqlite_errorname,os_disk_full_claim=False)
    try:
        with full.transaction():pass
        raise AssertionError('ERROR_AUTORETRY_WAS_NOT_BLOCKED')
    except StorageBlocked:passed('failed_owner_review_latch_no_automatic_retry')
    # A closed connection cannot commit; the managed owner fails closed.
    closed=SafeSQLite(out/'closed.sqlite3',create=True)
    try:
        with closed.transaction() as db:db.close();db.execute('SELECT 1')
        raise AssertionError('CLOSED_CONNECTION_SUCCEEDED')
    except sqlite3.ProgrammingError:passed('actual_connection_close_detected_no_empty_recreate')
    before=sha256(path);renamed=out/'temporarily_unavailable.sqlite3';path.rename(renamed)
    try:
        with store.transaction():pass
        raise AssertionError('MISSING_PATH_RECREATED')
    except StorageBlocked:
        assert not path.exists();passed('local_path_loss_no_recreation',network_partition_claim=False)
    renamed.rename(path);assert sha256(path)==before
    with store.transaction() as db:assert db.execute('SELECT count(*) FROM state').fetchone()[0]==1
    passed('local_path_restored_authoritative_state_preserved')
    # Live WAL backup: hold a source connection open with committed WAL pages.
    live=sqlite3.connect(path);live.execute('PRAGMA journal_mode=WAL')
    live.execute('INSERT INTO state VALUES(3,?)',(b'committed-in-wal',));live.commit()
    wal_exists=Path(str(path)+'-wal').exists()
    manifest=store.backup_snapshot(out/'snapshot.sqlite3')
    restored=SafeSQLite.restore_snapshot(out/'snapshot.sqlite3',out/'restored.sqlite3',review_approved=True)
    with restored.transaction() as db:assert db.execute('SELECT payload FROM state WHERE id=3').fetchone()==(b'committed-in-wal',)
    live.close();passed('sqlite_backup_api_includes_committed_wal',wal_present_during_backup=wal_exists,snapshot_sha256=manifest['sha256'])
    for i in range(20):
        reopened=SafeSQLite(out/'restored.sqlite3')
        with reopened.transaction() as db:assert db.execute('SELECT count(*) FROM state').fetchone()[0]==2
    passed('same_snapshot_twenty_restarts',restarts=20)
    try:SafeSQLite.restore_snapshot(out/'snapshot.sqlite3',out/'restored.sqlite3',review_approved=True);raise AssertionError('OVERWRITE_RESTORE_ALLOWED')
    except StorageBlocked:passed('restore_existing_path_forbidden')
    try:SafeSQLite.restore_snapshot(out/'snapshot.sqlite3',out/'not_reviewed.sqlite3');raise AssertionError('UNREVIEWED_RESTORE_ALLOWED')
    except StorageBlocked:passed('restore_requires_explicit_offline_qa_review')
    simulated=SafeSQLite(out/'simulated_write.sqlite3',create=True)
    with simulated.transaction() as db:
        db.execute('CREATE TABLE guarded(value INTEGER)')
        db.execute("CREATE TRIGGER reject_write BEFORE INSERT ON guarded BEGIN SELECT RAISE(ABORT,'QA_INJECTED_WRITE_FAILURE'); END")
    try:
        with simulated.transaction() as db:db.execute('INSERT INTO guarded VALUES(1)')
        raise AssertionError('INJECTED_FAILURE_MISSING')
    except sqlite3.IntegrityError:passed('explicit_simulated_write_trigger_rollback',simulation=True)
    r,_=_setup(out/'unknown.sqlite3','intent')
    first=r.broker.submit_bplus(_candidate(),2,T,.0025,behavior='UNKNOWN')
    second=r.broker.submit_bplus(_candidate(),2,T,.0025,behavior='UNKNOWN')
    assert first==second=='UNKNOWN' and len(r.broker.snapshot()['orders'])==1
    other={**_candidate(),'setup_id':'new-setup','signal_id':'new-signal'}
    assert r.broker.submit_bplus(other,1,T,.0025)=='BLOCKED'
    passed('unknown_duplicate_not_resent_and_new_risk_blocked',orders=1)
    for threshold,cash in [('SOFT_PAUSE',93999.),('HARD_LOCKOUT',89999.)]:
        r,managed=_setup(out/f'{threshold}.sqlite3','intent')
        with managed.transaction() as db:r.broker.set(db,'cash',cash)
        r.broker.on_tick(29628,T)
        r,_=_reopen_same_owner(r,r.path)
        assert r.broker.snapshot()['account_risk']['state']==threshold
        assert r.broker.submit_bplus(_candidate(),1,T,.0025)=='RISK_REJECTED'
        passed(threshold.lower()+'_persists_and_blocks_risk',initial_equity=r.broker.snapshot()['account_risk']['initial_equity'])
    r,_=_setup(out/'cplus.sqlite3','hard_stop');_operation(r,'hard_stop');r,_=_reopen_same_owner(r,r.path)
    snap=r.broker.snapshot();assert snap['position'] is None and snap['cplus_required_after'] and snap['reconciled']
    assert r.broker.submit_bplus(other,1,T+timedelta(minutes=5,seconds=2),.0025)=='BLOCKED'
    passed('hard_exit_cplus_preserved_reentry_blocked',fills=len(snap['fills']))
    report={'schema_version':'w2.storage.errors.v1','scope':'SYNTHETIC_QA_ONLY','cases':records,'passed':len(records),
        'failed':0,'os_enospc_observed':False,'network_partition_tested':False,'actual_observations':0,
        'external_requests':0,'execution_permitted':False,'long_soak_24h_pass':False}
    report['report_hash']=content_hash(report)
    (out/'storage_errors.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    return report


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',required=True,help='New isolated QA output directory only')
    args=parser.parse_args()
    out=Path(args.out)
    if out.exists():raise ValueError('NEW_FAULT_RUN_DIRECTORY_REQUIRED')
    crashes=run_crash_matrix(out/'crash');errors=run_storage_errors(out/'errors')
    print(json.dumps({'crash_sites':crashes['distinct_failure_sites'],'crash_passed':crashes['passed'],
        'error_cases_passed':errors['passed'],'long_soak_24h_pass':False,'execution_permitted':False},sort_keys=True))


if __name__=='__main__':main()
