"""Read-only actual o3103 price + Telegram receipt-causal NEWS feature snapshot.

Uses the existing Work15 feature code. It is NOT a frozen-model prediction:
o3103 timestamps and 21-day daily context are not certified. No orders or writes.
"""
import argparse,json,sqlite3
from pathlib import Path
import pandas as pd
from scripts.work15_o3103_research_feature_bridge import read_bridge
from services.trading.bplus.work15.features import minute_features
from services.trading.bplus.work15.news_live_features import make_news_features

def report(history,chart,journal):
 result={'status':'BLOCKED','mode':'ISOLATED_RESEARCH','model_prediction_generated':False,
 'operational_bars_modified':False,'clock_attested':False,'orders_enabled':False}
 z,meta=read_bridge(history,chart)
 if z is None:return {**result,**meta}
 try:
  frame=minute_features(z)
  warm=frame[(frame.index.minute%15==0)&frame.warm]
  if warm.empty:return {**result,**meta,'reason':'NO_WARM_15M_PRICE_ROW'}
  at=warm.index[-1]
  with sqlite3.connect('file:'+str(Path(journal).resolve())+'?mode=ro',uri=True) as db:
   news=[json.loads(raw) for (raw,) in db.execute("SELECT payload FROM entries WHERE key LIKE 'obs:news:%' ORDER BY seq")]
  source_aliases={'financialjuice':'FinancialJuice','walterbloomberg':'WalterBloomberg'}
  normalized=[]
  ignored=0
  for n in news:
   name=source_aliases.get(str(n.get('channel','')).lower())
   if name is None:ignored+=1;continue
   normalized.append({**n,'channel':name})
  # The snapshot is intentionally pegged to the latest computed price feature
  # time; future Telegram receipts cannot enter it.
  obs=[n for n in normalized if pd.Timestamp(n['received_at'])<=at and pd.Timestamp(n['available_at'])<=at]
  news_x=make_news_features(obs,at)
  price=warm.iloc[-1]
  daily=('own_vol20','own_trend20')
  daily_ok=all(pd.notna(price.get(k)) for k in daily)
  return {**result,**meta,'status':'ACTUAL_RESEARCH_FEATURE_SNAPSHOT',
   'price_feature_at_utc':at.isoformat(),
   'latest_chart_minute_start_utc':z.index[-1].isoformat(),
   'price_feature_age_minutes':round((pd.Timestamp.now(tz='UTC')-at).total_seconds()/60,1),
   'price_feature_column_count':len(frame.columns),
   'last_price_warm':bool(price['warm']),
   'own_daily_context_finite':daily_ok,
   'news_total_journal':len(news),'news_recognized_sources':len(normalized),
   'news_unknown_source_rows':ignored,'news_receipt_causal_asof':len(obs),
   'news_count_60m':news_x['news_count'],
   'news_count_15m':news_x['news_count15'],
   'news_coverage_fj':bool(news_x['coverage_fj']),
   'news_coverage_wb':bool(news_x['coverage_wb']),
   'news_feature_column_count':len(news_x),
   'blockers':['O3103_CLOCK_UNATTESTED','NO_VERIFIED_WORK12_DAILY_CONTEXT',
               'NO_VERIFIED_OPERATIONAL_BAR_PROVENANCE',
               'ISOLATED_FEATURES_NOT_FROZEN_MODEL_PREDICTIONS']}
 except (ValueError,TypeError,KeyError,IndexError,sqlite3.Error) as exc:
  return {**result,**meta,'reason':'FEATURE_JOIN_FAILED','error_type':type(exc).__name__}

if __name__=='__main__':
 p=argparse.ArgumentParser()
 p.add_argument('--history',default='data/runtime/competition2026/ls_mnq_history_staging.sqlite3')
 p.add_argument('--chart',default='data/runtime/competition2026/work15_o3103_chart_source.sqlite')
 p.add_argument('--journal',default='/var/lib/work15/work15_shadow.sqlite')
 a=p.parse_args()
 print(json.dumps(report(a.history,a.chart,a.journal),indent=2))
