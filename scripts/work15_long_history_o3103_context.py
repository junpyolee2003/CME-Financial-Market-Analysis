"""Join historical long-horizon context with real o3103 research observations.

This is a read-only two-lane context report, NOT a spliced continuous MNQ
contract, retraining, or a claim that the 1990s daily series is minute data.
Uses existing Work13/14 cached daily/minute and the Work15 o3103 bridge.
"""
import argparse,json
from pathlib import Path
import pandas as pd
from scripts.work15_o3103_research_feature_bridge import read_bridge
from services.trading.bplus.work12.data import resample_complete

def run(features_root,history,chart):
 root=Path(features_root).expanduser()
 minute_file=root/'cache/minute.pkl'
 daily_file=root/'cache/daily.pkl'
 base={'mode':'READ_ONLY_MULTIHORIZON_RESEARCH','execution_permitted':False,
       'model_fitting_performed':False,'frozen_models_modified':False,
       'operational_journal_modified':False,'price_source_latest':'LS_DEMO_O3103_ONLY',
       'historical_contract_roll_verified':False,
       'historical_source_is_not_o3103_current_contract':True}
 missing=[str(p) for p in (minute_file,daily_file) if not p.is_file()]
 if missing:return {**base,'status':'BLOCKED','reason':'HISTORICAL_CACHE_MISSING','paths':missing}
 daily=pd.read_pickle(daily_file)
 minute=pd.read_pickle(minute_file)
 if not isinstance(daily.index,pd.DatetimeIndex) or not isinstance(minute.index,pd.DatetimeIndex):
  return {**base,'status':'BLOCKED','reason':'HISTORICAL_CACHE_INDEX_INVALID'}
 if daily.index.tz is None or minute.index.tz is None:
  return {**base,'status':'BLOCKED','reason':'HISTORICAL_CACHE_TIMEZONE_REQUIRED'}
 live,meta=read_bridge(history,chart)
 if live is None:return {**base,'status':'BLOCKED',**meta}
 idx=live.index
 seg=live.assign(segment=(idx.to_series().diff()!=pd.Timedelta(minutes=1)).cumsum().to_numpy())
 bars=resample_complete(seg,15)
 trail=0
 if len(bars):
  g=(bars.index.to_series().diff()!=pd.Timedelta(minutes=15)).cumsum()
  trail=int((g==g.iloc[-1]).sum())
 at=idx.max()+pd.Timedelta(minutes=1)
 # Work12 daily pickle indexes are model-availability timestamps; no lookahead.
 hist_daily=daily.loc[daily.index<=at]
 context_cols=[c for c in ('d_ret1','d_ret5','d_ret20','d_vol20','d_trend20',
                              'd_atr','d_close','source_date') if c in daily.columns]
 context={}
 if len(hist_daily):
  last=hist_daily.iloc[-1]
  for col in context_cols:
   v=last[col]
   context[col]=None if pd.isna(v) else (float(v) if isinstance(v,(int,float)) else str(v))
 # Do not silently treat ancient historical NQ close as a current MNQ price.
 return {**base,'status':'HISTORICAL_AND_O3103_CONTEXT_CONNECTED',
  'historical_daily_rows':len(daily),'historical_daily_start':daily.index.min().isoformat(),
  'historical_daily_end':daily.index.max().isoformat(),
  'historical_minute_rows':len(minute),'historical_minute_start':minute.index.min().isoformat(),
  'historical_minute_end':minute.index.max().isoformat(),
  'o3103_price_rows':len(live),'o3103_last_closed_minute_utc':at.isoformat(),
  'o3103_latest_15m_contiguous':trail,'o3103_15m_model_warmup_required':35,
  'historical_daily_context_available_at':hist_daily.index[-1].isoformat() if len(hist_daily) else None,
  'historical_daily_context':context,'o3103_bridge':meta,
  'historical_daily_context_used_for_live_model':False,
  'reason':'HISTORICAL_DAILY_IS_CONTEXT_ONLY_UNTIL_TRAINED_FEATURE_SEMANTICS_AND_FRESHNESS_ALIGN',
  'data_use':'LONG_TERM_RESEARCH_CONTEXT_PLUS_CURRENT_O3103_LANE'}
if __name__=='__main__':
 p=argparse.ArgumentParser()
 p.add_argument('--features-root',default=str(Path.home()/'mnq-research/work13-14-28day-20250707-v2/features'))
 p.add_argument('--history',default='data/runtime/competition2026/ls_mnq_history_staging.sqlite3')
 p.add_argument('--chart',default='data/runtime/competition2026/work15_o3103_chart_source.sqlite')
 a=p.parse_args()
 try:report=run(a.features_root,a.history,a.chart)
 except (OSError,ValueError,KeyError,TypeError,IndexError) as ex:
  report={'status':'BLOCKED','reason':'CONTEXT_READ_ERROR','error_type':type(ex).__name__,
          'execution_permitted':False,'model_fitting_performed':False}
 print(json.dumps(report,indent=2,default=str))
