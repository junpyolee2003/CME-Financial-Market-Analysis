"""Compare Work15 live PM macro semantics against ALFRED research receipts.

No model inference, fake vintages, replay imputation, or operational writes.
"""
import argparse,json
from pathlib import Path
from scripts.work15_macro_receipt_feature_bridge import inspect
from services.trading.bplus.work15.features import SERIES
from services.trading.bplus.work15.inference import FrozenModels

def main():
 p=argparse.ArgumentParser()
 p.add_argument('--assets',required=True)
 p.add_argument('--snapshots',default='data/update_cache/alfred/_work15_research_macro_snapshots.jsonl')
 a=p.parse_args()
 receipts=inspect(a.snapshots)
 models=FrozenModels(Path(a.assets))
 bundles=[]
 for path in sorted(models.files):
  if not path.endswith('_outer.joblib') or not path.startswith('work14/models/'):continue
  parts=path.split('/')
  if not any(c.get('work')=='work14' and c.get('group')=='PM' and c.get('fold')==parts[2] and c.get('base_model_key')+'_outer.joblib'==parts[-1] for c in models.cases.values()):continue
  model=models.load(path);names=getattr(model,'columns',getattr(model,'feature_names_in_',[]))
  macros=[str(x) for x in names if str(x).startswith('safe_vintage_')]
  bundles.append({'model_path':path,'macro_columns_required':len(macros),
    'macro_columns_preview':macros[:6]})
 print(json.dumps({'status':'PM_MACRO_SEMANTICS_REVIEW','receipt_series':receipts.get('series_with_receipts',0),
 'pm_base_model_bundles':len(bundles),'example_bundles':bundles[:3],
 'expected_macro_series':list(SERIES),
 'work15_feature_definition':{'v':'last_value_in_receipt_causal_vintage_state',
 'change':'latest_available_state_value_minus_previous_receipt_update_value',
 'pct_change':'change_divided_by_previous_receipt_update_value_clipped_to_minus1_plus1',
 'missing':'0_if_validated_PIT_series_present'},
 'current_research_feature_definition':'latest_revision_value_minus_previous_observation_period_latest_revision_value',
 'definitions_match':False,'receipts_per_series':{
    x['series']:x['receipts'] for x in receipts.get('series',[])},
 'provenance_blockers':['NO_VERIFIED_HISTORICAL_FIRST_RECEIPT',
 'CURRENT_REVISED_VALUE_NOT_A_CERTIFIED_ASOF_RELEASE',
 'ONLY_ONE_RECEIPT_PER_SERIES_SO_NO_RECEIPT_TO_RECEIPT_CHANGE'],
 'next_required':'Future distinct verified ALFRED observation receipts before PM promotion',
 'model_inference_executed':False,'execution_permitted':False,
 'journal_modified':False},indent=2))
if __name__=='__main__':main()
