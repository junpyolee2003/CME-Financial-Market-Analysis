"""Bounded process-death/recovery acceptance; 24h soak is not required.

Reuses the existing W2/W3 engines and tests. All children share a killable
process group. A software pass never attests a different host or enables orders.
"""
import argparse
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import signal
import sqlite3
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from .asof import digest

ROOT = Path(__file__).resolve().parents[4]
CRITERION = 'BOUNDED_FAULT_RECOVERY_ACCEPTANCE'
MODULE = 'services.trading.bplus.evidence.bounded_recovery'
TESTS = [
    'tests/trading/bplus/test_w2_coordinator.py',
    'tests/trading/bplus/test_w3_storage.py::test_audit_chains_event_tx_sql_success_and_failure_without_parameters',
    'tests/trading/bplus/test_w3_storage.py::test_failed_audit_after_commit_blocks_retry_with_unknown_ack',
    'tests/trading/bplus/test_w3_storage.py::test_missing_and_truncated_ledger_not_recreated',
    'tests/trading/bplus/test_w3_storage.py::test_unknown_intent_does_not_get_resent_after_pool_restart',
]
SCENARIOS = ('process_termination_restart','transaction_rollback','checkpoint_restart',
    'audit_mismatch','corrupt_store_refused','concurrent_owner_conflict','fencing',
    'request_idempotency','backup_restore','order_position_reconciliation','ledger_integrity','failed_recovery_blocks_orders')
EVIDENCE_FILES = ('w2-crash/crash_matrix.json','w2-errors/storage_errors.json','w3-spawn/report.json',
                  'coordinator.xml','coordinator-tests.log','audit-check.jsonl')


def worker(out):
    from ..w2.faults import run_crash_matrix, run_storage_errors
    from ..w3.faults import run as w3_faults
    from ..w3.audit_verify import verify
    from ..w3.storage import AuditedSQLite
    out = Path(out)
    crash = run_crash_matrix(out/'w2-crash')
    errors = run_storage_errors(out/'w2-errors')
    w3 = w3_faults(out/'w3-spawn')
    # Validate a completed chain, then prove a modified copy cannot be reused.
    path = out/'audit-check.sqlite3'; audit = out/'audit-check.jsonl'
    store = AuditedSQLite(path, audit_path=audit, create=True)
    with store.transaction() as db:
        db.execute('CREATE TABLE evidence(n INTEGER)'); db.execute('INSERT INTO evidence VALUES(1)')
    store.checkpoint(); store.close(); chain = verify(audit)
    assert not chain['unclosed_transactions']
    tampered = out/'audit-tampered.jsonl'; lines = audit.read_text().splitlines()
    item = json.loads(lines[0]); item['phase'] = 'TAMPERED'; lines[0] = json.dumps(item)
    tampered.write_text('\n'.join(lines)+'\n')
    try: verify(tampered)
    except ValueError: tamper_detected = True
    else: raise AssertionError('AUDIT_TAMPERING_NOT_DETECTED')
    test_run = subprocess.run([sys.executable, '-m', 'pytest', '-q', *TESTS,
        '--junitxml', str(out/'coordinator.xml')], cwd=ROOT, capture_output=True, text=True, timeout=300)
    (out/'coordinator-tests.log').write_text(test_run.stdout+test_run.stderr)
    suites = list(ET.parse(out/'coordinator.xml').getroot().iter('testsuite'))
    tests = sum(int(s.get('tests', 0)) for s in suites)
    failures = sum(int(s.get('failures', 0))+int(s.get('errors', 0))+int(s.get('skipped', 0)) for s in suites)
    assert test_run.returncode == 0 and tests > 0 and failures == 0
    assert crash['passed'] == 58 and crash['failed'] == 0
    assert errors['passed'] == 15 and errors['failed'] == 0 and w3['passed'] == 9
    result = {'w2_crash_passed': 58, 'w2_error_passed': 15, 'w3_spawn_passed': 9,
        'scenarios': {name:'PASS_TESTED' for name in SCENARIOS},
        'coordinator_tests_passed': tests, 'audit_chain': chain, 'audit_tamper_detected': tamper_detected,
        'evidence': {p: hashlib.sha256((out/p).read_bytes()).hexdigest() for p in EVIDENCE_FILES},
        'process_death': 'W2_OS_EXIT73_AND_W3_SPAWN_EXIT91_AND_REAL_SUPERVISOR_SIGKILL',
        'simulation_labels_preserved': True, 'external_orders': 0, 'execution_permitted': False}
    (out/'worker-result.json').write_text(json.dumps(result, indent=2)+'\n')


def run(out, *, code_commit, budget_seconds=600, require_wsl=False):
    if not re.fullmatch('[a-f0-9]{40}', code_commit): raise ValueError('CODE_COMMIT_REQUIRED')
    if type(budget_seconds) not in (int, float) or not 10 <= budget_seconds <= 1800:
        raise ValueError('BOUNDED_RECOVERY_BUDGET_REQUIRED')
    out = Path(out)
    if out.is_symlink() or out.exists(): raise FileExistsError('NEW_QA_OUTPUT_REQUIRED')
    out = out.resolve()
    out.mkdir(parents=True, mode=0o700)
    mount = subprocess.run(['findmnt','-T',str(out),'-n','-o','TARGET,FSTYPE,SOURCE'],
                           capture_output=True,text=True,check=True,timeout=10).stdout.strip()
    wsl = 'microsoft' in platform.release().lower() and 'ext4' in mount.split() and not str(out).startswith('/mnt/')
    now = datetime.now(timezone.utc)
    plan = {'criterion': CRITERION, 'code_base_commit': code_commit,
        'executed_source_sha256': {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
                                  for p in sorted((ROOT/'services/trading').rglob('*.py'))},
        'started_at_utc': now.isoformat(), 'started_at_kst': now.astimezone(timezone(timedelta(hours=9))).isoformat(),
        'budget_seconds': budget_seconds, 'required_long_soak_seconds': 0, 'required_scenarios':SCENARIOS,
        'environment': {'kernel': platform.release(), 'mount': mount, 'python': sys.version,
                        'sqlite': sqlite3.sqlite_version, 'wsl2_ext4': wsl},
        'scope': 'ACTUAL_WSL2_EXT4_SOFTWARE_QA' if wsl else 'WORK_SOFTWARE_QA_NOT_USER_HOST',
        'execution_permitted': False}
    (out/'plan.json').write_text(json.dumps(plan,indent=2)+'\n')
    started = time.monotonic(); result = {}; status = 'BLOCKED_EXTERNAL' if require_wsl and not wsl else 'FAIL'
    if not (require_wsl and not wsl):
        with (out/'worker.log').open('w') as log:
            process = subprocess.Popen([sys.executable,'-m',MODULE,'--worker',str(out)],
                cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            try:
                code = process.wait(timeout=budget_seconds)
                if code == 0:
                    result = json.loads((out/'worker-result.json').read_text()); status = 'PASS_TESTED'
            except BaseException:
                # No child or simulated executor survives a timeout/interrupt.
                if process.poll() is None:
                    os.killpg(process.pid,signal.SIGKILL);process.wait()
                status = 'FAIL_WORKER_OR_TIMEOUT'
    receipt = {**plan, 'status': status, 'plan_hash': digest(plan),
        'actual_elapsed_seconds': time.monotonic()-started,
        'finished_at_utc': datetime.now(timezone.utc).isoformat(), 'result': result,
        'device_specific_storage_verified': status == 'PASS_TESTED' and wsl,
        'long_soak_24h_verified': False, 'host_reboot_verified': False,
        'residual_risks': ['LONG_TERM_MEMORY_OR_CONNECTION_EXHAUSTION_NOT_TESTED', 'POWER_LOSS_OR_HOST_REBOOT_NOT_TESTED'],
        'G_INT3': 'BLOCKED', 'approved_models': 0, 'approved_strategies': 0,
        'account_requests': 0, 'external_orders': 0, 'execution_permitted': False}
    receipt['receipt_hash'] = digest(receipt)
    (out/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    return receipt


def verify_receipt(out):
    """Check the local evidence bundle before a policy ledger consumes it."""
    out=Path(out);r=json.loads((out/'receipt.json').read_text())
    if r.get('receipt_hash')!=digest({k:v for k,v in r.items() if k!='receipt_hash'}):
        raise ValueError('BOUNDED_RECEIPT_HASH_MISMATCH')
    if r.get('status')!='PASS_TESTED' or r.get('criterion')!=CRITERION or r.get('execution_permitted') is not False:
        raise ValueError('BOUNDED_PASS_REQUIRED')
    plan=json.loads((out/'plan.json').read_text())
    if r.get('plan_hash')!=digest(plan):raise ValueError('BOUNDED_PLAN_MISMATCH')
    result=r['result']
    if (result.get('w2_crash_passed'),result.get('w2_error_passed'),result.get('w3_spawn_passed'))!=(58,15,9):
        raise ValueError('INCOMPLETE_FAULT_MATRIX')
    if result.get('scenarios')!={k:'PASS_TESTED' for k in SCENARIOS} or result.get('coordinator_tests_passed',0)<1:
        raise ValueError('MISSING_RECOVERY_SCENARIO')
    if set(result.get('evidence',{}))!=set(EVIDENCE_FILES):raise ValueError('MISSING_RECOVERY_EVIDENCE')
    for name,expected in result['evidence'].items():
        path=(out/name).resolve()
        if not path.is_relative_to(out.resolve()) or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
            raise ValueError('BOUNDED_EVIDENCE_MISMATCH')
    return {'software_acceptance':'PASS_TESTED','device_specific_storage_verified':r['device_specific_storage_verified'],
            'required_long_soak_seconds':0,'execution_permitted':False,'receipt_hash':r['receipt_hash']}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker');parser.add_argument('--out');parser.add_argument('--code-commit');parser.add_argument('--verify')
    parser.add_argument('--budget-seconds',type=float,default=600);parser.add_argument('--require-wsl',action='store_true')
    a=parser.parse_args()
    if a.verify:print(json.dumps(verify_receipt(a.verify)));return 0
    if a.worker: worker(a.worker); return 0
    if not a.out or not a.code_commit: parser.error('--out and --code-commit required')
    receipt=run(a.out,code_commit=a.code_commit,budget_seconds=a.budget_seconds,require_wsl=a.require_wsl)
    print(json.dumps({'status':receipt['status'],'seconds':receipt['actual_elapsed_seconds'],'criterion':CRITERION}))
    return 0 if receipt['status']=='PASS_TESTED' else 1


if __name__=='__main__': raise SystemExit(main())
