"""One explicit raw-envelope -> numeric snapshot entrypoint. Local files only.

External collection retains Axis1's existing collectors; their descriptive/current
outputs are NOT silently granted historical receipt or PIT eligibility here.
"""
from dataclasses import asdict
from .contract import Cell,snapshot,DICTIONARY
from .features import PriceObservation,feature_row
from .news import NewsFact,ScheduledScenario,news_cells,scenario_cells
from ..validation import content_hash

def build_snapshot(*,decision_time_utc,nq_5m=(),nq_daily=(),external=(),news=(),scenarios=()):
    numeric_news,news_audit=news_cells(news,decision_time_utc)
    result=feature_row(nq_5m,decision_time_utc,[*external,*numeric_news,*scenario_cells(scenarios,decision_time_utc)],daily=nq_daily)
    # Resolver/extractor versions and source document hashes travel with the features.
    data={k:v for k,v in result.items() if k!='feature_vector_hash'}
    data['news_audit']=news_audit
    data['input_snapshot_hash']=content_hash({'nq_5m':[asdict(x) for x in nq_5m], 'nq_daily':[asdict(x) for x in nq_daily],
        'external':[asdict(x) for x in external],'news':[asdict(x) for x in news],'scenarios':[asdict(x) for x in scenarios]})
    # No future record bytes in the effective snapshot hash: future arrivals must
    # not change an earlier decision. Full immutable input envelope hash is audit-only.
    audit_hash=data.pop('input_snapshot_hash')
    return {**data,'feature_vector_hash':content_hash(data)},audit_hash

def from_envelope(envelope):
    allowed={'decision_time_utc','nq_5m','nq_daily','external','news','scenarios'}
    if not set(envelope)<=allowed:raise ValueError('UNKNOWN_ENVELOPE_FIELDS_NO_ACTION_TEXT_ALLOWED')
    return build_snapshot(decision_time_utc=envelope['decision_time_utc'],
        nq_5m=[PriceObservation(**x) for x in envelope.get('nq_5m',[])],nq_daily=[PriceObservation(**x) for x in envelope.get('nq_daily',[])],
        external=[Cell(**x) for x in envelope.get('external',[])],news=[NewsFact(**x) for x in envelope.get('news',[])],
        scenarios=[ScheduledScenario(**x) for x in envelope.get('scenarios',[])])

if __name__=='__main__':
    import argparse,json
    from pathlib import Path
    p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--output',required=True);a=p.parse_args()
    s,raw_hash=from_envelope(json.loads(Path(a.input).read_text()))
    Path(a.output).write_text(json.dumps({'snapshot':s,'raw_envelope_hash':raw_hash},indent=2,allow_nan=False)+'\n')
    print(json.dumps({'feature_vector_hash':s['feature_vector_hash'],'observed_features':sum(not m for m in s['missing_mask'].values()),'execution_permitted':False}))
