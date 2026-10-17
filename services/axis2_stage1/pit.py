"""Reuse of supplied mnq_axis1_pit_join.py with bitemporal state and fail-closed I/O.

Revision availability updates its own observation period. A later revision of
an older month cannot replace the latest published observation month. Publication
history is distinct from an unavailable historical system-receipt log.
"""
from __future__ import annotations
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
import hashlib
import pandas as pd

REQUIRED={'feature_id','value','published_at_utc','available_at_utc','observed_for','source_id','vintage_id','evidence_sha256','pit_class'}


def utc(value):
    value=str(value)
    d=datetime.fromisoformat(value.replace('Z','+00:00'))
    if d.tzinfo is None or d.utcoffset().total_seconds()!=0:
        raise ValueError('UTC_ANNOTATION_REQUIRED')
    return d


def validate_events(events,registry):
    if not REQUIRED.issubset(events.columns):raise ValueError('MISSING_PIT_PROVENANCE')
    if events.empty:raise ValueError('NO_PIT_EVENTS')
    rows=[];seen={}
    for r in events.to_dict('records'):
        if any(pd.isna(r[k]) or not str(r[k]).strip() for k in REQUIRED):raise ValueError('MISSING_PIT_EVIDENCE')
        key=r['feature_id'];policy=registry.get(key)
        if not policy or policy['pit_class']!='PIT_READY' or r['pit_class']!='PIT_READY':raise ValueError('FEATURE_NOT_APPROVED')
        value=float(r['value'])
        if not isfinite(value):raise ValueError('INVALID_FEATURE_VALUE')
        published,available=utc(r['published_at_utc']),utc(r['available_at_utc'])
        if available<published:raise ValueError('AVAILABILITY_PRECEDES_PUBLICATION')
        if r['source_id']!=policy['source_id'] or r['evidence_sha256'] not in policy['evidence_sha256']:
            raise ValueError('UNREGISTERED_EVIDENCE')
        observed=datetime.strptime(str(r['observed_for']),'%Y-%m-%d').date()
        if observed>published.date():raise ValueError('UNPUBLISHED_OBSERVATION_PERIOD')
        identity=(key,observed,available)
        # The same timestamp/value is not sufficient to establish the same
        # vintage. Otherwise differently signed/changed source files can
        # silently overwrite a previously seen historical observation.
        identity_evidence=(value,str(r['vintage_id']),str(r['evidence_sha256']),
                           str(r['published_at_utc']),str(r['source_id']),
                           str(r['pit_class']))
        if identity in seen and seen[identity]!=identity_evidence:
            raise ValueError('CONFLICTING_SIMULTANEOUS_VINTAGE_PROVENANCE')
        seen[identity]=identity_evidence
        rows.append({**r,'value':value,'_published':published,'_available':available,'_observed':observed})
    return sorted(rows,key=lambda r:(r['_available'],r['feature_id'],r['_observed'],r['vintage_id']))


def join_frame(prices,events,registry):
    rows=validate_events(events,registry)
    if 'decision_time_utc' not in prices:raise ValueError('INVALID_PRICE_SCHEMA')
    stamps=[utc(t) for t in prices['decision_time_utc']]
    if any(b<=a for a,b in zip(stamps,stamps[1:])):raise ValueError('PRICE_TIMES_NOT_STRICTLY_ORDERED')
    names=sorted({r['feature_id'] for r in rows})
    if any(c.startswith('axis1__') for c in prices):raise ValueError('FEATURE_COLUMN_COLLISION')
    state={name:{} for name in names};i=0;result=[];missing={n:0 for n in names};cells=0
    for price,t in zip(prices.to_dict('records'),stamps):
        while i<len(rows) and rows[i]['_available']<=t:
            r=rows[i];state[r['feature_id']][r['_observed']]=r;i+=1
        row=dict(price);attached=0
        for name in names:
            stem='axis1__'+name
            last=state[name].get(max(state[name])) if state[name] else None
            age=(t-last['_available']).total_seconds() if last else None
            usable=last is not None and age<=registry[name]['max_age_days']*86400
            row[stem]=last['value'] if usable else None
            row[stem+'__missing']=not usable
            for suffix,source in [('available_at_utc','available_at_utc'),('published_at_utc','published_at_utc'),
                                  ('observed_for','observed_for'),('source_id','source_id'),('vintage_id','vintage_id'),('evidence_sha256','evidence_sha256')]:
                row[stem+'__'+suffix]=last[source] if usable else None
            row[stem+'__age_seconds']=age if usable else None
            if usable:
                if last['_available']>t:raise AssertionError('FUTURE_INFORMATION_LEAK')
                attached+=1;cells+=1
            else:missing[name]+=1
        row.update(axis1_features_attached=attached>0,axis1_nonmissing_features=attached,
                   research_approved=False,execution_permitted=False)
        result.append(row)
    joined=pd.DataFrame(result)
    return joined,{'price_rows':len(prices),'eligible_feature_count':len(names),'nonmissing_feature_cells':cells,
                   'rows_with_real_axis1':int((joined.axis1_nonmissing_features>0).sum()),'missing_by_feature':missing,
                   'future_feature_violations':0,'availability_scope':'PUBLICATION_HISTORY_NOT_HISTORICAL_SYSTEM_RECEIPT',
                   'status':'REAL_AXIS1_JOIN_CONDITIONAL_MNQ_CLOCK','research_approved':False,'execution_permitted':False}


def join(prices,features,out,*,registry):
    result,report=join_frame(pd.read_csv(prices),pd.read_csv(features),registry)
    result.to_csv(out,index=False,float_format='%.12g',lineterminator='\n')
    report['output_sha256']=hashlib.sha256(Path(out).read_bytes()).hexdigest()
    return report
