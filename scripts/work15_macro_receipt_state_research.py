"""Receipt-causal ALFRED feature sidecar for isolated model research.

Values are *observed at local receipt*, not attested ALFRED initial vintages.
Never inject into frozen PM/PMN, operation journal or broker path.
"""
import argparse,json
from collections import defaultdict
from pathlib import Path
from decimal import Decimal,InvalidOperation
from datetime import datetime,timezone
from services.trading.bplus.work15.features import SERIES

def build(path,asof=None):
 base={'status':'BLOCKED','mode':'MACRO_RECEIPT_RESEARCH_ONLY','price_source':'LS_DEMO_O3103_ONLY',
  'execution_permitted':False,'model_input_eligible':False,'vintage_verified':False,
  'model_inference_executed':False,'operational_journal_modified':False}
 t=datetime.now(timezone.utc) if asof is None else datetime.fromisoformat(asof.replace('Z','+00:00'))
 if t.tzinfo is None:return {**base,'reason':'ASOF_MUST_BE_TIMEZONE_AWARE'}
 t=t.astimezone(timezone.utc);path=Path(path)
 if not path.is_file():return {**base,'reason':'RECEIPT_LOG_MISSING'}
 grouped=defaultdict(list)
 try:
  with path.open(encoding='utf8') as f:
   for ln in f:
    if not ln.strip():continue
    v=json.loads(ln);sid=v['series']
    if sid not in SERIES:continue
    if v.get('work15_macro_vintage_verified') is not False or v.get('work15_operational_admitted') is not False:
     return {**base,'reason':'UNEXPECTED_RECEIPT_PROVENANCE'}
    at=datetime.fromisoformat(v['received_at_utc'].replace('Z','+00:00')).astimezone(timezone.utc)
    value=Decimal(str(v['observed_value']))
    if not value.is_finite():return {**base,'reason':'NONFINITE_RECEIPT_VALUE'}
    if at<=t:grouped[sid].append((at,str(v['observation_date']),value))
 except (OSError,ValueError,KeyError,TypeError,InvalidOperation):
  return {**base,'reason':'INVALID_RECEIPT_LOG'}
 results={};pending=[];events=[]
 for sid in SERIES:
  seq=sorted(grouped[sid],key=lambda x:x[0])
  if not seq:pending.append(sid);continue
  # Unchanged polling receipts are not artificial release updates.
  changes=[seq[0]]
  for row in seq[1:]:
   if row[1:]!=changes[-1][1:]:changes.append(row)
  at,period,val=changes[-1]
  if len(changes)<2:
   pending.append(sid)
   results[sid]={'value':float(val),'observation_date':period,'latest_change':None,
    'latest_pct_change':None,'unique_states':1,'reason':'NO_PREVIOUS_OBSERVED_STATE'}
   continue
  old=changes[-2][2]
  delta=val-old;pct=max(Decimal('-1'),min(Decimal('1'),delta/old)) if old else None
  results[sid]={'value':float(val),'observation_date':period,'latest_change':float(delta),
   'latest_pct_change':float(pct) if pct is not None else None,'unique_states':len(changes),
   'last_state_received_at':at.isoformat(),
   'kind':'NEW_PERIOD' if changes[-2][1]!=period else 'SAME_PERIOD_REVISION'}
  events.append(sid)
 return {**base,'status':'MACRO_RESEARCH_RECEIPT_STATES',
  'asof_utc':t.isoformat(),'series_available':len(results),
  'series_with_observed_state_changes':len(events),'series_without_state_changes':pending,
  'receipt_state_features':results,
  'interpretation':'Observed local receipt-to-receipt change only; not certified ALFRED vintage PIT.',
  'pm_pmn_blockers':['NO_CERTIFIED_HISTORICAL_FIRST_RECEIPTS',
   'MODEL_REQUIRES_VERIFIED_ASOF_VINTAGE_NOT_LATEST_REVISED_VALUES']}
if __name__=='__main__':
 p=argparse.ArgumentParser()
 p.add_argument('--snapshots',default='data/update_cache/alfred/_work15_research_macro_snapshots.jsonl')
 p.add_argument('--asof')
 a=p.parse_args()
 print(json.dumps(build(a.snapshots,a.asof),indent=2))
