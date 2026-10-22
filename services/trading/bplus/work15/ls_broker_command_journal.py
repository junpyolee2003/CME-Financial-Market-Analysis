"""Work15 P1/P2 private durable broker command journal.

A separate sqlite journal; never changes frozen research models or ledgers.
Remote dispatch is not authorized by this journal. UNKNOWN outcome can only
be reconciled, not retransmitted. No raw account numbers or credentials stored.
"""
import hashlib,json,os,sqlite3,fcntl
from pathlib import Path

class JournalBlocked(RuntimeError):pass

class BrokerCommandJournal:
    def __init__(self,path):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        if self.path.is_symlink():raise JournalBlocked("BROKER_JOURNAL_SYMLINK_REFUSED")
        self.lock_fd=os.open(str(self.path)+".lock",os.O_CREAT|os.O_RDWR,0o600)
        try:fcntl.flock(self.lock_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self.lock_fd)
            raise JournalBlocked("BROKER_JOURNAL_ALREADY_HAS_OWNER") from None
        self.db=sqlite3.connect(str(self.path),isolation_level=None,timeout=20)
        os.chmod(self.path,0o600)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS command (id TEXT PRIMARY KEY,tr TEXT NOT NULL, digest TEXT NOT NULL,state TEXT NOT NULL,broker_id TEXT, attempts INTEGER NOT NULL DEFAULT 0)")
        self.db.execute("CREATE TABLE IF NOT EXISTS event (id TEXT PRIMARY KEY,digest TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS gate (key TEXT PRIMARY KEY,value TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS entry_risk (command_id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        self.db.execute("INSERT OR REPLACE INTO gate VALUES ('kill','1')")
    def close(self):
        self.db.close()
        fcntl.flock(self.lock_fd,fcntl.LOCK_UN)
        os.close(self.lock_fd)
    def stage(self,key,tr,payload):
        if not isinstance(key,str) or len(key)<16 or tr not in ("CIDBT00100","CIDBT00900","CIDBT01000"):
            raise JournalBlocked("INVALID_COMMAND")
        digest=hashlib.sha256(json.dumps([tr,payload],sort_keys=True,default=str).encode()).hexdigest()
        prev=self.db.execute("SELECT digest,state FROM command WHERE id=?",(key,)).fetchone()
        if prev:
            if prev[0]!=digest:
                self.latch()
                raise JournalBlocked("CONFLICTING_IDEMPOTENCY_KEY")
            return prev[1]
        try:
            with self.db:
                self.db.execute("INSERT INTO command VALUES (?,?,?,'STAGED_NOT_SENT',NULL,0)",(key,tr,digest))
        except sqlite3.IntegrityError:
            # A simultaneous process cannot silently acquire the same key.
            self.latch()
            raise JournalBlocked("CONCURRENT_ORDER_KEY_CONFLICT") from None
        return "STAGED_NOT_SENT"
    def mark_uncertain(self,key):
        with self.db:
            cur=self.db.execute("UPDATE command SET state='UNKNOWN_RECONCILE_REQUIRED',attempts=attempts+1 WHERE id=? AND state='STAGED_NOT_SENT'",(key,))
            if cur.rowcount!=1:raise JournalBlocked("RETRY_PROHIBITED")
    def reserve_vm_entry(self,key,payload,plan,document,trade_date,equity):
        """Commit the VM reservation and its immutable protection together.

        A crash at RESERVED_NOT_SENT is deliberately NOT an automatic retry.
        The process-wide journal flock and this transaction share one owner.
        """
        import time
        digest=hashlib.sha256(json.dumps(['CIDBT00100',payload],sort_keys=True,default=str).encode()).hexdigest()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            if self.db.execute('SELECT 1 FROM command WHERE id=?',(key,)).fetchone():
                raise JournalBlocked('DUPLICATE_REMOTE_COMMAND_NEVER_RETRY')
            self.pin_entry_risk(key,plan)
            self.db.execute("INSERT INTO command VALUES (?,?,?,'VM_RESERVED_NOT_SENT',NULL,0)",
                            (key,'CIDBT00100',digest))
            self.db.execute('INSERT INTO work15_protection_consent VALUES(?,?,0,?)',
                            (key,json.dumps(document,sort_keys=True),time.time()))
            self.db.execute('INSERT INTO work15_command_scope VALUES(?,?)',(key,trade_date))
            self.db.execute('INSERT INTO work15_entry_equity_baseline VALUES(?,?)',(key,str(equity)))
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            self.latch()
            raise
    def consume_vm_reservation(self,key,payload):
        digest=hashlib.sha256(json.dumps(['CIDBT00100',payload],sort_keys=True,default=str).encode()).hexdigest()
        # One durable compare-and-swap is the only VM transmission ticket.
        cur=self.db.execute("UPDATE command SET state='UNKNOWN_RECONCILE_REQUIRED',attempts=1 "
            "WHERE id=? AND tr='CIDBT00100' AND digest=? AND state='VM_RESERVED_NOT_SENT' AND attempts=0",(key,digest))
        if cur.rowcount!=1:raise JournalBlocked('RETRY_PROHIBITED')
    def command_status(self,key):
        row=self.db.execute('SELECT state,attempts,broker_id FROM command WHERE id=?',(key,)).fetchone()
        return None if row is None else dict(command_id=key,command_state=row[0],
            transport_attempts=row[1],broker_order_id=row[2],fill_confirmed=None,
            execution_permitted=False,order_authorized=False)
    def record_reply(self,key,broker_id=None):
        if broker_id is not None and (not isinstance(broker_id,str) or not broker_id):
            raise JournalBlocked("INVALID_ORDER_ID")
        with self.db:
            cur=self.db.execute("UPDATE command SET state='ACK_NOT_FILL',broker_id=? WHERE id=? AND state='UNKNOWN_RECONCILE_REQUIRED'",(broker_id,key))
            if cur.rowcount!=1:raise JournalBlocked("NO_UNCERTAIN_COMMAND")
    def event(self,event_id,digest):
        if not event_id or not digest:raise JournalBlocked("INVALID_EVENT")
        old=self.db.execute("SELECT digest FROM event WHERE id=?",(event_id,)).fetchone()
        if old:
            if old[0]!=digest:
                self.latch()
                raise JournalBlocked("EVENT_PAYLOAD_CONFLICT")
            return False
        try:
            with self.db:
                self.db.execute("INSERT INTO event VALUES (?,?)",(event_id,digest))
        except sqlite3.IntegrityError:
            self.latch()
            raise JournalBlocked("CONCURRENT_EVENT_ID_COLLISION") from None
        return True
    def latch(self):
        self.db.execute("INSERT OR REPLACE INTO gate VALUES ('kill','1')")
    def pin_entry_risk(self,command_id,plan):
        import math,re
        required={'contract','side','quantity','stop_points','target_points',
                  'horizon_minutes','inference_id','feature_hash',
                  'model_release_id','model_release_hash'}
        if (not isinstance(command_id,str) or not re.fullmatch('[0-9a-f]{64}',command_id)
            or not isinstance(plan,dict) or set(plan)!=required
            or not re.fullmatch(r'MNQ[HMUZ][0-9]{2}',str(plan['contract']))
            or plan['side'] not in ('BUY','SELL')
            or type(plan['quantity']) is not int or plan['quantity']<1
            or type(plan['horizon_minutes']) is not int or plan['horizon_minutes']<=0
            or not isinstance(plan['inference_id'],str) or len(plan['inference_id'])<16
            or not isinstance(plan['feature_hash'],str) or not re.fullmatch('[0-9a-f]{64}',plan['feature_hash'])
            or not isinstance(plan['model_release_id'],str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}',plan['model_release_id'])
            or not isinstance(plan['model_release_hash'],str)
            or (plan['model_release_hash']!='' and not re.fullmatch('[0-9a-f]{64}',plan['model_release_hash']))
            or (plan['model_release_id']!='legacy' and not plan['model_release_hash'])
            or any(type(plan[k]) not in (int,float) or not math.isfinite(plan[k]) or plan[k]<=0
                   for k in ('stop_points','target_points'))):
            raise JournalBlocked('INVALID_ENTRY_RISK_PLAN')
        payload=json.dumps(plan,sort_keys=True,separators=(',',':'),allow_nan=False)
        self.db.execute('INSERT OR IGNORE INTO entry_risk VALUES(?,?)',(command_id,payload))
        old=self.db.execute('SELECT payload FROM entry_risk WHERE command_id=?',(command_id,)).fetchone()
        if old!=(payload,):
            self.latch()
            raise JournalBlocked('ENTRY_RISK_PLAN_IMMUTABLE')
        return json.loads(payload)
    def entry_risk(self,command_id):
        row=self.db.execute('SELECT payload FROM entry_risk WHERE command_id=?',(command_id,)).fetchone()
        if row is None:raise JournalBlocked('ENTRY_RISK_PLAN_MISSING')
        return json.loads(row[0])
    def state(self):
        digest=self.db.execute("SELECT value FROM gate WHERE key='release_digest'").fetchone()
        return {"kill":self.db.execute("SELECT value FROM gate WHERE key='kill'").fetchone()!=("0",),
                "approved_evidence_digest":digest[0] if digest else None,"unknown_count":self.db.execute("SELECT COUNT(*) FROM command WHERE state IN ('UNKNOWN_RECONCILE_REQUIRED','VM_RESERVED_NOT_SENT')").fetchone()[0],
                "orders_sent_by_journal":0,"execution_permitted":False}

    def rearm_with_operational_signature(self,admission,signature,signing_key):
        """Fresh signed operator authority required on every process restart."""
        import hmac
        from dataclasses import asdict
        from datetime import datetime,timezone
        from .ls_live_admission import LiveAdmission,FLAGS,CONTRACTS
        if not isinstance(admission,LiveAdmission):
            raise JournalBlocked("OPERATIONAL_PROOF_REQUIRED")
        if (admission.scope!="LS_PAPER_ONLY" or
            admission.expected_contract not in CONTRACTS or
            not all(getattr(admission,k) is True for k in FLAGS)):
            raise JournalBlocked("OPERATIONAL_GATES_MISSING")
        try:
            expiry=datetime.fromisoformat(admission.approved_until_utc.replace("Z","+00:00"))
        except (ValueError,AttributeError) as exc:
            raise JournalBlocked("INVALID_APPROVAL_TIME") from exc
        if expiry.tzinfo is None or not 0<(expiry-datetime.now(timezone.utc)).total_seconds()<=60:
            raise JournalBlocked("APPROVAL_EXPIRED")
        if not isinstance(signing_key,bytes) or len(signing_key)<32:
            raise JournalBlocked("OPERATOR_SIGNING_KEY_REQUIRED")
        blob=json.dumps(asdict(admission),sort_keys=True,separators=(",",":")).encode()
        expected=hmac.new(signing_key,blob,hashlib.sha256).hexdigest()
        if not isinstance(signature,str) or not hmac.compare_digest(expected,signature):
            raise JournalBlocked("OPERATOR_SIGNATURE_INVALID")
        with self.db:
            if self.db.execute("SELECT COUNT(*) FROM command WHERE state IN ('UNKNOWN_RECONCILE_REQUIRED','VM_RESERVED_NOT_SENT')").fetchone()[0]:
                raise JournalBlocked("UNRESOLVED_UNKNOWN_ORDER")
            self.db.execute("INSERT OR REPLACE INTO gate VALUES('release_digest',?)",
                            (hashlib.sha256(blob).hexdigest(),))
            self.db.execute("INSERT OR REPLACE INTO gate VALUES('kill','0')")
        return {"paper_only":True,"rearm":True}


