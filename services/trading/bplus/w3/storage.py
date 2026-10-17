"""Audited SQLite connection lifecycle and explicit checkpoint policy.

Lifetime mode serializes one connection per process, disables automatic and
close-time checkpoints, and checkpoints under a separate POSIX guard. This is
hardening and a controlled experiment, not proof of the historical root cause.
Raw header reads occur in a child process to avoid canceling writer POSIX locks.
"""
from contextlib import contextmanager
from contextvars import ContextVar
import fcntl,hashlib,json,os,sqlite3,threading,time
from pathlib import Path
from datetime import datetime,timezone
from ..w2.storage import SafeSQLite,StorageBlocked,_Connection
from ..validation import content_hash
from .probe import files,isolated_header,environment

EVENT=ContextVar('w3_event',default={})
POLICY={'version':'w3.sqlite.lifetime.v1','journal':'WAL','synchronous':'FULL',
        'connection':'ONE_PER_PROCESS_SERIALIZED','automatic_checkpoint':False,
        'checkpoint_on_close':False,'writer_guard':'LOCAL_FLOCK_NOT_DISTRIBUTED'}


class Audit:
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        self.lock=threading.RLock();self.seq=0;self.previous='0'*64
        # Every writer re-reads intervening records under the same local flock.
        # An expired owner may log its rejection, but cannot fork the hash chain.
        self.stream=self.path.open('a+',buffering=1);self.offset=0
        try:
            fcntl.flock(self.stream,fcntl.LOCK_EX)
            self._consume()
        except BaseException:
            self.stream.close();raise
        finally:
            if not self.stream.closed:fcntl.flock(self.stream,fcntl.LOCK_UN)
        os.chmod(self.path,0o600)
    def _consume(self):
        self.stream.seek(self.offset)
        while True:
            line=self.stream.readline()
            if not line:break
            value=json.loads(line);digest=value.pop('hash')
            if (not line.endswith('\n') or value['seq']!=self.seq+1 or
                value['previous']!=self.previous or content_hash(value)!=digest):
                raise StorageBlocked('W3_AUDIT_CHAIN_INVALID')
            self.seq=value['seq'];self.previous=digest
        self.offset=self.stream.tell()
    def record(self,phase,**values):
        with self.lock:
            fcntl.flock(self.stream,fcntl.LOCK_EX)
            try:
                actual=self.path.stat();opened=os.fstat(self.stream.fileno())
                if (actual.st_dev,actual.st_ino)!=(opened.st_dev,opened.st_ino):
                    raise StorageBlocked('W3_AUDIT_REPLACED_REVIEW_REQUIRED')
                self._consume();self.seq+=1
                value=dict(seq=self.seq,previous=self.previous,phase=phase,pid=os.getpid(),
                           at_utc=datetime.now(timezone.utc).isoformat(),event=EVENT.get(),**values)
                digest=content_hash(value);value['hash']=digest
                self.stream.write(json.dumps(value,sort_keys=True,allow_nan=False)+'\n');self.stream.flush();os.fsync(self.stream.fileno())
                self.offset=self.stream.tell();self.previous=digest
            finally:fcntl.flock(self.stream,fcntl.LOCK_UN)
    def close(self):
        with self.lock:
            if not self.stream.closed:self.stream.close()


class AuditedSQLite(SafeSQLite):
    def __init__(self,path,*,audit_path,lifetime=True,create=False,hook=None,owner=None,fence=None):
        self.pid=os.getpid();self.lifetime=lifetime;self._conn=None;self._closed=False
        self.lock=threading.RLock();self.tx_number=0;self.local=threading.local();self.user_hook=hook
        self.owner=owner;self.fence=fence;self.audit=Audit(audit_path)
        # Audit sequence survives restart, including reused namespace PIDs.
        self.tx_number=self.audit.seq
        self.guard_path=Path(str(Path(path).resolve())+'.w3.guard')
        self.guard_path.parent.mkdir(parents=True,exist_ok=True)
        self.guard=self.guard_path.open('a+');os.chmod(self.guard_path,0o600)
        try:
            super().__init__(path,create=create,journal_mode='WAL',hook=self._hook)
            self.audit.record('OPEN',policy=POLICY if lifetime else 'W2_CONNECTION_PER_TRANSACTION',
                sqlite_version=sqlite3.sqlite_version,source_id=self._conn.execute('SELECT sqlite_source_id()').fetchone()[0] if self._conn else None,
                storage=environment(self.path),files=files(self.path),owner=owner,fence=fence)
        except BaseException:
            self.close();raise
    def _assert_owner_process(self):
        if os.getpid()!=self.pid:raise StorageBlocked('W3_CONNECTION_CANNOT_CROSS_FORK')
        if self._closed:raise StorageBlocked('W3_STORE_CLOSED_NO_REOPEN')
    @contextmanager
    def _guard(self):
        self._assert_owner_process();end=time.monotonic()+5
        while True:
            try:fcntl.flock(self.guard,fcntl.LOCK_EX|fcntl.LOCK_NB);break
            except BlockingIOError:
                if time.monotonic()>end:raise StorageBlocked('W3_WRITER_GUARD_TIMEOUT')
                time.sleep(.005)
        try:yield
        finally:fcntl.flock(self.guard,fcntl.LOCK_UN)
    @contextmanager
    def _raw(self):
        with self.lock:
            self._assert_owner_process()
            if not self.lifetime:
                with super()._raw() as db:yield db
                return
            if self._conn is None:
                if not hasattr(sqlite3,'SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE'):raise StorageBlocked('W3_SQLITE_CLOSE_POLICY_UNSUPPORTED')
                db=sqlite3.connect(self.path.as_uri()+'?mode=rw',uri=True,isolation_level=None,
                    timeout=5,check_same_thread=False,factory=_Connection)
                self._conn=db
                db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE,True)
                db.execute('PRAGMA busy_timeout=5000');db.execute('PRAGMA synchronous=FULL')
                db.execute('PRAGMA foreign_keys=ON');db.execute('PRAGMA wal_autocheckpoint=0')
            yield self._conn
    def _hook(self,phase,sql):
        self.audit.record(phase,tx=getattr(self.local,'tx',None),sql_hash=hashlib.sha256(sql.encode()).hexdigest(),
            sql_operation=sql.split(None,1)[0],files=files(self.path),owner=self.owner,fence=self.fence)
        if self.user_hook:self.user_hook(phase,sql)
    @contextmanager
    def transaction(self):
        with self.lock,self._guard():
            self.tx_number+=1;self.local.tx=f'{self.pid}:{self.tx_number}'
            try:
                self.audit.record('TX_BEGIN_REQUEST',tx=self.local.tx,files=files(self.path),owner=self.owner,fence=self.fence)
                with super().transaction() as db:yield db
                self.audit.record('TX_COMMITTED',tx=self.local.tx,files=files(self.path),owner=self.owner,fence=self.fence)
            except BaseException as exc:
                try:self.audit.record('TX_ERROR_OR_ROLLBACK',tx=self.local.tx,error_type=type(exc).__name__,sqlite_error=getattr(exc,'sqlite_errorname',None),files=files(self.path))
                finally:
                    if isinstance(exc,(sqlite3.DatabaseError,OSError)):self._block(exc)
                raise
            finally:self.local.tx=None
    db=transaction
    def checkpoint(self,mode='TRUNCATE',*,verify=True):
        if mode not in ('PASSIVE','FULL','RESTART','TRUNCATE'):raise ValueError('W3_CHECKPOINT_MODE')
        with self.lock,self._guard():
            if self.blocked_path.exists():raise StorageBlocked('W3_BLOCKED_NO_CHECKPOINT_REPAIR')
            try:
                self.audit.record('CHECKPOINT_BEFORE',mode=mode,files=files(self.path))
                if self.user_hook:self.user_hook('before_checkpoint',mode)
                with self._raw() as db:
                    if db.in_transaction:raise StorageBlocked('W3_CHECKPOINT_INSIDE_TRANSACTION')
                    result=list(db.execute('PRAGMA wal_checkpoint('+mode+')').fetchone())
                    integrity=[r[0] for r in db.execute('PRAGMA integrity_check')]
                    logical_pages=db.execute('PRAGMA page_count').fetchone()[0]
                    lease=None
                    if db.execute("SELECT 1 FROM sqlite_master WHERE name='bplus_lease'").fetchone():
                        lease=db.execute('SELECT owner,fence,expires FROM bplus_lease WHERE id=1').fetchone()
                if self.user_hook:self.user_hook('after_checkpoint',mode)
                probe=isolated_header(self.path) if verify else None
                consistent=not probe or (result[0]==0 and (mode!='TRUNCATE' or (probe['physical_pages']==probe['header_pages']==logical_pages and probe['trailing_bytes']==0)))
                value=dict(checkpoint=result,mode=mode,integrity=integrity,logical_pages=logical_pages,probe=probe,consistent=consistent,lease=lease)
                self.audit.record('CHECKPOINT_AFTER',**value)
                if integrity!=['ok'] or not consistent:raise sqlite3.DatabaseError('W3_CHECKPOINT_PAGE_OR_INTEGRITY_MISMATCH')
                return value
            except (sqlite3.DatabaseError,OSError) as exc:
                self._block(exc);raise
    def close(self):
        if getattr(self,'pid',None)!=os.getpid():raise StorageBlocked('W3_CHILD_MUST_NOT_CLOSE_INHERITED_CONNECTION')
        with self.lock:
            if self._closed:return
            try:
                if self._conn is not None:
                    self.audit.record('CLOSE_BEFORE_NO_CHECKPOINT',files=files(self.path));self._conn.close();self._conn=None
                    self.audit.record('CLOSE_AFTER',files=files(self.path))
            finally:
                self._closed=True;self.guard.close();self.audit.close()

