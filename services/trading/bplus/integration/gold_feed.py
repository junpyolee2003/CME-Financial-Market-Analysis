"""Reuse Gold exports, GoldArchive and numeric rules; no new collector/login.

The bridge's own receipt is measured locally, never borrowed from publication.
Caller-provided readers are bounded; errors isolate news, not price processing.
"""
from datetime import datetime, timezone
import hashlib
from ..news_bridge.gold import GoldArchive, normalize, FIELDS, UPSTREAM
from ..news_bridge.numeric import extract, reaction_labels
from ..quant.contract import timestamp
from ..validation import content_hash


class GoldFeed:
    def __init__(self, *, clock=None):
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.rows = {}; self.conflicts = {}; self.receipts = {}; self.state = 'MISSING'
        self.transitions = []; self.rejected = 0; self.attempts = 0

    def _state(self, state):
        if self.state != state:
            self.transitions.append({'from': self.state, 'to': state, 'at_utc': self.clock().isoformat()})
        self.state = state

    def ingest(self, rows):
        if not isinstance(rows, list) or len(rows) > 10000 or len(self.rows) + len(rows) > 20000:
            raise ValueError('BOUNDED_GOLD_METADATA_REQUIRED')
        now = self.clock(); added = 0
        for raw in rows:
            try:
                row = normalize(raw)
                if timestamp(row['publishedAt']) > now or (row['available_at'] and timestamp(row['available_at']) > now):
                    raise ValueError('FUTURE_NEWS')
                key = (row['sourceId'], str(row['externalId']), row['revision'])
                # Export time is not a new message revision or receipt.
                identity = content_hash({k: raw.get(k) for k in FIELDS - {'exportedAt', 'upstreamCommit'}})
                if key in self.rows:
                    if self.rows[key][0] != identity:
                        self.conflicts.setdefault(key, now)
                    continue
                self.rows[key] = (identity, {k: v for k, v in row.items() if k in FIELDS})
                self.receipts[key] = now; added += 1
            except (ValueError, KeyError, TypeError): self.rejected += 1
        self._state('AVAILABLE' if self.rows else 'MISSING')
        return {'added': added, 'total': len(self.rows), 'rejected': self.rejected,
                'upstream_commit': UPSTREAM, 'execution_permitted': False}

    def ingest_events(self, payload):
        from scripts.export_gold_news_to_bridge import convert_events
        return self.ingest(convert_events(payload, exported_at_utc=self.clock().isoformat()))

    def refresh(self, reader, *, attempts=2):
        if type(attempts) is not int or not 1 <= attempts <= 3: raise ValueError('BOUNDED_RETRY_REQUIRED')
        for _ in range(attempts):
            self.attempts += 1
            try: return self.ingest(reader())
            except (OSError, ValueError, KeyError, TypeError): self._state('SOURCE_ERROR')
        return {'state': self.state, 'attempts': self.attempts, 'execution_permitted': False}

    def snapshot(self, asof, *, max_age_seconds=300):
        now = timestamp(asof)
        if type(max_age_seconds) not in (int, float) or not 0 < max_age_seconds <= 86400:
            raise ValueError('BOUNDED_NEWS_FRESHNESS_REQUIRED')
        candidates = {}
        if self.state != 'SOURCE_ERROR':
            for key, (_, original) in self.rows.items():
                receipt = self.receipts[key]
                if receipt > now: continue
                # Preserve the old as-of snapshot until a conflicting edit is actually received.
                if any(k[:2] == key[:2] and k[2] >= key[2] and at <= now for k, at in self.conflicts.items()): continue
                row = normalize(original)
                if row['available_at'] is None: continue
                available = max(timestamp(row['available_at']), receipt)
                if available > now or not 0 <= (now-timestamp(row['publishedAt'])).total_seconds() <= max_age_seconds: continue
                message = key[:2]
                if message not in candidates or key[2] > candidates[message][0]:
                    candidates[message] = (key[2], {**original, 'recoveredAt': available.isoformat()})
        visible = [r for _, r in candidates.values()]
        archive = GoldArchive(visible); values, meta = archive.at(asof)
        numeric = []
        for row in visible:
            headline = row['headline']; body_hash = hashlib.sha256(headline.encode()).hexdigest()
            number = extract(headline, headline, published_at=row['publishedAt'],
                received_at=row['receivedAt'], corrected_at=row.get('correctedAt'),
                asof=asof, source_hash=body_hash, origin='GOLD_METADATA_HEADLINE_ONLY')
            numeric.append({'record_hash': normalize(row)['record_hash'], 'body_hash': row['bodyHash'],
                            'text_scope': 'HEADLINE_ONLY', 'analysis': number})
        status = 'AVAILABLE' if visible else 'SOURCE_ERROR' if self.state == 'SOURCE_ERROR' else 'UNAVAILABLE_OR_STALE'
        directions = {d['direction'] for row in visible for d in row['direction'] if d.get('asset') == 'NASDAQ'}
        direction = ('LONG' if directions == {'bullish'} else 'SHORT' if directions == {'bearish'} else None)
        if any(e.get('conflict') for e in meta['events']): direction = None
        return {'state': status, 'values': values, 'events': meta['events'], 'numeric': numeric,
                'context_direction': direction,
                'bridge_receipts_utc': sorted({self.receipts[k].isoformat() for k in self.receipts if self.receipts[k] <= now}),
                'rejected': self.rejected, 'conflicts': len(self.conflicts), 'upstream_commit': UPSTREAM,
                'live_collector_observed': False, 'profitability_verified': False, 'execution_permitted': False}

    def reactions(self, prices, *, asof):
        events = []
        for event in self.snapshot(asof)['events']:
            lineage = event['item_lineage']
            events.append({'event_id': event['event_id'], 'available_at': event['available_at'],
                'published_at': min(r['publishedAt'] for r in lineage),
                'source_hash': content_hash(lineage), 'clock_basis': 'MAX_GOLD_AND_MEASURED_BRIDGE_RECEIPT'})
        return reaction_labels(prices, events, asof=asof)
