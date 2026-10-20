"""Experimental frozen PM/PMN model inference with disclosed ALFRED period proxies.

NOT the trained PIT vintage semantics; results are diagnostic and cannot be
interpreted as validated signals. Reuses o3103 and receipt-causal Telegram.
No orders, operational writes, model fitting, or publication to ProgramGarden.
"""
import argparse,json,sqlite3
from pathlib import Path
import numpy as np,pandas as pd
from scripts.work15_o3103_research_feature_bridge import read_bridge
from scripts.work15_macro_current_period_research_features import run as period_research
from services.trading.bplus.work15.features import minute_features,SERIES
from services.trading.bplus.work15.news_live_features import make_news_features
from services.trading.bplus.work15.inference import FrozenModels
from scripts.work15_o3103_daily_research_context import attach_daily_context
from scripts.work15_pmn_work13_historical_extra_context import extras_at
from services.trading.bplus.work12.data import resample_complete

def run(history,chart,journal,assets,cache,early_research=False):
 base={'status':'BLOCKED','mode':'EXPERIMENTAL_NON_PIT_PM_PMN_ONLY',
 'price_source':'LS_DEMO_O3103_ONLY','macro_feature_source':'ALFRED_PERIOD_PROXY_NOT_VINTAGE',
 'model_input_eligible_for_operation':False,'execution_permitted':False,
 'order_intent_created':False,'operational_journal_modified':False,
 'trained_macro_semantics_matched':False,'model_inference_executed':False}
 z,meta=read_bridge(history,chart)
 if z is None:return {**base,**meta}
 z=z.assign(segment=(z.index.to_series().diff()!=pd.Timedelta(minutes=1)).cumsum().to_numpy())
 m15=resample_complete(z,15)
 if m15.empty:return {**base,**meta,'reason':'NO_COMPLETE_M15'}
 grp=(m15.index.to_series().diff()!=pd.Timedelta(minutes=15)).cumsum()
 trailing=int((grp==grp.iloc[-1]).sum())
 # Do not impose an arbitrary 35-bar admission gate; the existing
 # technical feature warm masks and finite model-input checks still apply.
 # Missing bars remain missing, never padded or synthesized.
 x=minute_features(z);x=x[x.index.minute%15==0]
 if x.empty or x.index[-1]!=m15.index[-1]:
  return {**base,**meta,'reason':'LATEST_PRICE_FEATURE_NOT_READY','trailing_complete_m15':trailing}
 at=x.index[-1];row,daily_meta=attach_daily_context(x.iloc[[-1]].copy())
 row['archive_any']=False;row['document']=''
 row['regime_id']=((row.own_trend20.abs()>.02).astype(int)+2*(row.own_vol20>.015).astype(int))
 macro=period_research(cache,at.isoformat())
 if len(macro.get('features',[]))!=len(SERIES):
  return {**base,**meta,'reason':'ALFRED_PERIOD_PROXY_INCOMPLETE',
  'decision_at_utc':at.isoformat(),'macro_series_found':len(macro.get('features',[]))}
 feature_additions={}
 for record in macro['features']:
  name='safe_vintage_'+record['series']+'_'
  change=record['period_change'];pct=record['period_pct_change']
  if pct is None or not np.isfinite([record['value'],change,pct]).all():
   return {**base,**meta,'reason':'INVALID_MACRO_PERIOD_PROXY'}
  values={'v':record['value'],'change':change,'pct_change':float(np.clip(pct,-1,1)),'missing':0.}
  # Experimental aliases only; Work13 release-state semantics are different.
  for field,value in values.items():
   feature_additions[name+field]=value
   feature_additions['macro_'+record['series']+'_'+field]=value
 row=pd.concat([row,pd.DataFrame(feature_additions,index=row.index)],axis=1).copy()
 extra_fields,extra_metadata=extras_at(at)
 row=pd.concat([row,pd.DataFrame(extra_fields,index=row.index)],axis=1).copy()
 # News is read-only and available-at bounded.
 with sqlite3.connect('file:'+str(Path(journal).resolve())+'?mode=ro',uri=True) as db:
  news=[json.loads(v) for (v,) in db.execute("SELECT payload FROM entries WHERE key LIKE 'obs:news:%'")]
 alias={'financialjuice':'FinancialJuice','walterbloomberg':'WalterBloomberg'}
 observed=[]
 for n in news:
  channel=alias.get(str(n.get('channel','')).lower())
  if channel and pd.Timestamp(n['available_at']).tz_convert('UTC')<=at:
   observed.append({**n,'channel':channel})
 live=make_news_features(observed,at)
 if live['coverage_any']:
  news_columns={name:val for name,val in live.items() if name not in ('news_receipt_causal','gold_scoring_used_as_model_features','coverage_state')}
  # archive_any and document already exist in price research rows.
  # Concatenating them a second time produces duplicate column names and
  # silently expands Work13 meta_features from 14 to 15 inputs.
  existing={k:v for k,v in news_columns.items() if k in row.columns}
  new={k:v for k,v in news_columns.items() if k not in row.columns}
  for name,value in existing.items():row[name]=value
  if new:row=pd.concat([row,pd.DataFrame(new,index=row.index)],axis=1).copy()
 if not row.columns.is_unique:
  return {**base,**meta,'reason':'DUPLICATE_FEATURE_COLUMNS','duplicates':row.columns[row.columns.duplicated()].tolist()}
 models=FrozenModels(assets);results={}
 for family in ('P','PN','PM','PMN'):
  candidates=[(cid,c) for cid,c in sorted(models.cases.items()) if
   c.get('group')==family and (
   (family=='P' and c.get('work')=='work14' and c.get('effective_variant')=='minute_only') or
   (family in ('PN','PMN') and c.get('work')=='work13') or
   (family=='PM' and c.get('work')=='work14' and
    c.get('effective_variant') not in ('original','restricted_first','restricted_vintage')))]
  # These use unverified macro proxies and must never generate trading intents.
  if family in ('PN','PMN') and not live['coverage_any']:
   results[family]={'status':'BLOCKED','reason':'CAUSAL_NEWS_MISSING'};continue
  fails=[]
  for cid,c in candidates:
   rel=(f"work14/models/{c['fold']}/{c['base_model_key']}_outer.joblib" if family in ('P','PM')
    else f"work13/models/{c['fold']}/{c['algorithm']}_{family}_{c['horizon']}_outer.joblib")
   if rel not in models.files:continue
   model=models.load(rel)
   names=getattr(model,'columns',getattr(model,'feature_names_in_',None))
   if names is None:continue
   missing=[n for n in names if n not in row.columns]
   invalid=[n for n in names if n in row.columns and pd.api.types.is_numeric_dtype(row[n]) and not np.isfinite(row[n].to_numpy(dtype=float)).all()]
   # Work13/14 Bundles contain fitted imputers for missing observations.
   # This opt-in research path never changes training artifacts or operational gates.
   native_nan_trial=(early_research and not missing and bool(invalid) and
    all(n.startswith('m15_') for n in invalid) and
    hasattr(model,'imp') and hasattr(model,'scaler'))
   if (missing or invalid) and not native_nan_trial:
    fails.append({'case_id':cid,'missing_count':len(missing),'invalid_count':len(invalid),
       'missing':missing,'invalid':invalid});continue
   try:
    prediction=np.asarray(models.predict(cid,row),dtype=float)
    if prediction.shape[0]!=1 or not np.isfinite(prediction).all():raise ValueError('INVALID_PREDICTION')
    results[family]={'status':('EXPERIMENTAL_EARLY_IMPUTED_PREDICTION' if native_nan_trial else 'EXPERIMENTAL_PROXY_PREDICTION'),
     'unobserved_technical_features':invalid if native_nan_trial else [],'case_id':cid,
     'raw_model_values':prediction[0].tolist(),'model_inference_executed':True,
     'not_validated':('MODEL_TRAINED_ON_OTHER_MACRO_SEMANTICS' if family in ('PM','PMN') else 'EARLY_PRICE_WITH_UNOBSERVED_TECHNICAL_FEATURES'),
     'macro_alias_provenance':('ALFRED_CURRENT_QUERY_PERIOD_DELTA_NOT_WORK13_RELEASE_UPDATE' if family in ('PM','PMN') else 'NO_MACRO_USED_BY_MODEL')}
    break
   except (ValueError,KeyError,TypeError,AttributeError,IndexError) as ex:
    fails.append({'case_id':cid,'error_type':type(ex).__name__,
      'error_detail':str(ex)[:600], 'early_native_missing_trial':bool(native_nan_trial)})
  if family not in results:
   results[family]={'status':'BLOCKED','reason':'NO_COMPATIBLE_FROZEN_CASE',
    'candidates':len(candidates),'examples':fails[:2]}
 return {**base,**meta,'status':'EXPERIMENTAL_PM_PMN_PROXY_DIAGNOSTIC',
  'decision_at_utc':at.isoformat(),'trailing_complete_m15':trailing,
  'early_native_missing_trial':bool(early_research),
  'macro_period_proxy_series':len(macro['features']),
  'news_coverage_any':bool(live['coverage_any']),'daily_context':daily_meta,
  'extra_macro_research':{'source':extra_metadata['source'],
   'finite_columns':extra_metadata['finite_columns'],'expected_columns':40,
   'historical_receipt_verified':False,'stale_values_allowed_for_research':True},
  'model_inference_executed':any(x.get('model_inference_executed') for x in results.values()),
  'family_results':results,'never_use_for_order_or_model_approval':True}
if __name__=='__main__':
 p=argparse.ArgumentParser()
 p.add_argument('--history',default='data/runtime/competition2026/ls_mnq_history_staging.sqlite3')
 p.add_argument('--chart',default='data/runtime/competition2026/work15_o3103_chart_source.sqlite')
 p.add_argument('--journal',default='/var/lib/work15/work15_shadow.sqlite')
 p.add_argument('--cache',default='data/update_cache/alfred')
 p.add_argument('--assets',required=True)
 p.add_argument('--early-native-missing-research',action='store_true',help='PMN LightGBM native NaN research only; never order')
 a=p.parse_args()
 try:out=run(a.history,a.chart,a.journal,a.assets,a.cache,a.early_native_missing_research)
 except Exception as exc:out={'status':'BLOCKED','reason':'EXPERIMENTAL_RESEARCH_ERROR',
  'error_type':type(exc).__name__,'execution_permitted':False,'model_inference_executed':False}
 print(json.dumps(out,indent=2))
