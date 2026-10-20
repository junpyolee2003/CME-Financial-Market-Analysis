"""Join separate LS o3103 RESEARCH chart minutes with accepted news, without promotion.

No Work15 observation writes, live model execution, orders or clock re-labeling.
Never calls network; saves only an explicitly requested research summary JSON.
"""
import argparse,json,sqlite3
from collections import Counter
from datetime import datetime,timezone,timedelta
from pathlib import Path

def stamp(s):
 t=datetime.fromisoformat(s.replace('Z','+00:00'))
 if t.tzinfo is None:raise ValueError('UNZONED_TIMESTAMP')
 return t.astimezone(timezone.utc)

def run(chart_db,shadow_db):
 with sqlite3.connect('file:'+str(Path(chart_db).resolve())+'?mode=ro',uri=True) as db:
  chart=[json.loads(r[0]) for r in db.execute('SELECT payload FROM chart_minute ORDER BY id')]
 with sqlite3.connect('file:'+str(Path(shadow_db).resolve())+'?mode=ro',uri=True) as db:
  news=[json.loads(r[0]) for r in db.execute("SELECT payload FROM entries WHERE key LIKE 'obs:news:%' ORDER BY seq")]
 if any(r.get('source')!='LS_DEMO_O3103_CHART_RESEARCH' or r.get('provider_clock_verified') is not False or r.get('clock_policy')!='CHICAGO_END_HYPOTHESIS' for r in chart):
  raise ValueError('CHART_PROVENANCE_UNEXPECTED')
 timeline=sorted({stamp(r['start_at']) for r in chart})
 continuous=0;longest=0
 for i,t in enumerate(timeline):
  continuous=continuous+1 if i and t-timeline[i-1]==timedelta(minutes=1) else 1
  longest=max(longest,continuous)
 latest=timeline[-1] if timeline else None
 counted=sum(1 for r in news if latest and stamp(r['available_at'])<=latest+timedelta(minutes=1) and stamp(r['available_at'])>latest-timedelta(minutes=60))
 channels=Counter(str(r.get('channel','')) for r in news)
 return {'status':'SEPARATE_RESEARCH_JOIN_READY' if chart and news else 'INSUFFICIENT_RESEARCH_INPUT',
 'o3103_chart_minutes':len(timeline),'latest_chart_start_utc':latest.isoformat() if latest else None,
 'longest_contiguous_chart_minutes':longest,'work15_news_rows':len(news),
 'news_asof_latest_chart_last_60min':counted,'news_channel_counts':dict(channels),
 'time_policy':'CHART_CHICAGO_END_HYPOTHESIS_ONLY; NEWS_ACTUAL_AVAILABLE_AT',
 'chart_provider_clock_verified':False,'work15_operational_bars_modified':False,
 'model_predictions_generated':False,'real_orders':0,'execution_permitted':False}

if __name__=='__main__':
 p=argparse.ArgumentParser()
 p.add_argument('--chart-db',default='data/runtime/competition2026/work15_o3103_chart_source.sqlite')
 p.add_argument('--work15-db',default='/var/lib/work15/work15_shadow.sqlite')
 a=p.parse_args()
 print(json.dumps(run(a.chart_db,a.work15_db),ensure_ascii=False,indent=2))
