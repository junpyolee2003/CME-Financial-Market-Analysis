"""Local file/readonly Gold/readonly Forward ports. Never collects or orders."""
from contextlib import contextmanager,closing
import json
from pathlib import Path
import sqlite3
from ..integration.local_news import NewsInbox
from ..integration.gold_feed import GoldFeed
from ..quant.contract import timestamp
from ..validation import content_hash


class ReadonlyInbox(NewsInbox):
    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.2)) as db:yield db


def gold_snapshot(path,now):
    try:return ReadonlyInbox(path).feed.snapshot(now.isoformat())
    except (ValueError,KeyError,TypeError,OSError,sqlite3.DatabaseError):return {'state':'SOURCE_ERROR','events':[]}


def forward_rows(path):
    """Validate existing append hashes read-only. Never opens the Forward writer."""
    p=Path(path)
    if p.is_symlink() or not p.is_file():raise ValueError('EXISTING_FORWARD_SOURCE_REQUIRED')
    with closing(sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True,timeout=.5)) as db:
        policy,digest=db.execute('SELECT payload,digest FROM policy WHERE id=1').fetchone()
        if content_hash(json.loads(policy))!=digest:raise ValueError('SOURCE_POLICY_CORRUPT')
        previous=digest;result=[]
        for raw,expected in db.execute('SELECT payload,digest FROM observations ORDER BY seq'):
            r=json.loads(raw)
            if r['previous']!=previous or content_hash(r)!=expected:raise ValueError('SOURCE_CHAIN_CORRUPT')
            result.append(r);previous=expected
        return json.loads(policy),result


def consume_forward(strategy,path,*,news_path=None):
    policy,rows=forward_rows(path);last=strategy.state()['last_at'];outputs=[]
    if policy['contract']!=strategy.contract:raise ValueError('SOURCE_CONTRACT_MISMATCH')
    for r in rows:
        now=strategy.clock();at=timestamp(r['bar']['close_time'])
        if last and at<=timestamp(last):continue
        if not 0 <= (now-at).total_seconds()<=60:continue
        payload={**r['bar'],'contract':policy['contract'],'received_at':r['received_at'],'complete':True}
        result=strategy.step(payload,gold_snapshot(news_path,now) if news_path else None)
        outputs.append(result)
    return outputs
