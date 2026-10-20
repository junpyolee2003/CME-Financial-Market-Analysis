"""Use original Work13 historical macro transformation for PMN research-only diagnostics.

These snapshot inputs are NOT actual as-received 2026 macro updates. Work13
historical availability uses assumed dates; do not promote to execution.
"""
from pathlib import Path
import pandas as pd
from services.trading.bplus.work13.data import macro_frame

EXTRA=('DGS10','DGS2','VIXCLS','DTWEXBGS','T10YIE','BAMLH0A0HYM2','DFF','WALCL','VXNCLS','NQ_209742')

def extras_at(asof,repo='.'):
 t=pd.Timestamp(asof)
 if t.tzinfo is None:raise ValueError('AWARE_ASOF_REQUIRED')
 t=t.tz_convert('UTC')
 index=pd.DatetimeIndex([t])
 z,audit=macro_frame(Path(repo),index,snapshot=True)
 fields={}
 for sid in EXTRA:
  for suffix in ('v','change','pct_change','missing'):
   key='macro_'+sid+'_'+suffix
   if key not in z.columns:continue
   val=z[key].iloc[0]
   if pd.notna(val):fields[key]=float(val)
 return fields,{'source':'WORK13_HISTORICAL_ASSUMED_AVAILABILITY_MACRO_FRAME',
  'expected_columns':40,'finite_columns':len(fields),
  'source_details':[x for x in audit if Path(x['source']).stem in EXTRA],
  'historical_receipt_verified':False,'execution_permitted':False}
