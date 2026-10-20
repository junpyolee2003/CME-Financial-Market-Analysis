"""Prepare 44 frozen PM macro fields from causal local ALFRED receipts, research only.

Unknown first receipt changes remain null. No false vintage verification,
no model invocation, no ledger writes or broker actions.
"""
import argparse,json,math
from scripts.work15_macro_receipt_state_research import build
from services.trading.bplus.work15.features import SERIES

def prepare(path,asof=None):
 src=build(path,asof)
 state=src.get('receipt_state_features',{})
 fields={};missing=[]
 for sid in SERIES:
  v=state.get(sid)
  prefix='safe_vintage_'+sid+'_'
  if v is None:
   fields.update({prefix+k:None for k in ('v','change','pct_change','missing')})
   missing.extend([prefix+k for k in ('v','change','pct_change','missing')])
   continue
  fields[prefix+'v']=v['value']
  for name,lookup in (('change','latest_change'),('pct_change','latest_pct_change')):
   value=v.get(lookup)
   fields[prefix+name]=value
   if value is None or not math.isfinite(float(value)):missing.append(prefix+name)
  # Do not set missing=0: that would assert PIT-verified presence.
  fields[prefix+'missing']=None
  missing.append(prefix+'missing')
 return {'status':'PM_44_COLUMN_RESEARCH_STAGING','source':'ALFRED_LOCAL_RECEIPTS',
  'feature_count':len(fields),'known_numeric_columns':len(fields)-len(missing),
  'unresolved_columns':missing,'features':fields,
  'last_known_value_policy':'CARRY_FORWARD_WITHOUT_BACKDATING',
  'research_feature_semantics':'OBSERVED_RECEIPT_STATES_NOT_ATTESTED_HISTORICAL_VINTAGES',
  'pm_pmn_model_inference_executed':False,'model_input_eligible':False,
  'execution_permitted':False,'operational_journal_modified':False}
if __name__=='__main__':
 p=argparse.ArgumentParser()
 p.add_argument('--snapshots',default='data/update_cache/alfred/_work15_research_macro_snapshots.jsonl')
 p.add_argument('--asof')
 a=p.parse_args()
 print(json.dumps(prepare(a.snapshots,a.asof),indent=2))
