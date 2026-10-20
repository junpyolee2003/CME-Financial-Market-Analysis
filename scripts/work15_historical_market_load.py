"""Read-only load rehearsal of recovered, hash-pinned Work12 market inputs.

Does not retrain, save models, issue orders, or alter running services.
"""
import json
from pathlib import Path
from scripts.work15_work12_source_preflight import audit
from services.trading.bplus.work12.data import load_minute,load_daily

def main():
    root=Path(__file__).resolve().parents[1]
    pre=audit(root)
    if pre['status']!='SOURCE_READY':
        print(json.dumps({'status':'SOURCE_NOT_READY','preflight':pre},indent=2));return 2
    paths={f['file']:f['path'] for f in pre['files']}
    minute,mi=load_minute(paths['market/nq_1min_2022_2025.csv'])
    daily,di=load_daily([paths[f'market/daily_{i}.csv'] for i in (1,2,3)])
    report={'status':'HISTORICAL_MARKET_LOAD_READY','mode':'RESEARCH_ONLY',
            'minute':mi,'daily':di,
            'usable_minute_rows':len(minute),'daily_feature_rows':len(daily),
            'data_sha256_verified':True,
            'limitations':['NQ_CONTINUOUS_ROLL_UNVERIFIED','MINUTE_ET_START_ASSUMPTION',
                           'DAILY_AVAILABILITY_ASSUMPTION','NO_INDEPENDENT_MODEL_APPROVAL'],
            'retraining_started':False,'execution_permitted':False}
    print(json.dumps(report,ensure_ascii=False,indent=2,default=str))
    return 0
if __name__=='__main__':raise SystemExit(main())
