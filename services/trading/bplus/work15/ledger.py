"""New Work15-only SQLite signal journal. No fills, no brokerage balances."""
import hashlib,json,sqlite3,threading
from pathlib import Path

def canonical(obj):return json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def digest(obj):return hashlib.sha256(canonical(obj).encode()).hexdigest()

class Ledger:
    def __init__(self,path):
        self.path=Path(path).resolve()
        if not self.path.name.startswith('work15_'):raise ValueError('NEW_WORK15_DATABASE_REQUIRED')
        self.path.parent.mkdir(parents=True,exist_ok=True);self.lock=threading.RLock()
        self.db=sqlite3.connect(self.path,check_same_thread=False,isolation_level=None);self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL');self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript('CREATE TABLE IF NOT EXISTS entries(seq INTEGER PRIMARY KEY,key TEXT UNIQUE NOT NULL,namespace TEXT NOT NULL,payload TEXT NOT NULL,prev_hash TEXT NOT NULL,hash TEXT NOT NULL); CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY,value TEXT NOT NULL);')
        self.verify()
    def get(self,key):
        with self.lock:
            row=self.db.execute('SELECT seq,payload,hash,namespace FROM entries WHERE key=?',(key,)).fetchone()
            return dict(seq=row['seq'],payload=json.loads(row['payload']),hash=row['hash'],namespace=row['namespace']) if row else None
    def append(self,key,namespace,payload):
        text=canonical(payload)
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                row=self.db.execute('SELECT seq,payload,hash,namespace FROM entries WHERE key=?',(key,)).fetchone()
                if row:
                    if row['payload']!=text or row['namespace']!=namespace:raise ValueError('IDEMPOTENCY_CONFLICT')
                    self.db.execute('COMMIT');return dict(seq=row['seq'],hash=row['hash'],duplicate=True)
                last=self.db.execute('SELECT hash FROM entries ORDER BY seq DESC LIMIT 1').fetchone();prev=last[0] if last else '0'*64
                h=digest(dict(key=key,namespace=namespace,payload=payload,prev_hash=prev))
                q=self.db.execute('INSERT INTO entries(key,namespace,payload,prev_hash,hash) VALUES(?,?,?,?,?)',(key,namespace,text,prev,h));self.db.execute('COMMIT')
                return dict(seq=q.lastrowid,hash=h,duplicate=False)
            except Exception:self.db.execute('ROLLBACK');raise
    def rows(self,prefix=''):
        with self.lock:return [json.loads(r[0]) for r in self.db.execute('SELECT payload FROM entries WHERE key LIKE ? ORDER BY seq',(prefix+'%',))]
    def last(self,prefix):
        with self.lock:
            r=self.db.execute('SELECT payload FROM entries WHERE key LIKE ? ORDER BY seq DESC LIMIT 1',(prefix+'%',)).fetchone();return json.loads(r[0]) if r else None
    def verify(self):
        prev='0'*64;count=0
        for r in self.db.execute('SELECT * FROM entries ORDER BY seq'):
            if r['prev_hash']!=prev or r['hash']!=digest(dict(key=r['key'],namespace=r['namespace'],payload=json.loads(r['payload']),prev_hash=prev)):raise ValueError('JOURNAL_CHAIN_INVALID')
            prev=r['hash'];count+=1
        return dict(rows=count,tail_hash=prev,valid=True,execution_permitted=False)
    def circuit(self):
        r=self.db.execute("SELECT value FROM state WHERE key='circuit'").fetchone();return json.loads(r[0]) if r else None
    def trip(self,reason):
        with self.lock:self.db.execute("INSERT INTO state(key,value) VALUES('circuit',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(canonical(dict(status='OPEN',reason=reason)),))
    def recover_known_internal_error(self,evidence):
        # Caller must verify live broker-flat, accepted fresh bars, and the
        # repaired service in this process. Never clear a different fault.
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                row=self.db.execute("SELECT value FROM state WHERE key='circuit'").fetchone()
                if not row or json.loads(row[0])!={'status':'OPEN','reason':'INTERNAL_SERVICE_ERROR'}:
                    raise ValueError('ONLY_KNOWN_INTERNAL_SERVICE_ERROR_RECOVERABLE')
                self.db.execute("INSERT INTO state(key,value) VALUES('last_internal_error_recovery',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(canonical(evidence),))
                self.db.execute("DELETE FROM state WHERE key='circuit' AND value=?",(row[0],))
                self.db.execute('COMMIT')
            except Exception:self.db.execute('ROLLBACK');raise
    def recover_known_auto_shadow_warmup(self,evidence):
        """Compare-and-swap only the identified sparse-minute snapshot failure.

        The HTTP caller must first reproduce the safe warmup outcome, verify
        the current broker is flat and ensure the entry deploy lock is active.
        """
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                row=self.db.execute("SELECT value FROM state WHERE key='circuit'").fetchone()
                if not row or json.loads(row[0])!={'status':'OPEN','reason':'AUTO_SHADOW_FAILED'}:
                    raise ValueError('ONLY_KNOWN_AUTO_SHADOW_FAILURE_RECOVERABLE')
                self.db.execute("INSERT INTO state(key,value) VALUES('last_auto_shadow_recovery',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(canonical(evidence),))
                cur=self.db.execute("DELETE FROM state WHERE key='circuit' AND value=?",(row[0],))
                if cur.rowcount!=1:raise ValueError('AUTO_SHADOW_RECOVERY_RACE')
                self.db.execute('COMMIT')
            except Exception:
                self.db.execute('ROLLBACK')
                raise
    def close(self):self.db.close()

