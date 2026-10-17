"""A single local writer adapter for the UNCHANGED Work8 frozen evaluator."""
from contextlib import contextmanager, closing
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import sqlite3
from .price_forward import PriceForward
from .local_news import NewsInbox
from .gold_feed import GoldFeed
from ..quant.contract import timestamp
from ..validation import content_hash


@contextmanager
def writer_lock(path):
    """OS-released process lock; stale files never justify stealing a live lock."""
    path=Path(str(Path(path).resolve())+'.work9.lock')
    with path.open('a+b') as stream:
        stream.seek(0);stream.write(b'0');stream.flush();stream.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            raise ValueError('FORWARD_WRITER_ALREADY_ACTIVE') from None
        try:
            yield
        finally:
            stream.seek(0)
            if os.name=='nt':
                msvcrt.locking(stream.fileno(),msvcrt.LK_UNLCK,1)
            else:
                fcntl.flock(stream,fcntl.LOCK_UN)


class ReadOnlyNewsInbox(NewsInbox):
    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.2)) as db:
            yield db


def optional_news(path):
    if path is None:
        return None
    try:
        return ReadOnlyNewsInbox(path).feed
    except (OSError,ValueError,TypeError,KeyError,sqlite3.DatabaseError):
        feed=GoldFeed();feed._state('SOURCE_ERROR');return feed


class RunJournal:
    """Separate append-only safe provenance, never stores provider raw frames."""
    def __init__(self,path):
        self.path=Path(path)
        if self.path.is_symlink():
            raise ValueError('REGULAR_JOURNAL_REQUIRED')
        if self.path.exists():
            with closing(sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
                names={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if names!={'journal'}:
                    raise ValueError('REFUSE_TO_MODIFY_UNRELATED_EXISTING_DATABASE')
        else:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            self.path.touch(mode=0o600,exist_ok=False)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS journal(seq INTEGER PRIMARY KEY,payload TEXT,digest TEXT)')
            for action in ('UPDATE','DELETE'):
                db.execute(f"CREATE TRIGGER IF NOT EXISTS immutable_{action} BEFORE {action} ON journal BEGIN SELECT RAISE(ABORT,'IMMUTABLE_CAPTURE_JOURNAL'); END")
        self.records()  # no repair of a corrupted journal

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path,timeout=5)) as db:
            db.execute('PRAGMA synchronous=FULL')
            with db:
                yield db

    def records(self):
        previous=None;result=[]
        with self.connect() as db:
            if db.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:
                raise ValueError('CAPTURE_JOURNAL_CORRUPT')
            for seq,raw,digest in db.execute('SELECT seq,payload,digest FROM journal ORDER BY seq'):
                record=json.loads(raw)
                if record['seq']!=seq or record['previous']!=previous or content_hash(record)!=digest:
                    raise ValueError('CAPTURE_JOURNAL_CHAIN_CORRUPT')
                result.append(record);previous=digest
        return result

    def append(self,kind,**data):
        records=self.records();previous=content_hash(records[-1]) if records else None
        value={'seq':len(records)+1,'previous':previous,'kind':kind,
            'recorded_at':datetime.now(timezone.utc).isoformat(),**data,'execution_permitted':False}
        with self.connect() as db:
            db.execute('INSERT INTO journal VALUES(?,?,?)',(value['seq'],json.dumps(value,sort_keys=True,allow_nan=False),content_hash(value)))
        return value


class ForwardSink:
    def __init__(self,path,journal,*,expected_hash,contract=None,news_path=None,clock=None):
        self.path=Path(path);self.journal=journal;self.news_path=news_path
        if self.path.is_symlink() or not self.path.is_file() or self.path.resolve()==journal.path.resolve():
            raise ValueError('EXISTING_DISTINCT_FROZEN_FORWARD_REQUIRED')
        # Read policy before constructing any writer. Never freeze/migrate here.
        with closing(sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            raw,digest=db.execute('SELECT payload,digest FROM policy WHERE id=1').fetchone()
        self.policy=json.loads(raw);self.policy_hash=digest
        if content_hash(self.policy)!=digest or digest!=expected_hash:
            raise ValueError('EXPECTED_FROZEN_POLICY_HASH_MISMATCH')
        self.contract=self.policy['contract']
        if contract is not None and contract!=self.contract:
            raise ValueError('CONTRACT_CHANGE_REQUIRES_NEW_FREEZE')
        self.forward=PriceForward(path,**({'clock':clock} if clock else {}))
        self.clock=clock or (lambda:datetime.now(timezone.utc))
        # Startup recovery NEVER replays a prepared or old bar into observe().
        _,observed,_=self.forward._records()
        pending={r['bar']['close_time']:r for r in journal.records() if r['kind']=='PREPARED'}
        done={r['close_time'] for r in journal.records() if r['kind'] in ('COMMITTED','ABANDONED')}
        for end,record in pending.items():
            if end in done:
                continue
            match=next((x for x in observed if x['bar']['close_time']==end),None)
            if match and match['bar']!=record['bar']:
                raise ValueError('UNCERTAIN_COMMIT_BAR_CONFLICT')
            journal.append('COMMITTED' if match else 'ABANDONED',close_time=end,
                reason='RECOVERED_EXISTING_ATOMIC_APPEND' if match else 'RESTART_NO_HISTORICAL_REPLAY')

    def deliver(self,candidate):
        now=self.clock();row=candidate['bar'];close=timestamp(row['close_time'])
        received=timestamp(candidate['received_at']);start=close-timedelta(minutes=5)
        if (candidate['contract']!=self.contract or not timestamp(self.policy['frozen_at'])<start
                or not close<=received<=now or not 0<=(now-close).total_seconds()<=60):
            self.journal.append('REJECTED',close_time=row['close_time'],reason='CONTRACT_FREEZE_OR_RECEIPT_WINDOW')
            return {'status':'REJECTED','reason':'CONTRACT_FREEZE_OR_RECEIPT_WINDOW'}
        policy,records,_=self.forward._records()
        if content_hash(policy)!=self.policy_hash:
            raise ValueError('FROZEN_POLICY_CHANGED')
        if records and close<=timestamp(records[-1]['bar']['close_time']):
            self.journal.append('REJECTED',close_time=row['close_time'],reason='DUPLICATE_REVERSED_OR_RECOLLECTED_BAR')
            return {'status':'REJECTED','reason':'DUPLICATE_REVERSED_OR_RECOLLECTED_BAR'}
        gap=bool(records and close-timestamp(records[-1]['bar']['close_time'])!=timedelta(minutes=5))
        self.journal.append('PREPARED',bar=row,candidate_hash=content_hash(candidate),
            policy_hash=self.policy_hash,source_received_at=candidate['received_at'],gap_from_previous=gap,
            provenance={k:v for k,v in candidate.items() if k not in ('bar','contract','received_at')})
        # Any failure after PREPARED is uncertain: stop this writer, no auto retry.
        result=self.forward.observe(row,news_feed=optional_news(self.news_path))
        self.journal.append('COMMITTED',close_time=row['close_time'],observation_seq=result['seq'],
            result_hash=content_hash(result),news_state=result['news_state'],gap_from_previous=gap)
        return {'status':'COMMITTED','observation_seq':result['seq'],'news_state':result['news_state'],
            'gap_from_previous':gap,'execution_permitted':False}
