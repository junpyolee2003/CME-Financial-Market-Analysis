"""Raw evidence -> common chronological ML rows; targets stay outside features.

Conditional actual data may be engineered/audited, never relabelled eligible by
this builder. The training runner separately enforces the real Stage1 gate.
"""
from dataclasses import asdict
from datetime import timedelta
from .features import PriceObservation,targets,ordered
from .contract import Cell,timestamp,number
from .news import NewsFact,ScheduledScenario
from .pipeline import build_snapshot
from ..validation import content_hash

def build_dataset(*,nq_5m,mnq_5m,nq_daily=(),external=(),news=(),scenarios=(),horizons=(5,15,60),decision_delay_seconds=0):
    ordered(nq_5m);ordered(mnq_5m)
    if not horizons or any(h not in (5,15,60) for h in horizons):raise ValueError('RESEARCH_HORIZON_REQUIRED')
    if not number(decision_delay_seconds) or not 0<=decision_delay_seconds<300:raise ValueError('FIXED_DECISION_DELAY_REQUIRED')
    observations=[*nq_5m,*mnq_5m,*nq_daily]
    scope='SYNTHETIC_QA_ONLY' if observations and all(p.role=='SYNTHETIC_QA_ONLY' for p in observations) else (
           'REAL_PIT_REVIEWED' if observations and all(p.role=='VERIFIED_PIT' and p.received_at for p in observations) else 'CONDITIONAL')
    labels={str(h):targets(nq_5m,mnq_5m,h) for h in horizons};rows=[]
    for i,p in enumerate(nq_5m):
        if not all(p.close_time in labels[str(h)] for h in horizons):continue
        decision=(timestamp(p.close_time)+timedelta(seconds=decision_delay_seconds)).isoformat()
        # 220 completed 1h bars + boundary buffer. Technical transforms already
        # pin a 220-bar lookback; never scan future price rows at each decision.
        features,_=build_snapshot(decision_time_utc=decision,nq_5m=nq_5m[max(0,i-2660):i+1],nq_daily=nq_daily,
                                  external=external,news=news,scenarios=scenarios,include_input_audit=False)
        # Explicit missing masks remain; absence of required price history excludes
        # training rows, while missing optional macro/news stays visible.
        if features['values']['5m.return1'] is None:continue
        selected={h:{**records[p.close_time],'label_start_utc':p.close_time} for h,records in labels.items()}
        rows.append({'decision_time_utc':decision,'source_scope':scope,'features':features,'labels':selected})
    raw={'nq_5m':[asdict(x) for x in nq_5m],'mnq_5m':[asdict(x) for x in mnq_5m],
         'nq_daily':[asdict(x) for x in nq_daily],'external':[asdict(x) for x in external],
         'news':[asdict(x) for x in news],'scenarios':[asdict(x) for x in scenarios]}
    metadata={'version':'numeric.dataset.v1','source_scope':scope,'input_hash':content_hash(raw),'rows_hash':content_hash(rows),
              'row_count':len(rows),'horizons':list(horizons),'decision_delay_seconds':decision_delay_seconds,
              'training_approval_granted':False,'execution_permitted':False,
              'label_interpretation':'FUTURE_CLOSE_TO_CLOSE_RESEARCH_NOT_EXECUTABLE_FILL',
              'missing_optional_features_are_not_neutral':True}
    return rows,metadata

if __name__=='__main__':
    import argparse,json
    from pathlib import Path
    p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--output',required=True);a=p.parse_args()
    obj=json.loads(Path(a.input).read_text());allowed={'nq_5m','mnq_5m','nq_daily','external','news','scenarios','horizons','decision_delay_seconds'}
    if not set(obj)<=allowed:raise ValueError('UNKNOWN_RAW_DATASET_FIELD')
    for key,cls in [('nq_5m',PriceObservation),('mnq_5m',PriceObservation),('nq_daily',PriceObservation),('external',Cell),('news',NewsFact),('scenarios',ScheduledScenario)]:obj[key]=[cls(**x) for x in obj.get(key,[])]
    rows,metadata=build_dataset(**obj);out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
    (out/'rows.json').write_text(json.dumps(rows,allow_nan=False)+'\n');(out/'manifest.json').write_text(json.dumps(metadata,indent=2)+'\n')
    print(json.dumps(metadata))
