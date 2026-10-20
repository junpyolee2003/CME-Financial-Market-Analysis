"""Inspect 10 additional Work13 PMN macro sources in existing repository.

Historical caches are latest-revised, not certified receipt-causal vintages.
Research diagnostics only; never feed returned values to an order model.
"""
import argparse,json
from pathlib import Path
import pandas as pd
import numpy as np
FRED=('DGS10','DGS2','VIXCLS','DTWEXBGS','T10YIE','BAMLH0A0HYM2','DFF')
OTHER=('WALCL','VXNCLS','NQ_209742')
def run(root,asof):
 root=Path(root);t=pd.Timestamp(asof)
 if t.tzinfo is None:raise ValueError('AWARE_ASOF_REQUIRED')
 t=t.tz_convert('UTC')
 rows=[]
 for sid in FRED+OTHER:
  if sid in FRED:path=root/'data/raw/fred'/f'{sid}.csv'
  elif sid=='NQ_209742':path=root/'data/raw/cftc/tff/NQ_209742.csv'
  else:path=root/'data/raw/nq'/f'{sid}.csv'
  item={'series':sid,'path':str(path),'source_kind':'HISTORICAL_CACHE_REVISED_NOT_PIT'}
  if not path.is_file():
   rows.append({**item,'status':'MISSING_FILE'});continue
  try:
   frame=pd.read_csv(path,low_memory=False)
   date_col='Report_Date_as_YYYY-MM-DD' if sid=='NQ_209742' else 'date'
   # Conservative research lag only, NOT a verified publication timestamp.
   delay=pd.Timedelta(days=4 if sid=='NQ_209742' else 1)
   dates=pd.to_datetime(frame[date_col],errors='coerce',utc=True)+delay
   valid=frame.loc[dates<=t]
   if valid.empty:
    rows.append({**item,'status':'NO_PRIOR_ROWS'});continue
   end=pd.to_datetime(valid[date_col],errors='coerce',utc=True).max()
   rows.append({**item,'status':'CACHE_ROWS_PRESENT',
     'rows_asof_assumed_lag':len(valid),'last_observation_date':end.date().isoformat(),
     'assumed_lag_days':int(delay.days),
     'model_feature_values_provided':False})
  except (ValueError,KeyError,TypeError,OSError) as e:
   rows.append({**item,'status':'UNREADABLE','error_type':type(e).__name__})
 return {'status':'EXTRA_PMN_HISTORICAL_SOURCE_INVENTORY',
 'asof_utc':t.isoformat(),'source_count':len(rows),
 'present_count':sum(v['status']=='CACHE_ROWS_PRESENT' for v in rows),
 'sources':rows,'price_source_latest':'LS_DEMO_O3103_ONLY',
 'historical_release_times_verified':False,'model_features_admitted':False,
 'model_inference_executed':False,'execution_permitted':False}
if __name__=='__main__':
 p=argparse.ArgumentParser()
 p.add_argument('--root',default='.')
 p.add_argument('--asof',default='2026-10-20T15:15:00+00:00')
 a=p.parse_args()
 print(json.dumps(run(a.root,a.asof),indent=2))
