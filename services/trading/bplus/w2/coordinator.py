"""Managed W1 engine on a fail-closed local durable SQLite ledger.

The existing BPlusEngine/RiskGate and exact BPlusFakeBroker are authoritative.
No network broker, account access, promotion, distributed lease, or empty
ledger recovery. Initialization is an explicit offline research/QA operation.
"""
from datetime import datetime, timezone
from pathlib import Path
import json
import sqlite3
from threading import Lock
from weakref import WeakValueDictionary
from ..w1.runtime import W1Runtime
from ..w1.contracts import timestamp
from ..validation import content_hash
from .storage import SafeSQLite, StorageBlocked
from .contracts import CLOUD_STATE


def _pin_values(role,contract,registry,risk_fraction,starting_equity,config,source_hash,model_policy_hash,journal_mode):
    return dict(version='w2.runtime.pins.v1',role=role,contract=contract,
        registry=json.loads(json.dumps(list(registry),allow_nan=False)),risk_fraction=risk_fraction,
        starting_equity=starting_equity,config=config,source_hash=source_hash,
        model_policy_hash=model_policy_hash,journal_mode=journal_mode.upper(),storage_policy_version='w2.sqlite.local.fullsync.v1',execution_permitted=False)


class ManagedRuntime(W1Runtime):
    """W1-compatible runtime; only connection durability/ownership is extended."""
    def __init__(self,path,*,role,owner,now,registry=(),contract='MNQZ26',risk_fraction=.001,
                 lease_seconds=30,starting_equity=100000.,config=None,initialize=False,
                 source_hash=None,model_policy_hash=None,journal_mode='WAL',storage_hook=None):
        path=Path(path)
        pins=_pin_values(role,contract,registry,risk_fraction,starting_equity,config,source_hash,model_policy_hash,journal_mode)
        self.manifest_hash=content_hash(pins); self.pins=pins; self._fatal_storage_error=False
        self._acquired_at=timestamp(now) if isinstance(now,str) else now
        self._request_lock_guard=Lock();self._request_locks=WeakValueDictionary()
        existed=path.exists()
        if not existed and not initialize:raise StorageBlocked('W2_LEDGER_MISSING_NO_AUTOMATIC_INITIALIZATION')
        if existed:
            # Check immutable policy read-only BEFORE requesting journal changes.
            try:
                db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)
                try:
                    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    if 'w2_runtime_pins' not in tables:raise StorageBlocked('W2_PINNED_LEDGER_REQUIRED_EXPLICIT_MIGRATION')
                    row=db.execute('SELECT manifest_hash,payload FROM w2_runtime_pins WHERE id=1').fetchone()
                    if row!=(self.manifest_hash,json.dumps(pins,sort_keys=True,allow_nan=False)):
                        raise StorageBlocked('W2_SOURCE_MODEL_POLICY_OR_ROLE_PIN_MISMATCH')
                finally:db.close()
            except sqlite3.DatabaseError as exc:raise StorageBlocked('W2_LEDGER_PIN_READ_BLOCKED') from exc
            store=SafeSQLite(path,create=False,journal_mode=journal_mode,hook=storage_hook)
        super().__init__(path,role=role,owner=owner,now=now,registry=registry,contract=contract,
            risk_fraction=risk_fraction,lease_seconds=lease_seconds,starting_equity=starting_equity,config=config)
        self.store=SafeSQLite(path,create=False,journal_mode=journal_mode,hook=storage_hook)
        self.broker.db=self.store.transaction
        with self.store.transaction() as db:
            db.execute('CREATE TABLE IF NOT EXISTS w2_runtime_pins(id INTEGER PRIMARY KEY CHECK(id=1),manifest_hash TEXT,payload TEXT)')
            db.execute('INSERT OR IGNORE INTO w2_runtime_pins VALUES(1,?,?)',(self.manifest_hash,json.dumps(pins,sort_keys=True,allow_nan=False)))
            db.execute("CREATE TRIGGER IF NOT EXISTS w2_pins_immutable_update BEFORE UPDATE ON w2_runtime_pins BEGIN SELECT RAISE(ABORT,'W2_IMMUTABLE_PINS'); END")
            db.execute("CREATE TRIGGER IF NOT EXISTS w2_pins_immutable_delete BEFORE DELETE ON w2_runtime_pins BEGIN SELECT RAISE(ABORT,'W2_IMMUTABLE_PINS'); END")
            db.execute('CREATE TABLE IF NOT EXISTS w2_requests(request_id TEXT PRIMARY KEY,request_hash TEXT,status TEXT,result TEXT)')
        # Refuse paths whose reference was replaced while bootstrapping.
        self._file_identity=(self.store.path.stat().st_dev,self.store.path.stat().st_ino)

    def _check_storage_identity(self):
        if self._fatal_storage_error:raise StorageBlocked('W2_FATAL_STORAGE_OWNER_NO_AUTOMATIC_RETRY')
        try:current=(self.store.path.stat().st_dev,self.store.path.stat().st_ino)
        except OSError as exc:raise StorageBlocked('W2_LEDGER_DISAPPEARED_NO_EMPTY_RECREATE') from exc
        if current!=self._file_identity:raise StorageBlocked('W2_LEDGER_REPLACED_REVIEW_REQUIRED')

    def process(self,*args,**kwargs):
        try:
            self._check_storage_identity()
            return super().process(*args,**kwargs)
        except (StorageBlocked,sqlite3.DatabaseError):
            self._fatal_storage_error=True
            raise

    def heartbeat(self,now):
        try:
            self._check_storage_identity()
            return super().heartbeat(now)
        except (StorageBlocked,sqlite3.DatabaseError):
            self._fatal_storage_error=True
            raise

    def w2_status(self):
        try:return self._w2_status()
        except (StorageBlocked,sqlite3.DatabaseError):
            self._fatal_storage_error=True
            raise

    def _w2_status(self):
        self._check_storage_identity()
        status=super().status()
        with self.store.transaction() as db:
            lease=db.execute('SELECT owner,fence,expires FROM bplus_lease WHERE id=1').fetchone()
        return dict(version='w2.runtime.status.v1',runtime=status,
            owner=lease[0],fence=lease[1],lease_expires_at_utc=lease[2],
            manifest_hash=self.manifest_hash,storage=self.store.integrity(),
            cloud_state=CLOUD_STATE,hosted_worker_running=False,
            source_connected=False,provider_verified=False,model_approved=False,
            execution_permitted=False,lease_scope='LOCAL_PROCESSES_SHARED_SQLITE_ONLY_NOT_MULTIHOST')

    def dispatch(self,request,*,snapshot_root=None):
        from .contracts import validate_request
        validate_request(request,expected_role=self.role,expected_manifest_hash=self.manifest_hash)
        # Serialize retries of one request only. An unrelated protective tick
        # must not wait behind an expensive model callback. Weak references
        # retain locks only while a caller is using/waiting for that id.
        with self._request_lock_guard:
            rid=request['request_id'];lock=self._request_locks.get(rid)
            if lock is None:lock=Lock();self._request_locks[rid]=lock
        try:
            with lock:return self._dispatch(request,snapshot_root=snapshot_root)
        except (StorageBlocked,sqlite3.DatabaseError):
            self._fatal_storage_error=True
            raise

    def _request_fence_time(self,db,request):
        clock=db.execute('SELECT decision_at FROM w1_clock WHERE id=1').fetchone()
        moments=[self._acquired_at]+([timestamp(clock[0])] if clock else [])
        p=request['payload']
        if request['operation']=='PROCESS' and p.get('event',{}).get('decision_time_utc'):
            moments.append(timestamp(p['event']['decision_time_utc']))
        if request['operation']=='KILL' and p.get('at_utc'):moments.append(timestamp(p['at_utc']))
        return max(moments)

    def _dispatch(self,request,*,snapshot_root=None):
        """Idempotent local protocol dispatch. Pending uncertain work is blocked.

        PROCESS uses W1's durable event idempotency for safe restart recovery;
        KILL is a persisted halt, never an external broker cancel. SNAPSHOT is
        constrained to a configured directory, not a caller-provided path.
        """
        from .contracts import validate_request,response
        from .server import context_from_wire
        validate_request(request,expected_role=self.role,expected_manifest_hash=self.manifest_hash)
        if request['contract']!=self.contract:raise ValueError('W2_CONTRACT_PIN_MISMATCH')
        self._check_storage_identity()
        operation=request['operation'];payload=request['payload'];rid=request['request_id']
        if operation=='STATUS':
            if payload:raise ValueError('W2_STATUS_EMPTY_PAYLOAD')
            return response(rid,self.w2_status())
        with self.store.transaction() as db:
            old=db.execute('SELECT request_hash,status,result FROM w2_requests WHERE request_id=?',(rid,)).fetchone()
            if old and old[0]!=request['request_hash']:raise ValueError('W2_REQUEST_ID_PAYLOAD_CONFLICT')
            if old and old[1]=='DONE':return json.loads(old[2])
            self.broker.check_fence(db,self._request_fence_time(db,request))
            if not old:db.execute('INSERT INTO w2_requests VALUES(?,?,?,?)',(rid,request['request_hash'],'PENDING',None))
        if operation=='PROCESS':
            if set(payload)-{'event','context'} or 'event' not in payload:raise ValueError('W2_PROCESS_PAYLOAD_FIELDS')
            event=payload['event']
            # HTTP retries bind input identity to request id before W1 dedup.
            if event.get('identity')!=rid:raise ValueError('W2_EVENT_ID_MUST_EQUAL_REQUEST_ID')
            result=self.process(event,**context_from_wire(payload.get('context',{}),self.role))
        elif operation=='KILL':
            if set(payload)!={'at_utc'}:raise ValueError('W2_KILL_PAYLOAD_FIELDS')
            now=timestamp(payload['at_utc']);self.heartbeat(now)
            self.broker.halt('W2_LOCAL_KILL',now=now);result={'halted':True,'execution_permitted':False}
        else:
            if payload or snapshot_root is None:raise ValueError('W2_SNAPSHOT_CONFIGURED_DESTINATION_REQUIRED')
            if old:raise StorageBlocked('W2_UNCERTAIN_SNAPSHOT_REQUIRES_REVIEW')
            root=Path(snapshot_root).resolve();root.mkdir(parents=True,exist_ok=True)
            result=self.store.backup_snapshot(root/(rid+'.sqlite3'))
        wire=response(rid,result)
        with self.store.transaction() as db:
            self.broker.check_fence(db,self._request_fence_time(db,request))
            db.execute("UPDATE w2_requests SET status='DONE',result=? WHERE request_id=?",(json.dumps(wire,sort_keys=True,allow_nan=False),rid))
        return wire
