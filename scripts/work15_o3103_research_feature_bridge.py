"""Research-only connection of staged o3103 history and newly received chart candles.

No Work15 live observation writes, no model inference, no trading. A price
conflict at an overlapping minute blocks the merge; gaps remain gaps.
"""
from __future__ import annotations
import argparse,json,sqlite3
from pathlib import Path
import pandas as pd
import numpy as np
from services.trading.ls_mnq_history import DEFAULT_ARCHIVE
from services.trading.bplus.work15.chart_source import DEFAULT_CHART_DB
from services.trading.bplus.work15.features import minute_features
from services.trading.bplus.work12.data import resample_complete

FIELDS=('open','high','low','close','volume')

def read_bridge(history=DEFAULT_ARCHIVE,chart=DEFAULT_CHART_DB,contract='MNQZ26'):
    history,chart=Path(history),Path(chart)
    if not history.is_file():return None,{'reason':'HISTORY_MISSING'}
    if not chart.is_file():return None,{'reason':'CHART_SOURCE_MISSING'}
    with sqlite3.connect(history.resolve().as_uri()+'?mode=ro',uri=True) as db:
        hist=db.execute("""SELECT local_date,local_time,o,h,l,c,volume
         FROM raw_bars WHERE contract=? AND interval_minutes=1
         ORDER BY local_date,local_time""",(contract,)).fetchall()
        revisions=db.execute("""SELECT COUNT(*) FROM bar_revisions
         WHERE contract=? AND interval_minutes=1""",(contract,)).fetchone()[0]
    if revisions:return None,{'reason':'HISTORY_REVISIONS_PRESENT','count':revisions}
    index={}
    for d,t,*vals in hist:
        label=pd.Timestamp(d+t).tz_localize('America/Chicago',ambiguous='NaT',nonexistent='NaT')
        if pd.isna(label):return None,{'reason':'AMBIGUOUS_HISTORY_CLOCK'}
        start=label.tz_convert('UTC')-pd.Timedelta(minutes=1)
        if start in index:return None,{'reason':'DUPLICATE_HISTORY_MINUTE'}
        index[start]=tuple(float(v) for v in vals)
    with sqlite3.connect(chart.resolve().as_uri()+'?mode=ro',uri=True) as db:
        staged=[json.loads(x[0]) for x in db.execute('SELECT payload FROM chart_minute ORDER BY id')]
    overlap=0;added=0;quarantined=[]
    for r in staged:
        if r.get('contract')!=contract or r.get('source')!='LS_DEMO_O3103_CHART_RESEARCH':
            return None,{'reason':'CHART_PROVENANCE_INVALID'}
        if r.get('clock_policy')!='CHICAGO_END_HYPOTHESIS' or r.get('execution_permitted') is not False:
            return None,{'reason':'CHART_POLICY_INVALID'}
        start=pd.Timestamp(r['start_at'])
        if start.tzinfo is None:return None,{'reason':'CHART_TIMESTAMP_NAIVE'}
        start=start.tz_convert('UTC')
        values=tuple(float(r[k]) for k in FIELDS)
        if start in index:
            overlap+=1
            if index[start]!=values:
                # Conflicting first-seen history and later chart are both
                # unverified. Remove the minute entirely: no source wins.
                quarantined.append(start)
                del index[start]
        elif start not in quarantined:
            index[start]=values;added+=1
    if not index:return None,{'reason':'NO_CHART_MINUTES'}
    z=pd.DataFrame.from_dict(index,orient='index',columns=list(FIELDS)).sort_index()
    z.index=pd.DatetimeIndex(z.index)
    if not np.isfinite(z.to_numpy()).all():return None,{'reason':'INVALID_CHART_PRICE'}
    return z,{'history_minutes':len(hist),'chart_minutes':len(staged),
              'overlaps':overlap,'chart_minutes_added':added,
              'total_distinct_minutes':len(z),
              'quarantined_overlap_conflicts':len(quarantined),
              'quarantined_start_utc':[q.isoformat() for q in quarantined[:20]],
              'quarantine_policy':'REMOVE_BOTH_VERSIONS; NEVER_IMPUTE'}

def examine(history=DEFAULT_ARCHIVE,chart=DEFAULT_CHART_DB):
    result={'status':'BLOCKED','mode':'RESEARCH_ONLY','execution_permitted':False,
      'history_certified':False,'live_model_admitted':False}
    z,meta=read_bridge(history,chart)
    if z is None:return {**result,**meta}
    try:x=minute_features(z)
    except (ValueError,KeyError,IndexError,TypeError) as exc:
        return {**result,**meta,'reason':'FEATURE_CALCULATION_FAILED','error_class':type(exc).__name__}
    warm=x[(x.index.minute%15==0)&x.warm]
    daily=warm.own_vol20.notna()&warm.own_trend20.notna()
    # Do not confuse a historical warm frame with a usable current decision.
    # Count only the trailing complete 15-minute sequence, never the max.
    minute=z.copy()
    minute['segment']=(minute.index.to_series().diff().dt.total_seconds()!=60).cumsum().to_numpy()
    m15=resample_complete(minute,15)
    if len(m15):
        segments=(m15.index.to_series().diff()!=pd.Timedelta(minutes=15)).cumsum()
        trailing=int((segments==segments.iloc[-1]).sum())
        last_end=m15.index[-1]
    else:
        trailing=0;last_end=None
    latest=warm.iloc[[-1]] if len(warm) else warm
    fresh_feature_daily=bool(len(latest) and np.isfinite(latest.own_vol20.iloc[0])
                             and np.isfinite(latest.own_trend20.iloc[0]))
    # A research-only computation does not supply a verified real-time clock.
    return {**result,**meta,'status':'RESEARCH_FEATURE_BRIDGE_COMPUTED',
       'warm_decisions':len(warm),'daily_context_decisions':int(daily.sum()),
       'last_warm_decision':warm.index[-1].isoformat() if len(warm) else None,
       'latest_complete_m15_end':last_end.isoformat() if last_end is not None else None,
       'trailing_complete_m15':trailing,
       'latest_m15_warmup_candidate':trailing>=35,
       'latest_research_daily_features_finite':fresh_feature_daily,
       'research_feature_row_available':bool(len(warm)),
       'operational_model_inference_performed':False,
       'blockers':['UNATTESTED_O3103_CLOCK','UNVERIFIED_CHART_AGGREGATION',
                   'UNVERIFIED_HISTORY_ROLL_AND_PROVENANCE','NO_LIVE_ORDER_PROMOTION']}

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--history',default=str(DEFAULT_ARCHIVE))
    p.add_argument('--chart',default=str(DEFAULT_CHART_DB))
    args=p.parse_args()
    print(json.dumps(examine(args.history,args.chart),indent=2))
