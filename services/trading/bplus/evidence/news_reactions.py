"""Authorized Gold metadata -> outcome-only table; source clocks remain unverified.

No network, accounts, bodies, classification mutation or approval. Corrections
and event identity are resolved by the existing GoldArchive at each availability.
"""
import json,hashlib
from pathlib import Path
from ..news_bridge.gold import GoldArchive
from ..news_bridge.numeric import reaction_labels
from .asof import utc,digest


def analyze(path,prices,*,asof,source_class='AUTHORIZED_LOCAL_EXPORT_UNVERIFIED'):
    if source_class not in ('AUTHORIZED_LOCAL_EXPORT_UNVERIFIED','SYNTHETIC_QA_ONLY'):raise ValueError('EXPLICIT_NEWS_SOURCE_CLASS_REQUIRED')
    if path is None:
        return {'status':'BLOCKED_AUTHORIZED_GOLD_EXPORT_NOT_ACCESSIBLE','actual_news_rows':0,
          'reaction_rows':0,'outcomes':[],'source_hash':None,'execution_permitted':False}
    source=Path(path)
    if not source.is_file() or source.is_symlink() or source.stat().st_size>64*1024*1024:raise ValueError('BOUNDED_AUTHORIZED_LOCAL_EXPORT_REQUIRED')
    raw=source.read_bytes();rows=[]
    for line in raw.splitlines():
        if len(line)>256*1024 or len(rows)>=200000:raise ValueError('BOUNDED_NEWS_ROWS_REQUIRED')
        if line.strip():rows.append(json.loads(line))
    archive=GoldArchive(rows)
    if archive.rejected:raise ValueError('QUARANTINED_NEWS_BATCH_NO_REACTION_LABELS')
    prices=list(prices);now=utc(asof);events=[];seen=set()
    for r in archive.rows:
        available=r.get('available_at')
        if not available or utc(available)>now:continue
        # Earlier version facts are never replaced by a later corrected body.
        _,audit=archive.at(available)
        for e in audit['events']:
            key=(e['event_id'],e['available_at'])
            if key in seen:continue
            seen.add(key)
            lineage=e['item_lineage']
            events.append({'event_id':digest(key),'published_at':min(x['publishedAt'] for x in lineage),
              'available_at':e['available_at'],'source_hash':digest(lineage),
              'clock_basis':'MAX_GOLD_PUBLISHED_RECEIVED_CLASSIFIED_STORED_RECOVERED_CORRECTED_UNVERIFIED'})
    outcomes=reaction_labels(prices,events,asof=asof)
    # Outcome maturity is not enough if the price path was only backfilled
    # later. Preserve that actual receipt; do not date its label to the bar.
    for outcome in outcomes:
        start=utc(outcome['reference_bar_utc']);end=utc(outcome['label_end_utc'])
        receipts=[utc(p['price_received_at_utc']) for p in prices
                  if p.get('price_received_at_utc') and start<=utc(p['decision_time_utc'])<=end]
        if receipts:
            available=max([end]+receipts)
            outcome['label_available_at']=available.isoformat()
            if available>now:outcome.update(missing=True,**{'return':None})
        outcome['price_first_receipt_verified']=False
    result={'status':'RETROSPECTIVE_OUTCOME_STUDY_NOT_PIT_APPROVED','actual_news_rows':len(rows) if source_class!='SYNTHETIC_QA_ONLY' else 0,
      'input_rows':len(rows),'source_class':source_class,'independent_event_count':len({r['duplicateGroupId'] for r in archive.rows}),
      'event_versions':len(events),'reaction_rows':len(outcomes),'nonmissing_outcomes':sum(not r['missing'] for r in outcomes),
      'source_hash':hashlib.sha256(raw).hexdigest(),'outcomes':outcomes,'asof':asof,
      'live_first_receipt_verified':False,'news_direction_probability':None,'decision':'NO_TRADE',
      'execution_permitted':False,'external_requests':0}
    return {**result,'receipt_hash':digest(result)}
