"""Reuse gold's normalized/classified NewsItem, not its accounts or alert worker.

Upstream: gold@63db5c540d0aab64505fc61ce447ce2143c4380a macro-terminal.
The existing classifier's importance/confidence remain editorial features.
"""
import json,re,hashlib
from dataclasses import asdict,replace
from datetime import timedelta
from pathlib import Path
from ..quant.contract import timestamp,number
from ..quant.news import NewsFact,news_cells
from ..validation import content_hash
UPSTREAM='63db5c540d0aab64505fc61ce447ce2143c4380a'
VERSION='gold.newsitem.bridge.v1'
ASSET_MAP={'NASDAQ':'NQ','GOLD':'GC','SILVER':'SI','WTI':'CL','NATGAS':'NG','DXY':'DXY','UST2Y':'UST2Y','UST10Y':'UST10Y','SP500':'ES','BRENT':'BRENT','COPPER':'HG','COMMODITIES':'COMMODITIES'}
FIELDS={'exportVersion','id','sourceId','externalId','sourceUrl','bodyHash','headline','publishedAt','receivedAt','classifiedAt','storedAt','pushedAt',
        'importanceScore','confidence','sourceReliability','assets','categories','countries','direction','eventType','duplicateGroupId','telegramVerified',
        'originMode','recoveredAt','revision','correctedAt','revisionHistory','exportedAt','upstreamCommit'}
REQUIRED={'sourceId','externalId','sourceUrl','bodyHash','headline','publishedAt','receivedAt','assets','categories','direction','eventType','duplicateGroupId'}

def normalize(row):
    if not isinstance(row,dict) or set(row)-FIELDS:raise ValueError('UNKNOWN_EXPORT_FIELDS_OR_SECRET_MATERIAL')
    if not REQUIRED<=row.keys():raise ValueError('MISSING_NEWS_EXPORT_FIELDS')
    if row['sourceId'] not in ('WalterBloomberg','FinancialJuice'):raise ValueError('UNAUTHORIZED_CHANNEL')
    if not re.fullmatch(r'[1-9]\d*',str(row['externalId'])):raise ValueError('MESSAGE_ID_REQUIRED')
    if row['sourceUrl']!=f"https://t.me/{row['sourceId']}/{row['externalId']}":raise ValueError('MESSAGE_URL_MISMATCH')
    if not re.fullmatch('[a-f0-9]{64}',row['bodyHash']):raise ValueError('BODY_SHA256_REQUIRED')
    for key in ('publishedAt','receivedAt','classifiedAt','storedAt','pushedAt','recoveredAt','correctedAt','exportedAt'):
        if row.get(key) is not None:row={**row,key:timestamp(row[key]).isoformat()}
    # Source-local clock ordering must be plausible before any news becomes a
    # research feature. Do not repair inconsistent clocks using export time.
    pairs = (('publishedAt', 'receivedAt'), ('receivedAt', 'classifiedAt'),
             ('classifiedAt', 'storedAt'), ('storedAt', 'pushedAt'))
    for earlier, later in pairs:
        if row.get(earlier) is not None and row.get(later) is not None:
            if later == 'pushedAt' and row.get('receivedAt') and timestamp(row[later]) < timestamp(row['receivedAt']):
                continue  # Previous version push is not proof of this revision's delivery.
            if timestamp(row[later]) < timestamp(row[earlier]):
                raise ValueError('NEWS_CLOCK_ORDER_INVALID')
    if row.get('correctedAt') is not None and row.get('receivedAt') is not None:
        if timestamp(row['correctedAt']) < timestamp(row['receivedAt']):
            raise ValueError('NEWS_CORRECTION_CLOCK_INVALID')
    for key in ('importanceScore','confidence','sourceReliability'):
        v=row.get(key)
        if v is not None and (not number(v) or not 0<=v<=100):raise ValueError('EDITORIAL_SCORE_RANGE')
    for key in ('assets','categories','countries','direction'):
        if key in row and not isinstance(row[key],list):raise ValueError('TYPED_TAG_ARRAY_REQUIRED')
    if any(asset not in ASSET_MAP for asset in row['assets']):raise ValueError('UNKNOWN_ASSET_MAPPING')
    for impact in row['direction']:
        if not isinstance(impact,dict) or set(impact)-{'asset','direction','confidence','basis'} or impact.get('direction') not in ('bullish','bearish','uncertain'):raise ValueError('INVALID_DIRECTION_FEATURE')
    rev=row.get('revision',0)
    if type(rev) is not int or rev<0 or (rev>0 and not row.get('correctedAt')):raise ValueError('EDIT_REVISION_TIME_REQUIRED')
    source_times=[row.get(k) for k in ('publishedAt','receivedAt','classifiedAt','storedAt','recoveredAt','correctedAt')]
    # Existing DB does not certify live-vs-backfill or revision history. Do not infer them.
    available=max((timestamp(t) for t in source_times if t is not None),default=None).isoformat() if row.get('receivedAt') is not None and row.get('classifiedAt') is not None else None
    return {**row,'revision':rev,'available_at':available,'originMode':row.get('originMode','UNKNOWN'),
            'revisionHistory':row.get('revisionHistory','UNKNOWN_REVISION_HISTORY'),'mappedAssets':[ASSET_MAP[a] for a in row['assets']],
            'record_hash':content_hash(row),'upstreamCommit':row.get('upstreamCommit',UPSTREAM)}

def claim_signature(row):
    # Gold dedup.ts guards numbers, negation, countries and directions; retain
    # those boundaries even when consuming a mutable upstream duplicateGroupId.
    text=row['headline'].lower()
    return content_hash({'numbers':sorted(re.findall(r'[+-]?\d+(?:\.\d+)?',text)),
        'negation':bool(re.search(r'\b(no|not|denies|denied|false)\b',text)),
        'countries':sorted(row.get('countries',[])),
        'tenor':sorted(re.findall(r'\b(core|mom|yoy)\b',text)),
        'direction':sorted((d.get('asset'),d.get('direction')) for d in row['direction'])})

class GoldArchive:
    def __init__(self,rows):
        self.rows=[];self.rejected=[];by_key={}
        for raw in rows:
            try:r=normalize(raw)
            except (ValueError,TypeError,KeyError) as exc:self.rejected.append({'reason':str(exc),'input_hash':content_hash(raw)});continue
            key=(r['sourceId'],str(r['externalId']),r['revision']);by_key.setdefault(key,[]).append(r)
        for key,variants in sorted(by_key.items()):
            by_body={}
            for v in variants:by_body.setdefault(v['bodyHash'],[]).append(v)
            if len(by_body)>1:self.rejected.append({'reason':'UNKNOWN_EDIT_HISTORY_CONFLICT','sourceId':key[0],'messageId':key[1]})
            # Preserve immutable earlier receipts. An unknown later edit only
            # invalidates the message from that edit's availability onward.
            for copies in by_body.values():
                self.rows.append(min(copies,key=lambda v:(timestamp(v['available_at']) if v['available_at'] else timestamp('9999-01-01T00:00:00Z'),v['record_hash'])))
        self.rows.sort(key=lambda r:(r['available_at'] or '9999',r['sourceId'],str(r['externalId']),r['revision']))
    def at(self,asof):
        now=timestamp(asof);visible={};by_message={}
        for r in self.rows:
            if r['available_at'] is None or timestamp(r['available_at'])>now or timestamp(r['publishedAt'])>now:continue
            if now-timestamp(r['publishedAt'])>timedelta(days=1):continue
            key=(r['sourceId'],str(r['externalId']));by_message.setdefault(key,[]).append(r)
        for key,candidates in by_message.items():
            revision=max(r['revision'] for r in candidates);latest=[r for r in candidates if r['revision']==revision]
            if len({r['bodyHash'] for r in latest})>1:continue
            visible[key]=min(latest,key=lambda r:(r['available_at'],r['record_hash']))
        groups={}
        for r in visible.values():
            key=r['duplicateGroupId'];groups.setdefault(key,[]).append(r)
        facts=[];event_records=[];editorial=[]
        for group,items in sorted(groups.items()):
            # A downstream event merge is only known once the corresponding
            # source items were classified; updatedAt is never used as receipt.
            anchor=min(items,key=lambda r:(timestamp(r['publishedAt']),r['record_hash']))
            near=[r for r in items if abs((timestamp(r['publishedAt'])-timestamp(anchor['publishedAt'])).total_seconds())<=2700]
            for item in items:
                if item not in near: # Same upstream id outside its 45m anchor window is a separate observation.
                    facts.extend(self._fact_group(group+':'+item['record_hash'][:12],[item])[0])
            part,record=self._fact_group(group,near);facts.extend(part);event_records.append(record)
            editorial.extend(near)
        cells,audit=news_cells(facts,asof);values={}
        latest=max((r['available_at'] for r in visible.values()),default=None)
        actual_receipt=min((r['receivedAt'] for r in visible.values() if r.get('receivedAt')),default=None)
        for cell in cells:
            d=asdict(cell);d.update(value=cell.value,received_at=actual_receipt,available_at=max(cell.available_at,latest),
                                   source='gold.NewsItem/'+UPSTREAM,transform_version=VERSION,role='RETROSPECTIVE_NOT_PIT_VERIFIED',
                                   status='UNKNOWN_REVISION_OR_ACQUISITION_HISTORY',observation_time=cell.observed_at,
                                   availability_basis='MAX_PUBLISHED_RECEIVED_CLASSIFIED_STORED_RECOVERED_CORRECTED')
            values[cell.name]=d
        if editorial:
            for attr,suffix in [('importanceScore','editorial_importance'),('confidence','editorial_confidence')]:
                observed=[r[attr] for r in editorial if r.get(attr) is not None]
                if observed:
                    n='retrospective.news.'+suffix
                    values[n]={'name':n,'value':max(observed)/100,'observation_time':latest,'published_at':None,'received_at':actual_receipt,'available_at':latest,
                               'source':'gold.NewsItem/'+UPSTREAM,'source_hash':content_hash([r['record_hash'] for r in editorial]),'revision':'ASOF_ITEMS',
                               'transform_version':VERSION,'availability_basis':'ASOF_CLASSIFICATION_OUTPUT','role':'RETROSPECTIVE_NOT_PIT_VERIFIED',
                               'status':'EDITORIAL_HEURISTIC_NOT_CALIBRATED_PROBABILITY'}
        return values,{'events':event_records,'news_cells_audit':audit,'live_connected':False,'validated_probability':None}
    def _fact_group(self,group,items):
        if not items:return [],{}
        strongest=max(items,key=lambda r:(r.get('importanceScore') or -1,r['record_hash']))
        directions={d['direction'] for r in items for d in r['direction'] if d.get('asset')=='NASDAQ'}
        conflicting=len({claim_signature(r) for r in items})>1
        direction=None if conflicting or len(directions)!=1 or 'uncertain' in directions else (1. if 'bullish' in directions else -1.)
        event=strongest['eventType'];kind='MACRO' if any(s in event for s in ('FED','FOMC','INFLATION','EMPLOYMENT','GROWTH','RATE','MACRO')) else ('EARNINGS' if 'EARNINGS' in event else 'OTHER')
        at=max(r['available_at'] for r in items);pub=min(r['publishedAt'] for r in items);received=min(r['receivedAt'] for r in items)
        # Consolidate only one independent event. Conflicting claims remain in
        # provenance and lose direction; they are not additive bullish evidence.
        f=NewsFact(group,content_hash([r['bodyHash'] for r in items]),'GOLD_CANONICAL_EXPORT',pub,received,VERSION,'gold.anchor45m.guarded.v1',kind,
                   relevance=1. if any('NASDAQ' in r['assets'] for r in items) else None,direction_score=direction,role='UNVERIFIED')
        return [f],{'event_id':group,'articles':len(items),'sources':sorted({r['sourceId'] for r in items}),'conflict':conflicting,
                    'available_at':at,'assets':sorted({a for r in items for a in r['mappedAssets']}),
                    'originModes':sorted({r['originMode'] for r in items}),'revisionHistory':sorted({r['revisionHistory'] for r in items}),
                    'item_lineage':[{k:r.get(k) for k in ('record_hash','bodyHash','publishedAt','receivedAt','classifiedAt','storedAt','pushedAt','recoveredAt','correctedAt','sourceUrl')} for r in items]}
    def status(self):
        return {'version':VERSION,'upstream_commit':UPSTREAM,'input_rows':len(self.rows),'rejected':self.rejected,
                'live_connected':False,'database_connected':False,'external_alerts_sent':0,'execution_permitted':False,
                'unknown_acquisition_rows':sum(r['originMode']=='UNKNOWN' for r in self.rows),
                'unknown_revision_rows':sum(r['revisionHistory']=='UNKNOWN_REVISION_HISTORY' for r in self.rows)}

def read_jsonl(path):
    with Path(path).open(encoding='utf-8-sig') as f:return GoldArchive([json.loads(line) for line in f if line.strip()])

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--input');p.add_argument('--asof',required=True);p.add_argument('--output',required=True);args=p.parse_args()
    archive=read_jsonl(args.input) if args.input else GoldArchive([]);values,audit=archive.at(args.asof)
    result={'status':archive.status(),'values':values,'audit':audit,'feature_hash':content_hash(values),'execution_permitted':False}
    Path(args.output).write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    print(json.dumps({'input_rows':len(archive.rows),'observed_features':len(values),'feature_hash':result['feature_hash'],'live_connected':False}))
