"""Versioned finite OFFLINE W3 owner. No migration, retry daemon or broker IO.

The legacy W2 supervisor remains unchanged. Only explicit init creates a NEW
ledger; subsequent invocations require its original audit and immutable pins.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import sqlite3
import sys
import threading
import time

from .runtime import InstrumentedRuntime
from .audit_verify import verify
from ..w2.storage import StorageBlocked, _sync_dir
from ..w2.server import LoopbackServer
from ..w2.contracts import CLOUD_STATE


class OfflineLoopbackServer(LoopbackServer):
    daemon_threads = False
    block_on_close = True

    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(5)
        return sock, address


def atomic_status(path, payload):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + str(os.getpid()) + '.tmp')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'w') as out:
            json.dump(payload, out, sort_keys=True, indent=2, allow_nan=False)
            out.write('\n'); out.flush(); os.fsync(out.fileno())
        os.replace(temporary, path); _sync_dir(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


def open_runtime(path, *, initialize=False, audit_path=None, clock=None, **kwargs):
    if sys.version_info < (3, 12) or not hasattr(sqlite3.Connection, 'setconfig'):
        raise StorageBlocked('W3_PYTHON312_SQLITE_CONFIG_REQUIRED')
    path = Path(path); audit = Path(audit_path or str(path) + '.audit.jsonl')
    if initialize:
        # No in-place upgrade, clobber, orphan recovery, or fresh audit on old DB.
        if any(Path(str(path) + suffix).exists() for suffix in
               ('', '-wal', '-shm', '-journal', '.blocked.json', '.w3.guard')) or audit.exists():
            raise StorageBlocked('W3_EXPLICIT_NEW_LEDGER_AND_AUDIT_REQUIRED')
    else:
        if not path.is_file() or not audit.is_file():
            raise StorageBlocked('W3_ORIGINAL_LEDGER_AND_AUDIT_REQUIRED')
        # Validate BEFORE W1/W2 bootstrap acquires owner or writes anything.
        result = verify(audit)
        if not result['records'] or result['unclosed_transactions'] or result['main_size_decreases']:
            raise StorageBlocked('W3_AUDIT_REVIEW_REQUIRED_NO_AUTOMATIC_RECOVERY')
    # Large immutable audit verification must not consume a live owner's short
    # lease before it is even acquired. Virtual replay/QA callers keep explicit
    # timestamps; only the wall-clock supervisor supplies this clock factory.
    if clock is not None:kwargs['now']=clock()
    return InstrumentedRuntime(path, audit_path=audit, initialize=initialize, **kwargs)


def supervise(path, *, owner, seconds, status_path, source_hash=None, model_policy_hash=None,
              stop_path=None, serve_port=None, capability_file=None, snapshot_root=None,
              initialize=False, lease_seconds=2., heartbeat_seconds=.2):
    if not 0 < seconds <= 86400 or not 0 < heartbeat_seconds < lease_seconds / 2:
        raise ValueError('W3_FINITE_SECONDS_AND_HEARTBEAT_REQUIRED')
    stop = threading.Event(); previous = {}; runtime = None; server = None; thread = None
    outcome = 'STOPPED'; reason = 'FINITE_DEADLINE'; started = time.monotonic()
    common = dict(version='w3.offline.supervisor.v1', execution_permitted=False,
                  approved_models=0, approved_strategies=0, external_account_requests=0,
                  external_orders=0, cloud_state=CLOUD_STATE, G_INT3='BLOCKED',
                  scope='FINITE_LOCAL_OFFLINE_NOT_24H_OR_HOSTED')
    def terminate(*_): stop.set()
    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGINT, signal.SIGTERM):
            previous[sig] = signal.signal(sig, terminate)
    try:
        runtime = open_runtime(path, initialize=initialize, role='RETROSPECTIVE',
            owner=owner, clock=lambda: datetime.now(timezone.utc), registry=(), lease_seconds=lease_seconds,
            source_hash=source_hash, model_policy_hash=model_policy_hash)
        if serve_port is not None:
            if not capability_file: raise ValueError('W3_PRIVATE_CAPABILITY_FILE_REQUIRED')
            cap_path = Path(capability_file)
            if cap_path.stat().st_mode & 0o077: raise ValueError('W3_PRIVATE_CAPABILITY_PERMISSIONS_REQUIRED')
            server = OfflineLoopbackServer(('127.0.0.1', serve_port), runtime,
                capability=cap_path.read_text().strip(), snapshot_root=snapshot_root)
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        while True:
            # An operator stop already present during initialization takes
            # precedence even if bootstrap consumed the finite time budget.
            # Check the deadline next; never extend it or heartbeat afterward.
            if stop.is_set() or (stop_path and Path(stop_path).exists()):
                reason = 'OPERATOR_STOP'; break
            if time.monotonic() - started >= seconds:
                break
            now = datetime.now(timezone.utc); runtime.heartbeat(now)
            status = runtime.w2_status()
            atomic_status(status_path, dict(common, state='ACTIVE', owner=owner,
                observed_at_utc=now.isoformat(), manifest_hash=runtime.manifest_hash,
                fence=status['fence'], integrity=status['storage'], source_connected=False,
                rpc_port=server.server_address[1] if server is not None else None))
            stop.wait(heartbeat_seconds)
        return dict(common, state=outcome, reason=reason)
    except BaseException as exc:
        outcome = 'BLOCKED_REVIEW_REQUIRED'; reason = type(exc).__name__
        raise
    finally:
        # Drain local RPC handlers before final checkpoint/close. No retry loop.
        if server is not None:
            server.shutdown(); server.server_close()
        if thread is not None: thread.join(5)
        try:
            if runtime is not None:
                try:
                    if outcome != 'BLOCKED_REVIEW_REQUIRED': runtime.store.checkpoint()
                finally: runtime.store.close()
        except BaseException as exc:
            outcome = 'BLOCKED_REVIEW_REQUIRED'; reason = type(exc).__name__
            raise
        finally:
            for sig, handler in previous.items(): signal.signal(sig, handler)
            atomic_status(status_path, dict(common, state=outcome, reason=reason,
                observed_at_utc=datetime.now(timezone.utc).isoformat(),
                automatic_retry=False, automatic_repair=False))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ledger', required=True); p.add_argument('--status-path', required=True)
    p.add_argument('--owner', default='w3-offline'); p.add_argument('--seconds', type=float, default=60)
    p.add_argument('--initialize-new', action='store_true'); p.add_argument('--stop-path')
    p.add_argument('--source-hash', required=True); p.add_argument('--model-policy-hash', required=True)
    p.add_argument('--port', type=int); p.add_argument('--capability-file'); p.add_argument('--snapshot-root')
    a = p.parse_args(argv)
    return supervise(a.ledger, owner=a.owner, seconds=a.seconds, status_path=a.status_path,
        source_hash=a.source_hash, model_policy_hash=a.model_policy_hash,
        stop_path=a.stop_path, serve_port=a.port, capability_file=a.capability_file,
        snapshot_root=a.snapshot_root, initialize=a.initialize_new)


if __name__ == '__main__': print(json.dumps(main(), sort_keys=True, indent=2))

