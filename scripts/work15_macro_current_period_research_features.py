"""Build receipt-causal, UNATTESTED macro research features from ALFRED cache.

Uses first local receipt snapshots for latest values and current ALFRED query
for previous OBSERVATION PERIOD values. These are not previous release vintages,
not Work15 PM features, and must never be promoted to a trading journal.
"""
import argparse,json
from pathlib import Path
import pandas as pd
import numpy as np
from services.trading.bplus.work15.features import SERIES
def run(cache,at=None):
 root=Path(cache)
 snap=root/'_work15_research_macro_snapshots.jsonl'
 calendar=root/'provider_release_calendar.csv'
 base={'mode':'ISOLATED_MACRO_RESEARCH','execution_permitted':False,
 'work15_journal_modified':False,'frozen_model_inference_executed':False,
 'pit_vintage_verified':False,'model_input_eligible':False}
 if not snap.is_file() or not calendar.is_file():return {**base,'status':'BLOCKED','reason':'CACHE_OR_RECEIPTS_MISSING'}
 decision=pd.Timestamp.now(tz='UTC') if at is None else pd.Timestamp(at)
 if decision.tzinfo is None:return {**base,'status':'BLOCKED','reason':'AWARE_ASOF_REQUIRED'}
 decision=decision.tz_convert('UTC')
 readings={}
 with snap.open(encoding='utf-8') as f:
  for line in f:
   if not line.strip():continue
   r=json.loads(line);sid=r.get('series')
   if sid not in SERIES:continue
   received=pd.Timestamp(r['received_at_utc']).tz_convert('UTC')
   if received>decision:continue
   if r.get('work15_operational_admitted') is not False or r.get('work15_macro_vintage_verified') is not False:
    return {**base,'status':'BLOCKED','reason':'SNAPSHOT_PROVENANCE_UNEXPECTED'}
   if sid not in readings or received>pd.Timestamp(readings[sid]['received_at_utc']):
    readings[sid]=r
 frame=pd.read_csv(calendar,dtype={'date':'string','series_id':'string'})
 required={'date','series_id','latest_value'}
 if not required.issubset(frame):return {**base,'status':'BLOCKED','reason':'CALENDAR_SCHEMA_MISSING'}
 results=[]
 for sid in SERIES:
  r=readings.get(sid)
  if not r:continue
  observed=str(r['observation_date'])
  g=frame.loc[(frame.series_id==sid)&(frame.date<observed)].sort_values('date')
  if g.empty:continue
  previous=g.iloc[-1]
  try:
   current=float(r['observed_value']);prev=float(previous['latest_value'])
   if not np.isfinite([current,prev]).all():continue
  except (TypeError,ValueError):continue
  change=current-prev
  pct=change/prev if prev!=0 else None
  results.append({'series':sid,'observation_date':observed,
   'received_at_utc':r['received_at_utc'],'value':current,
   'previous_period_date':str(previous['date']),
   'previous_period_value_from_current_cache':prev,
   'period_change':change,'period_pct_change':pct,
   'comparison_kind':'CROSS_OBSERVATION_PERIOD_CURRENT_QUERY_NOT_VINTAGE_CHANGE'})
 missing=sorted(set(SERIES)-{r['series'] for r in results})
 return {**base,'status':'UNATTESTED_MACRO_RESEARCH_FEATURES' if not missing else 'MACRO_RESEARCH_FEATURES_INCOMPLETE',
 'decision_at_utc':decision.isoformat(),'available_series':len(results),
 'missing_series':missing,'features':results,
 'blockers':['HISTORICAL_VINTAGE_AT_DECISION_NOT_VERIFIED',
 'CURRENT_CACHE_PRIOR_PERIOD_VALUES_NOT_PRIOR_RELEASE_VINTAGES',
 'WORK15_PM_MODEL_MACRO_SEMANTICS_NOT_PROVEN_EQUIVALENT']}
if __name__=='__main__':
 p=argparse.ArgumentParser()
 p.add_argument('--cache',default='data/update_cache/alfred')
 p.add_argument('--asof')
 a=p.parse_args()
 try:out=run(a.cache,a.asof)
 except (ValueError,KeyError,OSError,TypeError) as ex:
  out={'status':'BLOCKED','reason':'MACRO_RESEARCH_INPUT_INVALID','error_class':type(ex).__name__,'execution_permitted':False}
 print(json.dumps(out,indent=2))
