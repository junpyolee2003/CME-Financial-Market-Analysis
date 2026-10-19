"""Work15 P1/P2 private durable broker command journal.

A separate sqlite journal; never changes frozen research models or ledgers.
Remote dispatch is not authorized by this journal. UNKNOWN outcome can only
be reconciled, not retransmitted. No raw account numbers or credentials stored.
"""
import hashlib,json,os,sqlite3
from pathlib import Path

class JournalBlocked(RuntimeError):pass

class BrokerCommandJournal:
    def __init__(self,path):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.db=sqlite3.connect(str(self.path),isolation_level=None,timeout=20)
        os.chmod(self.path,0o600)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS command (id TEXT PRIMARY KEY,tr TEXT NOT NULL, digest TEXT NOT NULL,state TEXT NOT NULL,broker_id TEXT, attempts INTEGER NOT NULL DEFAULT 0)")
        self.db.execute("CREATE TABLE IF NOT EXISTS event (id TEXT PRIMARY KEY,digest TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS gate (key TEXT PRIMARY KEY,value TEXT NOT NULL)")
        self.db.execute("INSERT OR IGNORE INTO gate VALUES ('kill','1')")
    def close(self):self.db.close()
    def stage(self,key,tr,payload):
        if not isinstance(key,str) or len(key)<16 or tr not in ("CIDBT00100","CIDBT00900","CIDBT01000"):
            raise JournalBlocked("INVALID_COMMAND")
        digest=hashlib.sha256(json.dumps([tr,payload],sort_keys=True,default=str).encode()).hexdigest()
        with self.db:
            prev=self.db.execute("SELECT digest,state FROM command WHERE id=?",(key,)).fetchone()
            if prev:
                if prev[0]!=digest:
                    self.latch()
                    raise JournalBlocked("CONFLICTING_IDEMPOTENCY_KEY")
                return prev[1]
            self.db.execute("INSERT INTO command VALUES (?,?,?,'STAGED_NOT_SENT',NULL,0)",(key,tr,digest))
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
        with self.db:
            row=self.db.execute("SELECT digest FROM event WHERE id=?",(event_id,)).fetchone()
            if row:
                if row[0]!=digest:
                    self.latch()
                    raise JournalBlocked("EVENT_PAYLOAD_CONFLICT")
                return False
            self.db.execute("INSERT INTO event VALUES (?,?)",(event_id,digest))
            return True
    def latch(self):
        self.db.execute("INSERT OR REPLACE INTO gate VALUES ('kill','1')")
    def state(self):
        return {"kill":True,"unknown_count":self.db.execute("SELECT COUNT(*) FROM command WHERE state='UNKNOWN_RECONCILE_REQUIRED'").fetchone()[0],
                "orders_sent_by_journal":0,"execution_permitted":False}
