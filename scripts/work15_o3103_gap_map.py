"""Read-only MNQ o3103 bridge gap map; never fills missing bars."""
import argparse,json
import pandas as pd
from scripts.work15_o3103_research_feature_bridge import read_bridge
from services.trading.bplus.work12.data import resample_complete

def audit(history,chart):
 z,meta=read_bridge(history,chart)
 result={'status':'BLOCKED','mode':'RESEARCH_ONLY','execution_permitted':False,
         'synthetic_bars_inserted':0,'operational_data_modified':False}
 if z is None:return {**result,**meta}
 latest=z.index[-1]
 target_start=latest-pd.Timedelta(minutes=525)
 recent=z.loc[z.index>=target_start].copy()
 expected=pd.date_range(target_start.ceil('min'),latest,freq='min',tz='UTC')
 absent=expected.difference(recent.index)
 gaps=[]
 if len(absent):
  groups=(absent.to_series().diff()!=pd.Timedelta(minutes=1)).cumsum()
  for _,vals in absent.to_series().groupby(groups):
   gaps.append({'from_utc':vals.iloc[0].isoformat(),'to_utc':vals.iloc[-1].isoformat(),
                'missing_minutes':len(vals)})
 recent['segment']=(recent.index.to_series().diff()!=pd.Timedelta(minutes=1)).cumsum().to_numpy()
 m15=resample_complete(z.assign(segment=(z.index.to_series().diff()!=pd.Timedelta(minutes=1)).cumsum().to_numpy()),15)
 trailing=0
 if len(m15):
  seq=(m15.index.to_series().diff()!=pd.Timedelta(minutes=15)).cumsum()
  trailing=int((seq==seq.iloc[-1]).sum())
 return {**result,**meta,'status':'RESEARCH_GAP_MAP',
 'latest_minute_start_utc':latest.isoformat(),
 'examined_window_minutes':len(expected),'available_1m_minutes':len(recent),
 'missing_1m_minutes':len(absent),'missing_intervals':gaps[-25:],
 'missing_intervals_total':len(gaps),
 'last_complete_15m_end_utc':m15.index[-1].isoformat() if len(m15) else None,
 'trailing_complete_15m':trailing,'required_complete_15m':35,
 'warmup_met':trailing>=35,
 'clock_attested':False,'historical_contract_roll_verified':False}

if __name__=='__main__':
 p=argparse.ArgumentParser()
 p.add_argument('--history',default='data/runtime/competition2026/ls_mnq_history_staging.sqlite3')
 p.add_argument('--chart',default='data/runtime/competition2026/work15_o3103_chart_source.sqlite')
 a=p.parse_args()
 print(json.dumps(audit(a.history,a.chart),indent=2))
