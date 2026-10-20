"""Read-only status of existing ALFRED provider cache and macro research provenance."""
import argparse,json
from pathlib import Path
import pandas as pd
from services.trading.bplus.work15.features import SERIES

def check(root):
 base={'execution_permitted':False,'operational_journal_written':False,
       'historical_first_receipts_verified':False,'macro_model_admitted':False}
 p=Path(root)/'_status.csv'
 q=Path(root)/'provider_release_calendar.csv'
 if not p.is_file() or not q.is_file():
  return {**base,'status':'ALFRED_CACHE_MISSING'}
 status=pd.read_csv(p)
 provider=pd.read_csv(q)
 ok=set(status.loc[status.status=='ok','series_id'])
 covered=set(provider.series_id.dropna().astype(str))
 missing=sorted(set(SERIES)-ok.intersection(covered))
 details=[]
 for sid in SERIES:
  g=provider.loc[provider.series_id==sid]
  if g.empty:
   details.append({'series':sid,'rows':0});continue
  v=g.sort_values('date').iloc[-1]
  details.append({'series':sid,'rows':len(g),'latest_observation_date':str(v['date']),
   'first_release_date':str(v['first_release_date']),
   'first_release_value':None if pd.isna(v['first_release_value']) else float(v['first_release_value']),
   'source_calendar_not_receipt':True})
 return {**base,'status':'ALFRED_CACHE_COMPLETE_RESEARCH_ONLY' if not missing else 'ALFRED_CACHE_INCOMPLETE',
  'successful_series':len(ok.intersection(SERIES)), 'missing_series':missing,
  'provider_calendar_rows':len(provider),'series':details,
  'critical_note':'Historical ALFRED release dates and latest-retrieval timestamps are not verified first-receipt PIT timestamps.'}

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--cache',default='data/update_cache/alfred');a=p.parse_args()
 print(json.dumps(check(a.cache),indent=2))
