"""Offline frozen Work13 PN inference using real staged MNQ and causal Telegram news.

Research-only unverified o3103 time hypothesis. Never order, post, train,
write journal, or fill model columns from golden historical fixtures.
"""
import argparse,json,sqlite3
from pathlib import Path
import numpy as np,pandas as pd
from scripts.work15_o3103_research_feature_bridge import read_bridge
from services.trading.bplus.work15.features import minute_features
from services.trading.bplus.work15.news_live_features import make_news_features
from services.trading.bplus.work15.inference import FrozenModels
from scripts.work15_o3103_daily_research_context import attach_daily_context
from services.trading.bplus.work12.data import resample_complete

def run(history,chart,journal,assets):
 base={'status':'BLOCKED','mode':'REAL_DATA_OFFLINE_RESEARCH','execution_permitted':False,
       'model_inference_executed':False,'provider_clock_verified':False,
       'golden_input_substitution':False,'operational_data_modified':False}
 z,meta=read_bridge(history,chart)
 if z is None:return {**base,**meta}
 zseg=z.assign(segment=(z.index.to_series().diff()!=pd.Timedelta(minutes=1)).cumsum().to_numpy())
 m15=resample_complete(zseg,15)
 if m15.empty:return {**base,**meta,'reason':'NO_COMPLETE_M15'}
 segment=(m15.index.to_series().diff()!=pd.Timedelta(minutes=15)).cumsum()
 trailing=int((segment==segment.iloc[-1]).sum())
 # Do not impose an arbitrary 35-bar admission gate; the existing
 # technical feature warm masks and finite model-input checks still apply.
 # Missing bars remain missing, never padded or synthesized.
 x=minute_features(z)
 x=x[(x.index.minute%15==0)&x.warm]
 if x.empty:return {**base,**meta,'reason':'NO_PRICE_FEATURE_ROW'}
 at=x.index[-1]
 if at!=m15.index[-1]:return {**base,**meta,'reason':'LATEST_PRICE_FEATURE_NOT_AT_LAST_COMPLETE_M15',
                            'feature_at':at.isoformat(),'last_complete_m15':m15.index[-1].isoformat()}
 with sqlite3.connect('file:'+str(Path(journal).resolve())+'?mode=ro',uri=True) as db:
  news=[json.loads(v) for (v,) in db.execute("SELECT payload FROM entries WHERE key LIKE 'obs:news:%'")]
  macros=[json.loads(v) for (v,) in db.execute("SELECT payload FROM entries WHERE key LIKE 'obs:macro:%'")]
 alias={'financialjuice':'FinancialJuice','walterbloomberg':'WalterBloomberg'}
 observations=[]
 for n in news:
  channel=alias.get(str(n.get('channel','')).lower())
  if channel and pd.Timestamp(n['available_at']).tz_convert('UTC')<=at:
   observations.append({**n,'channel':channel})
 live=make_news_features(observations,at)
 if not live['coverage_any']:return {**base,**meta,'reason':'PN_NEWS_COVERAGE_MISSING',
                                    'decision_at_utc':at.isoformat(),'news_records':len(news)}
 row,daily_meta=attach_daily_context(x.iloc[[-1]].copy())
 for name,value in live.items():
  if name not in ('news_receipt_causal','gold_scoring_used_as_model_features','coverage_state'):
   row[name]=value
 row['archive_any']=False
 row['document']=''
 row['regime_id']=((row.own_trend20.abs()>.02).astype(int)+2*(row.own_vol20>.015).astype(int))
 models=FrozenModels(assets)
 candidates=[(cid,c) for cid,c in sorted(models.cases.items())
             if c.get('work')=='work13' and c.get('group')=='PN']
 attempts=[]
 for cid,c in candidates:
  model_path=f"work13/models/{c['fold']}/{c['algorithm']}_PN_{c['horizon']}_outer.joblib"
  if model_path not in models.files:continue
  estimator=models.load(model_path)
  names=getattr(estimator,'columns',None)
  if names is None:names=getattr(estimator,'feature_names_in_',None)
  if names is None:continue
  names=list(names)
  missing=[k for k in names if k not in row.columns]
  invalid=[k for k in names if k in row.columns and not np.isfinite(pd.to_numeric(row[k],errors='coerce').to_numpy(dtype=float)).all()]
  if missing or invalid:
   attempts.append({'case_id':cid,'status':'INCOMPATIBLE','missing':missing[:8],'invalid':invalid[:8]})
   continue
  try:
   prediction=np.asarray(models.predict(cid,row),dtype=float)
   if prediction.shape[0]!=1 or not np.isfinite(prediction).all():raise ValueError('NONFINITE_OUTPUT')
   return {**base,**meta,'status':'FROZEN_WORK13_PN_RESEARCH_PREDICTION',
    'model_inference_executed':True,'case_id':cid,'decision_at_utc':at.isoformat(),
    'trailing_complete_m15':trailing,'journal_news':len(news),'causal_supported_news':len(observations),
    'news_count_60m':live['news_count'],'news_coverage_fj':bool(live['coverage_fj']),
    'macro_observations':len(macros),'macro_used_by_PN':False,'daily_context':daily_meta,
    'raw_model_values':prediction[0].tolist(),
    'research_signal':research_signal(models,cid,row,prediction),'not_live_decision':True}
  except (ValueError,TypeError,KeyError,AttributeError,IndexError) as exc:
   attempts.append({'case_id':cid,'status':'PREDICTION_FAILED','error_type':type(exc).__name__})
 return {**base,**meta,'reason':'NO_EXECUTABLE_PN_CASE','decision_at_utc':at.isoformat(),
         'trailing_complete_m15':trailing,'cases_examined':len(candidates),'examples':attempts[:8],'daily_context':daily_meta}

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
 p.add_argument('--journal',default='/var/lib/work15/work15_shadow.sqlite')
 p.add_argument('--assets',required=True)
 a=p.parse_args()
 try:result=run(a.history,a.chart,a.journal,a.assets)
 except Exception as exc:result={'status':'BLOCKED','reason':'RESEARCH_INFERENCE_ERROR',
       'error_type':type(exc).__name__,'execution_permitted':False,'model_inference_executed':False}
 print(json.dumps(result,indent=2))
