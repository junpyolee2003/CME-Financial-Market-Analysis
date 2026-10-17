"""Fail-closed SQLite storage for one host and local durable volume only.

No broker transport, automatic repair, automatic empty recreation, distributed
lease, or live restore. Explicit QA snapshot restoration needs review approval.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3


def sha256(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
    return digest.hexdigest()


def _sync_dir(path):
    fd=os.open(str(Path(path)),os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)


class StorageBlocked(RuntimeError):
    pass


class _Connection(sqlite3.Connection):
    """Optional deterministic fault instrumentation; no use outside isolated QA."""
    hook=None
    ordinal=0
    def execute(self,sql,parameters=(),/):
        tracked=sql.lstrip().split(None,1)[0].upper() in {'INSERT','UPDATE','DELETE','REPLACE','CREATE','DROP','ALTER'}
        if tracked:self.write_seen=True
        if tracked and self.hook:self.hook('before_sql',sql)
        result=super().execute(sql,parameters)
        if tracked and self.hook:self.hook('after_sql',sql)
        return result
    def executescript(self,*args,**kwargs):
        # sqlite3.executescript implicitly commits an existing transaction.
        raise StorageBlocked('MANAGED_EXECUTESCRIPT_WOULD_BREAK_ATOMICITY')


class SafeSQLite:
    def __init__(self,path,*,create=False,journal_mode='WAL',busy_timeout_ms=5000,hook=None):
        self.path=Path(path).resolve();self.blocked_path=Path(str(self.path)+'.blocked.json')
        self.journal_mode=journal_mode.upper();self.busy_timeout_ms=int(busy_timeout_ms);self.hook=hook
        if self.journal_mode not in ('WAL','DELETE'):raise ValueError('LOCAL_SQLITE_JOURNAL_POLICY')
        if self.busy_timeout_ms<1:raise ValueError('POSITIVE_BUSY_TIMEOUT_REQUIRED')
        if create:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            fd=os.open(str(self.path),os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            os.close(fd);_sync_dir(self.path.parent)
        if not self.path.is_file():raise StorageBlocked('EXISTING_LEDGER_REQUIRED_NO_EMPTY_RECREATE')
        if self.blocked_path.exists():raise StorageBlocked('STORAGE_REVIEW_REQUIRED_NO_AUTOMATIC_RETRY')
        if not create and self.path.stat().st_size<512:raise StorageBlocked('EMPTY_OR_TRUNCATED_LEDGER_BLOCKED')
        try:
            with self._raw() as db:
                if db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:raise sqlite3.DatabaseError('INTEGRITY_CHECK_FAILED')
                mode=db.execute('PRAGMA journal_mode='+self.journal_mode).fetchone()[0]
                if mode.upper()!=self.journal_mode:raise StorageBlocked('JOURNAL_POLICY_NOT_APPLIED')
        except sqlite3.DatabaseError as exc:
            self._block(exc);raise StorageBlocked('LEDGER_INTEGRITY_BLOCKED_NO_REPAIR') from exc

    @contextmanager
    def _raw(self):
        # mode=rw never recreates a disappeared ledger; close is explicit.
        db=sqlite3.connect(self.path.as_uri()+'?mode=rw',uri=True,
            timeout=self.busy_timeout_ms/1000,isolation_level=None,factory=_Connection)
        try:
            db.execute('PRAGMA busy_timeout='+str(self.busy_timeout_ms))
            db.execute('PRAGMA synchronous=FULL')
            db.execute('PRAGMA foreign_keys=ON')
            yield db
        finally:db.close()

    def _block(self,exc):
        # The marker is a best-effort additional review latch; failure still
        # propagates and the active coordinator must stop. No SQL retry occurs.
        try:
            with self.blocked_path.open('x') as out:
                json.dump({'state':'REVIEW_REQUIRED','sqlite_errorname':getattr(exc,'sqlite_errorname',type(exc).__name__),
                           'at_utc':datetime.now(timezone.utc).isoformat(),'execution_permitted':False},out,sort_keys=True)
                out.flush();os.fsync(out.fileno())
            _sync_dir(self.path.parent)
        except OSError:pass

    @contextmanager
    def transaction(self):
        if self.blocked_path.exists():raise StorageBlocked('STORAGE_REVIEW_REQUIRED_NO_AUTOMATIC_RETRY')
        if not self.path.is_file():raise StorageBlocked('EXISTING_LEDGER_REQUIRED_NO_EMPTY_RECREATE')
        try:
            with self._raw() as db:
                db.hook=self.hook
                db.execute('BEGIN IMMEDIATE')
                db.write_seen=False
                try:
                    yield db
                    if self.hook and db.write_seen:self.hook('before_commit','COMMIT')
                    db.commit()
                    if self.hook and db.write_seen:self.hook('after_commit','COMMIT')
                except BaseException:
                    if db.in_transaction:db.rollback()
                    raise
        except sqlite3.DatabaseError as exc:
            self._block(exc);raise

    db=transaction

    def integrity(self):
        with self._raw() as db:return {'integrity_check':[r[0] for r in db.execute('PRAGMA integrity_check')],
            'quick_check':[r[0] for r in db.execute('PRAGMA quick_check')],
            'journal_mode':db.execute('PRAGMA journal_mode').fetchone()[0],
            'synchronous':db.execute('PRAGMA synchronous').fetchone()[0]}

    def backup_snapshot(self,destination):
        destination=Path(destination).resolve()
        if any(Path(str(destination)+suffix).exists() for suffix in ('','-wal','-shm','-journal','.manifest.json','.blocked.json')):raise FileExistsError('NEW_SNAPSHOT_ONLY')
        if self.blocked_path.exists():raise StorageBlocked('BLOCKED_LEDGER_NOT_A_VALID_SNAPSHOT')
        destination.parent.mkdir(parents=True,exist_ok=True)
        # SQLite's backup API copies the committed logical DB including WAL.
        # A raw main-file copy is deliberately never used as a live backup.
        with self._raw() as source:
            target=sqlite3.connect(destination)
            try:
                source.backup(target)
                if target.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:raise StorageBlocked('SNAPSHOT_INTEGRITY_FAILED')
            finally:target.close()
        with destination.open('rb') as stream:os.fsync(stream.fileno())
        manifest={'schema_version':'w2.sqlite.snapshot.v1','sha256':sha256(destination),'bytes':destination.stat().st_size,
            'source_journal_policy':self.journal_mode,'backup_method':'SQLITE_BACKUP_API_COMMITTED_WAL_INCLUDED',
            'at_utc':datetime.now(timezone.utc).isoformat(),'scope':'OFFLINE_QA_RESTORE_ONLY','execution_permitted':False}
        path=Path(str(destination)+'.manifest.json')
        with path.open('x') as out:json.dump(manifest,out,sort_keys=True,indent=2);out.flush();os.fsync(out.fileno())
        _sync_dir(destination.parent)
        return manifest

    @classmethod
    def restore_snapshot(cls,snapshot,destination,*,review_approved=False):
        if review_approved is not True:raise StorageBlocked('OFFLINE_QA_RESTORE_REVIEW_REQUIRED')
        snapshot=Path(snapshot).resolve();destination=Path(destination).resolve()
        manifest=json.loads(Path(str(snapshot)+'.manifest.json').read_text())
        if manifest.get('scope')!='OFFLINE_QA_RESTORE_ONLY' or manifest['sha256']!=sha256(snapshot):raise StorageBlocked('SNAPSHOT_HASH_OR_SCOPE_MISMATCH')
        if any(Path(str(destination)+suffix).exists() for suffix in ('','-wal','-shm','-journal','.blocked.json','.manifest.json')):raise StorageBlocked('RESTORE_ONLY_NEW_OFFLINE_QA_PATH')
        destination.parent.mkdir(parents=True,exist_ok=True)
        fd=os.open(destination,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        try:
            with os.fdopen(fd,'wb') as out,snapshot.open('rb') as source:
                for block in iter(lambda:source.read(1024*1024),b''):out.write(block)
                out.flush();os.fsync(out.fileno())
        finally:_sync_dir(destination.parent)
        if sha256(destination)!=manifest['sha256']:raise StorageBlocked('RESTORED_COPY_HASH_MISMATCH')
        return cls(destination,journal_mode=manifest['source_journal_policy'])


def backup_snapshot(path,destination):return SafeSQLite(path).backup_snapshot(destination)
def restore_snapshot(snapshot,destination,*,review_approved=False):return SafeSQLite.restore_snapshot(snapshot,destination,review_approved=review_approved)
