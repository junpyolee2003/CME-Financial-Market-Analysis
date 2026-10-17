"""Read Gold's existing local UI API or metadata export; never collect Telegram.

Only the explicitly selected loopback UI is read. Batches are durably sealed
with measured bridge receipt times, including failures; replay never moves a
receipt backwards. No article body or credential is retained in this inbox.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import urllib.request
from urllib.parse import urlsplit
from .gold_feed import GoldFeed
from ..validation import content_hash


def utcnow():
    return datetime.now(timezone.utc)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('GOLD_REDIRECT_FORBIDDEN')


def read_local(origin, *, opener=None):
    url = urlsplit(origin)
    if (url.scheme != 'http' or url.hostname not in ('127.0.0.1', 'localhost')
            or url.username or url.password or url.path not in ('', '/') or url.query or url.fragment):
        raise ValueError('EXPLICIT_LOOPBACK_GOLD_UI_ORIGIN_REQUIRED')
    opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    def read(path):
        request = urllib.request.Request(origin.rstrip('/')+path,
            headers={'Accept': 'application/json'}, method='GET')
        with opener.open(request, timeout=5) as response:
            raw = response.read(8*1024*1024+1)
        if len(raw) > 8*1024*1024:
            raise ValueError('BOUNDED_GOLD_RESPONSE_REQUIRED')
        return json.loads(raw)
    health = read('/api/health/telegram')
    if not isinstance(health, dict) or not isinstance(health.get('reason'), str):
        raise ValueError('GOLD_HEALTH_REQUIRED')
    if 'mock' in health['reason'].lower():
        raise ValueError('GOLD_MOCK_SOURCE_REJECTED')
    payload = read('/api/events?minimum=0')
    if not isinstance(payload, dict) or not isinstance(payload.get('events'), list) or len(payload['events']) > 150:
        raise ValueError('GOLD_LATEST_150_EVENTS_REQUIRED')
    # Health is transport evidence only; a backfilled item remains backfilled.
    return payload, {'connected': health.get('connected') is True,
        'lastMessageReceivedAt': health.get('lastMessageReceivedAt'),
        'checkedAt': health.get('checkedAt'), 'possibly_more_pages': len(payload['events']) == 150}


class NewsInbox:
    def __init__(self, path, *, create=False, clock=utcnow):
        self.path = Path(path); self.clock = clock
        if self.path.is_symlink() or (not create and not self.path.is_file()):
            raise ValueError('EXISTING_NEWS_INBOX_REQUIRED')
        if create and self.path.exists():
            raise FileExistsError('NEWS_INBOX_ALREADY_EXISTS')
        if create:
            self.path.touch(mode=0o600, exist_ok=False)
            with self.connect() as db:
                db.execute('CREATE TABLE batches(seq INTEGER PRIMARY KEY, payload TEXT NOT NULL, digest TEXT NOT NULL)')
                for action in ('UPDATE', 'DELETE'):
                    db.execute(f"CREATE TRIGGER immutable_{action} BEFORE {action} ON batches BEGIN SELECT RAISE(ABORT,'IMMUTABLE_NEWS_INBOX'); END")
        self.feed = GoldFeed(clock=clock)
        self._restore()

    def connect(self):
        db = sqlite3.connect(self.path.resolve().as_uri()+'?mode=rw', uri=True)
        db.execute('PRAGMA synchronous=FULL')
        return db

    def _restore(self):
        previous = None
        with self.connect() as db:
            if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                raise ValueError('NEWS_INBOX_CORRUPT')
            records = db.execute('SELECT seq,payload,digest FROM batches ORDER BY seq').fetchall()
        for seq, raw, digest in records:
            batch = json.loads(raw)
            if seq != batch['seq'] or batch['previous'] != previous or content_hash(batch) != digest:
                raise ValueError('NEWS_INBOX_CHAIN_CORRUPT')
            from ..quant.contract import timestamp
            self.feed.clock = lambda at=timestamp(batch['bridge_received_at']): at
            if batch['status'] == 'OK':
                self.feed.ingest(batch['rows'])
            else:
                self.feed._state('SOURCE_ERROR')
            previous = digest
        self.feed.clock = self.clock

    def capture(self, reader, *, events=True):
        """reader returns (payload, safe source metadata); all source faults isolate news."""
        from scripts.export_gold_news_to_bridge import convert_events
        at = self.clock().isoformat()
        try:
            payload, source = reader()
            at = self.clock().isoformat()  # receipt AFTER the read completed
            rows = convert_events(payload, exported_at_utc=at) if events else payload
            probe = GoldFeed(clock=self.clock); check = probe.ingest(rows)
            if check['rejected']:
                raise ValueError('INVALID_GOLD_METADATA_BATCH')
            status, error = 'OK', None
        except (OSError, ValueError, KeyError, TypeError) as exc:
            rows, source, status, error = [], {}, 'SOURCE_ERROR', type(exc).__name__
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT seq,digest FROM batches ORDER BY seq DESC LIMIT 1').fetchone()
            batch = {'seq': old[0]+1 if old else 1, 'previous': old[1] if old else None,
                'bridge_received_at': at, 'status': status, 'error_type': error, 'rows': rows,
                'source': {k: source.get(k) for k in ('connected','lastMessageReceivedAt','checkedAt','possibly_more_pages')},
                'live_first_receipt_verified': False, 'execution_permitted': False}
            db.execute('INSERT INTO batches VALUES(?,?,?)',
                (batch['seq'], json.dumps(batch, sort_keys=True, allow_nan=False), content_hash(batch)))
        self.feed = GoldFeed(clock=self.clock); self._restore()
        return {'status': status, 'batch': batch['seq'], 'received_rows': len(rows),
            'error_type': error, 'live_first_receipt_verified': False, 'execution_permitted': False}


def read_export(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 8*1024*1024:
        raise ValueError('BOUNDED_REGULAR_NEWS_EXPORT_REQUIRED')
    return [json.loads(line) for line in path.read_text(encoding='utf-8-sig').splitlines() if line.strip()], {}


def open_news_feed(path):
    """Optional corrupted/unavailable news never prevents price calculations."""
    try:
        return NewsInbox(path).feed
    except (OSError, ValueError, KeyError, TypeError, sqlite3.DatabaseError):
        feed = GoldFeed(); feed._state('SOURCE_ERROR')
        return feed
