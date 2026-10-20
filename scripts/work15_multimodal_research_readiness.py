"""Read-only four-family Work15 model readiness from existing research receipts.

o3103-only price; Telegram receipt-causal news; ALFRED last observed macro.
Absent macro updates preserve the last value, never invent a change/PIT vintage.
No model orders, operational observation posts, or model fitting.
"""
import argparse,json
from datetime import datetime,timezone
from scripts.work15_macro_receipt_state_research import build
from services.trading.bplus.work15.features import SERIES

def report(path,asof=None):
 macro=build(path,asof)
 states=macro.get('receipt_state_features',{})
 available={sid:states[sid]['value'] for sid in SERIES if sid in states}
 latest={sid:states[sid].get('latest_change') for sid in available}
 missing=[sid for sid in SERIES if sid not in available]
 return {'status':'O3103_MULTIMODAL_READINESS_RESEARCH',
  'price_source':'LS_DEMO_O3103_ONLY','news_source':'TELEGRAM_RECEIPT_CAUSAL',
  'macro_source':'ALFRED_LOCAL_RECEIPTS','macro_last_known_values':available,
  'macro_series_available':len(available),'macro_series_missing':missing,
  'macro_observed_changes':macro.get('series_with_observed_state_changes',0),
  'macro_change_features_known':sum(x is not None for x in latest.values()),
  'macro_on_no_update':'KEEP_LAST_OBSERVED_VALUE',
  'macro_first_receipt_change':'UNKNOWN_NOT_ZERO',
  'pm_pmn_frozen_inference_admitted':False,
  'reason':'HISTORICAL_VINTAGE_AND_RECEIPT_STATE_SEMANTICS_UNATTESTED',
  'execution_permitted':False,'operational_journal_modified':False,
  'training_performed':False}
if __name__=='__main__':
 p=argparse.ArgumentParser()
 p.add_argument('--snapshots',default='data/update_cache/alfred/_work15_research_macro_snapshots.jsonl')
 p.add_argument('--asof')
 a=p.parse_args()
 print(json.dumps(report(a.snapshots,a.asof),indent=2))
