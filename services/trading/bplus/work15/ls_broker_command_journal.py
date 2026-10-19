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
    def state(self):
        digest=self.db.execute("SELECT value FROM gate WHERE key='release_digest'").fetchone()
        return {"kill":self.db.execute("SELECT value FROM gate WHERE key='kill'").fetchone()!=("0",),
                "approved_evidence_digest":digest[0] if digest else None,"unknown_count":self.db.execute("SELECT COUNT(*) FROM command WHERE state='UNKNOWN_RECONCILE_REQUIRED'").fetchone()[0],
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
            if self.db.execute("SELECT COUNT(*) FROM command WHERE state='UNKNOWN_RECONCILE_REQUIRED'").fetchone()[0]:
                raise JournalBlocked("UNRESOLVED_UNKNOWN_ORDER")
            self.db.execute("INSERT OR REPLACE INTO gate VALUES('release_digest',?)",
                            (hashlib.sha256(blob).hexdigest(),))
            self.db.execute("INSERT OR REPLACE INTO gate VALUES('kill','0')")
        return {"paper_only":True,"rearm":True}
