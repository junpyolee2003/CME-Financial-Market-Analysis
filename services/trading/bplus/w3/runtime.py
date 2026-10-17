"""Storage-only runtime retaining the exact existing B+ risk/decision engine."""
import json,sqlite3
from contextlib import closing
from pathlib import Path
from ..w2.coordinator import ManagedRuntime
from ..w2.storage import StorageBlocked
from ..validation import content_hash
from .storage import AuditedSQLite,POLICY,EVENT


class InstrumentedRuntime(ManagedRuntime):
    def __init__(self,path,*,audit_path=None,lifetime=True,integrity_every=100,**kwargs):
        path=Path(path);policy={**POLICY,'lifetime':lifetime,'integrity_every_events':integrity_every}
        if type(integrity_every) is not int or integrity_every<1:raise ValueError('W3_POSITIVE_INTEGRITY_INTERVAL')
        if path.exists():
            with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
                row=db.execute("SELECT payload FROM w3_storage_policy WHERE id=1").fetchone()
                if not row or json.loads(row[0])!=policy:raise StorageBlocked('W3_POLICY_CHANGE_OR_MIGRATION_REQUIRES_REVIEW')
        super().__init__(path,**kwargs)
        self.store=AuditedSQLite(path,audit_path=audit_path or Path(str(path)+'.audit.jsonl'),
            lifetime=lifetime,owner=self.broker.owner,fence=self.broker.fence)
        self.broker.db=self.store.transaction
        with self.store.transaction() as db:
            db.execute('CREATE TABLE IF NOT EXISTS w3_storage_policy(id INTEGER PRIMARY KEY CHECK(id=1),payload TEXT)')
            db.execute('INSERT OR IGNORE INTO w3_storage_policy VALUES(1,?)',(json.dumps(policy,sort_keys=True),))
            db.execute("CREATE TRIGGER IF NOT EXISTS w3_policy_update BEFORE UPDATE ON w3_storage_policy BEGIN SELECT RAISE(ABORT,'W3_IMMUTABLE_POLICY'); END")
            db.execute("CREATE TRIGGER IF NOT EXISTS w3_policy_delete BEFORE DELETE ON w3_storage_policy BEGIN SELECT RAISE(ABORT,'W3_IMMUTABLE_POLICY'); END")
        self.integrity_every=integrity_every;self.events_completed=0;self.checks=[]
    def process(self,event,*args,**kwargs):
        token=EVENT.set({'identity':event.get('identity',event.get('envelope_hash')),
            'decision_time_utc':event.get('decision_time_utc')})
        try:
            self.store.audit.record('EVENT_BEGIN',completed=self.events_completed)
            result=super().process(event,*args,**kwargs)
            self.events_completed+=1
            if self.events_completed%self.integrity_every==0:
                self.checks.append(self.store.checkpoint())
            self.store.audit.record('EVENT_SUCCESS',completed=self.events_completed)
            return result
        except BaseException as exc:
            if isinstance(exc,(sqlite3.DatabaseError,StorageBlocked,OSError)):
                self._fatal_storage_error=True
                self.store._block(exc)
            self.store.audit.record('EVENT_FAILED',completed=self.events_completed,error_type=type(exc).__name__,sqlite_error=getattr(exc,'sqlite_errorname',None))
            raise
        finally:EVENT.reset(token)
