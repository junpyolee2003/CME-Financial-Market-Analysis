"""Frozen Work14 P model research inference on o3103-only archived+staged price.

No OVC crosschecks. No live signals, execution, model fitting or DB writes.
"""
import argparse,json
from pathlib import Path
import numpy as np,pandas as pd
from scripts.work15_o3103_research_feature_bridge import read_bridge
from services.trading.bplus.work15.features import minute_features
from services.trading.bplus.work12.data import resample_complete
from services.trading.bplus.work15.inference import FrozenModels
from scripts.work15_o3103_daily_research_context import attach_daily_context

def run(history,chart,assets):
 base={'status':'BLOCKED','mode':'O3103_FROZEN_P_RESEARCH','price_source':'LS_DEMO_O3103_ONLY',
       'ovc_agreement_required':False,'execution_permitted':False,
       'operational_journal_modified':False,'model_inference_executed':False}
 z,meta=read_bridge(history,chart)
 if z is None:return {**base,**meta}
 zseg=z.assign(segment=(z.index.to_series().diff()!=pd.Timedelta(minutes=1)).cumsum().to_numpy())
 m15=resample_complete(zseg,15)
 if m15.empty:return {**base,**meta,'reason':'NO_COMPLETE_M15'}
 group=(m15.index.to_series().diff()!=pd.Timedelta(minutes=15)).cumsum()
 trailing=int((group==group.iloc[-1]).sum())
 # Do not impose an arbitrary 35-bar admission gate; the existing
 # technical feature warm masks and finite model-input checks still apply.
 # Missing bars remain missing, never padded or synthesized.
 x=minute_features(z)
 x=x[(x.index.minute%15==0)&x.warm]
 if x.empty:return {**base,**meta,'reason':'NO_PRICE_FEATURE_ROW'}
 at=x.index[-1]
 if at!=m15.index[-1]:return {**base,**meta,'reason':'FEATURE_NOT_AT_LAST_COMPLETE_M15',
                                'feature_at':at.isoformat(),'last_complete_m15':m15.index[-1].isoformat()}
 row,daily_meta=attach_daily_context(x.iloc[[-1]].copy())
 row['archive_any']=False
 row['document']=''
 row['regime_id']=((row.own_trend20.abs()>.02).astype(int)+2*(row.own_vol20>.015).astype(int))
 models=FrozenModels(assets)
 candidates=[(cid,c) for cid,c in sorted(models.cases.items())
  if c.get('work')=='work14' and c.get('group')=='P'
     and c.get('effective_variant')=='minute_only']
 failures=[]
 for cid,c in candidates:
  rel=f"work14/models/{c['fold']}/{c['base_model_key']}_outer.joblib"
  if rel not in models.files:continue
  estimator=models.load(rel)
  names=getattr(estimator,'columns',None)
  if names is None:names=getattr(estimator,'feature_names_in_',None)
  if names is None:continue
  names=list(names)
  missing=[k for k in names if k not in row.columns]
  invalid=[k for k in names if k in row.columns and not
           np.isfinite(pd.to_numeric(row[k],errors='coerce').to_numpy(dtype=float)).all()]
  if missing or invalid:
   failures.append({'case_id':cid,'reason':'FEATURE_INCOMPATIBLE','missing':missing[:8],'invalid':invalid[:8]})
   continue
  try:
   pred=np.asarray(models.predict(cid,row),dtype=float)
   if pred.shape[0]!=1 or not np.isfinite(pred).all():raise ValueError('INVALID_PREDICTION')
   return {**base,**meta,'status':'FROZEN_WORK14_P_O3103_RESEARCH_PREDICTION',
           'model_inference_executed':True,'case_id':cid,'decision_at_utc':at.isoformat(),
           'trailing_complete_m15':trailing,'daily_context':daily_meta,'raw_model_values':pred[0].tolist(),
           'research_signal':research_signal(models,cid,row,pred),'not_live_decision':True}
  except (ValueError,TypeError,KeyError,AttributeError,IndexError) as exc:
   failures.append({'case_id':cid,'reason':'PREDICTION_FAILED','error_type':type(exc).__name__})
 return {**base,**meta,'reason':'NO_COMPATIBLE_P_CASE','cases_examined':len(candidates),
         'examples':failures[:8],'daily_context':daily_meta}
def research_signal(models,case_id,row,prediction):
 try:
  signal=models.signal(case_id,row,prediction)
  return {**signal,'mode':'RESEARCH_ONLY','order_intent_created':False,'execution_permitted':False}
 except (ValueError,KeyError,TypeError,AttributeError,IndexError,OverflowError):
  return {'status':'SIGNAL_CALCULATION_BLOCKED','execution_permitted':False,'order_intent_created':False}

if __name__=='__main__':
 p=argparse.ArgumentParser()
 p.add_argument('--history',default='data/runtime/competition2026/ls_mnq_history_staging.sqlite3')
 p.add_argument('--chart',default='data/runtime/competition2026/work15_o3103_chart_source.sqlite')
 p.add_argument('--assets',required=True)
 a=p.parse_args()
 try:result=run(a.history,a.chart,a.assets)
 except Exception as exc:result={'status':'BLOCKED','reason':'RESEARCH_INFERENCE_ERROR',
         'error_type':type(exc).__name__,'execution_permitted':False,'model_inference_executed':False}
 print(json.dumps(result,indent=2))
