"""Inspect receipt-causal ALFRED macro research snapshots, without live admission.

Observed values can be revised and are not certified first-vintage PIT. This
routine deliberately refuses to fabricate prior change features or inject
data into Work15 shadow ledger.
"""
import argparse,json
from collections import defaultdict
from pathlib import Path
import pandas as pd
from services.trading.bplus.work15.features import SERIES

def inspect(path):
 base={'mode':'RESEARCH_ONLY','execution_permitted':False,
       'work15_journal_modified':False,'pm_model_inference_executed':False,
       'historical_vintage_verified':False,'current_value_not_historical_pit':True}
 path=Path(path)
 if not path.is_file():return {**base,'status':'WAITING_FOR_RECEIPT_SNAPSHOTS','reason':'NO_SNAPSHOT_FILE'}
 groups=defaultdict(list);bad=0
 with path.open(encoding='utf-8') as f:
  for i,line in enumerate(f,1):
   if not line.strip():continue
   try:
    v=json.loads(line);sid=v['series']
    received=pd.Timestamp(v['received_at_utc'])
    if sid not in SERIES or received.tzinfo is None or not pd.notna(float(v['observed_value'])):
     bad+=1;continue
    if v.get('work15_macro_vintage_verified') is not False or v.get('work15_operational_admitted') is not False:
     bad+=1;continue
    groups[sid].append(v)
   except (ValueError,KeyError,TypeError,json.JSONDecodeError):bad+=1
 rows=[]
 for sid in SERIES:
  observations=sorted(groups[sid],key=lambda x:x['received_at_utc'])
  if not observations:continue
  latest=observations[-1];old=observations[-2] if len(observations)>=2 else None
  same_period=bool(old and old['observation_date']==latest['observation_date'])
  delta=(float(latest['observed_value'])-float(old['observed_value'])) if old else None
  rows.append({'series':sid,'observation_date':latest['observation_date'],
   'last_received_utc':latest['received_at_utc'],'latest_observed_value':float(latest['observed_value']),
   'receipts':len(observations),'previous_receipt_delta':delta,
   'change_kind':('REVISED_SAME_PERIOD' if same_period and delta else
                  'NEW_OBSERVATION_PERIOD' if old and not same_period else
                  'UNCHANGED' if old else 'FIRST_RECEIPT_ONLY'),
   'feature_v_change_is_not_authorized':True})
 missing=sorted(set(SERIES)-{z['series'] for z in rows})
 return {**base,'status':'MACRO_RESEARCH_SNAPSHOTS_READY' if not missing and bad==0 else 'MACRO_RESEARCH_INCOMPLETE',
  'series_with_receipts':len(rows),'missing_series':missing,'invalid_lines':bad,
  'asof_utc':max((z['last_received_utc'] for z in rows),default=None),
  'series':rows,'model_admission_blockers':['HISTORICAL_FIRST_RECEIPT_NOT_VERIFIED',
  'ALFRED_REVISED_VALUE_NOT_ASOF_VINTAGE',
  'PM_MACRO_CHANGE_REQUIRES_VINTAGE_SEQUENCE']}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--snapshots',default='data/update_cache/alfred/_work15_research_macro_snapshots.jsonl')
 a=p.parse_args();print(json.dumps(inspect(a.snapshots),indent=2))
