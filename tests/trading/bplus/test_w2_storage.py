"""W2 local storage proofs; no cloud or long-soak claims."""
import json
from pathlib import Path
import sqlite3
import pytest
from services.trading.bplus.w2.storage import SafeSQLite,StorageBlocked,sha256
from services.trading.bplus.w2.diagnostics import inspect_database,code_lifecycle_audit
from services.trading.bplus.w2.faults import run_crash_matrix,run_storage_errors


def ready(tmp_path,mode='WAL'):
    store=SafeSQLite(tmp_path/'ledger.sqlite3',create=True,journal_mode=mode)
    with store.transaction() as db:
        db.execute('CREATE TABLE values_table(id INTEGER PRIMARY KEY,value TEXT)')
        db.execute("INSERT INTO values_table VALUES(1,'E0-100000')")
    return store


def test_existing_only_default_and_create_exclusive(tmp_path):
    path=tmp_path/'missing.sqlite3'
    with pytest.raises(StorageBlocked,match='NO_EMPTY_RECREATE'):SafeSQLite(path)
    assert not path.exists()
    SafeSQLite(path,create=True)
    with pytest.raises(FileExistsError):SafeSQLite(path,create=True)


@pytest.mark.parametrize('mode',['WAL','DELETE'])
def test_pinned_journal_full_and_committed_reopen(tmp_path,mode):
    store=ready(tmp_path,mode)
    result=store.integrity()
    assert result['journal_mode']==mode.lower() and result['synchronous']==2
    assert result['integrity_check']==result['quick_check']==['ok']
    with SafeSQLite(store.path,journal_mode=mode).transaction() as db:assert db.execute('SELECT * FROM values_table').fetchall()==[(1,'E0-100000')]


def test_transaction_rollback_is_atomic(tmp_path):
    store=ready(tmp_path)
    with pytest.raises(ValueError):
        with store.transaction() as db:
            db.execute("UPDATE values_table SET value='BROKEN'")
            raise ValueError('SYNTHETIC_ABORT')
    with store.transaction() as db:assert db.execute('SELECT value FROM values_table').fetchone()==('E0-100000',)


def test_connection_always_closed(tmp_path):
    store=ready(tmp_path)
    with store.transaction() as db:db.execute('SELECT 1')
    with pytest.raises(sqlite3.ProgrammingError):db.execute('SELECT 1')


def test_managed_executescript_cannot_implicitly_commit(tmp_path):
    store=ready(tmp_path)
    with pytest.raises(StorageBlocked,match='ATOMICITY'):
        with store.transaction() as db:
            db.execute("UPDATE values_table SET value='BAD'")
            db.executescript('SELECT 1;')
    with store.transaction() as db:assert db.execute('SELECT value FROM values_table').fetchone()==('E0-100000',)


def test_sql_error_latches_review_no_retry(tmp_path):
    store=ready(tmp_path)
    with pytest.raises(sqlite3.OperationalError):
        with store.transaction() as db:db.execute('INSERT INTO nonexistent VALUES(1)')
    assert store.blocked_path.exists()
    with pytest.raises(StorageBlocked):
        with store.transaction():pass
    with pytest.raises(StorageBlocked):SafeSQLite(store.path)


def test_missing_file_never_recreated_after_start(tmp_path):
    store=ready(tmp_path);store.path.rename(tmp_path/'offline.sqlite3')
    with pytest.raises(StorageBlocked):
        with store.transaction():pass
    assert not store.path.exists()


@pytest.mark.parametrize('content',[b'',b'x'*100,b'not sqlite '+b'\x00'*4096])
def test_malformed_startup_fails_closed_and_no_repair(tmp_path,content):
    path=tmp_path/'malformed.sqlite3';path.write_bytes(content);before=sha256(path)
    with pytest.raises(StorageBlocked):SafeSQLite(path)
    assert sha256(path)==before


def test_reviewed_snapshot_restore_new_path_and_hash(tmp_path):
    store=ready(tmp_path);snapshot=tmp_path/'snapshot.sqlite3'
    manifest=store.backup_snapshot(snapshot)
    with pytest.raises(StorageBlocked,match='REVIEW_REQUIRED'):SafeSQLite.restore_snapshot(snapshot,tmp_path/'unreviewed.sqlite3')
    restored=SafeSQLite.restore_snapshot(snapshot,tmp_path/'restore.sqlite3',review_approved=True)
    with restored.transaction() as db:assert db.execute('SELECT value FROM values_table').fetchone()==('E0-100000',)
    assert manifest['backup_method']=='SQLITE_BACKUP_API_COMMITTED_WAL_INCLUDED'
    with pytest.raises(StorageBlocked):SafeSQLite.restore_snapshot(snapshot,restored.path,review_approved=True)


def test_tampered_snapshot_rejected(tmp_path):
    store=ready(tmp_path);snapshot=tmp_path/'snapshot.sqlite3';store.backup_snapshot(snapshot)
    with snapshot.open('ab') as out:out.write(b'TAMPERED')
    with pytest.raises(StorageBlocked,match='HASH_OR_SCOPE'):SafeSQLite.restore_snapshot(snapshot,tmp_path/'restore.sqlite3',review_approved=True)
    assert not (tmp_path/'restore.sqlite3').exists()


def test_live_wal_backup_preserves_committed_transaction(tmp_path):
    store=ready(tmp_path);db=sqlite3.connect(store.path)
    try:
        db.execute("INSERT INTO values_table VALUES(2,'WAL-COMMITTED')");db.commit()
        assert Path(str(store.path)+'-wal').exists()
        store.backup_snapshot(tmp_path/'snapshot.sqlite3')
        restored=SafeSQLite.restore_snapshot(tmp_path/'snapshot.sqlite3',tmp_path/'restore.sqlite3',review_approved=True)
        with restored.transaction() as check:assert check.execute('SELECT count(*) FROM values_table').fetchone()==(2,)
    finally:db.close()


def test_readonly_forensics_hash_unchanged(tmp_path):
    store=ready(tmp_path);report=inspect_database(store.path)
    assert report['unchanged_after_analysis'] and report['valid_header'] and not report['out_of_range_btree_references']
    # Inspect archives only. A live WAL reader must NOT infer content completeness
    # from immutable main-file-only inspection; backup first in production.


def test_fault_plan_frozen_before_fifty_eight_process_deaths(tmp_path):
    report=run_crash_matrix(tmp_path/'matrix')
    plan=json.loads((tmp_path/'matrix/plan.json').read_text())
    assert report['plan_hash']==plan['plan_hash']
    assert report['distinct_failure_sites']>=50 and report['termination_recovery_cycles']>=20
    assert report['passed']==report['distinct_failure_sites']==58 and report['failed']==0
    assert report['independent_operation_families']==6
    assert all(r['recovered_authoritative_state_equal'] and r['child_exit_code']==73 for r in report['records'])
    assert report['historical_corruption_reproduced'] is False and report['long_soak_24h_pass'] is False


def test_storage_errors_and_twenty_same_snapshot_restarts(tmp_path):
    report=run_storage_errors(tmp_path/'errors')
    assert report['passed']==15 and report['failed']==0
    assert report['os_enospc_observed'] is False and report['network_partition_tested'] is False
    cases={r['case']:r for r in report['cases']}
    assert cases['same_snapshot_twenty_restarts']['restarts']==20
    assert cases['sqlite_page_quota_actual_full_not_os_enospc']['sqlite_errorname']=='SQLITE_FULL'
    assert cases['sqlite_readonly_uri_actual_error']['sqlite_errorname']=='SQLITE_READONLY'


@pytest.mark.parametrize('suffix',['-wal','-shm','-journal','.blocked.json','.manifest.json'])
def test_restore_refuses_orphan_companion_files(tmp_path,suffix):
    store=ready(tmp_path);snapshot=tmp_path/'snapshot.sqlite3';store.backup_snapshot(snapshot)
    destination=tmp_path/'restored.sqlite3';Path(str(destination)+suffix).write_bytes(b'ORPHAN')
    with pytest.raises(StorageBlocked,match='NEW_OFFLINE_QA_PATH'):SafeSQLite.restore_snapshot(snapshot,destination,review_approved=True)
    assert not destination.exists()
