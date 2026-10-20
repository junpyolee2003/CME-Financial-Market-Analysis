"""Read-only first-seen LS o3103 research overlap conflict inspection.

No changes to archived history, chart staging, services, admission or orders.
"""
import json,sqlite3,argparse
from pathlib import Path
from decimal import Decimal
import pandas as pd
FIELDS=('open','high','low','close','volume')
def main():
 p=argparse.ArgumentParser()
 p.add_argument('--history',default='data/runtime/competition2026/ls_mnq_history_staging.sqlite3')
 p.add_argument('--chart',default='data/runtime/competition2026/work15_o3103_chart_source.sqlite')
 p.add_argument('--max-examples',type=int,default=8)
 a=p.parse_args()
 if not 1<=a.max_examples<=50:raise SystemExit('INVALID_MAX_EXAMPLES')
 with sqlite3.connect('file:'+str(Path(a.history).resolve())+'?mode=ro',uri=True) as db:
  history=db.execute("SELECT local_date,local_time,o,h,l,c,volume,received_utc FROM raw_bars WHERE contract='MNQZ26' AND interval_minutes=1").fetchall()
  revision_count=db.execute("SELECT COUNT(*) FROM bar_revisions WHERE contract='MNQZ26' AND interval_minutes=1").fetchone()[0]
 entries={}
 for d,t,*rest in history:
  at=pd.Timestamp(d+t).tz_localize('America/Chicago',ambiguous='NaT',nonexistent='NaT')
  if pd.isna(at):raise SystemExit('AMBIGUOUS_HISTORY_CLOCK')
  key=(at.tz_convert('UTC')-pd.Timedelta(minutes=1)).isoformat()
  if key in entries:raise SystemExit('DUPLICATE_HISTORY_LABEL')
  entries[key]=(rest[:5],rest[5])
 with sqlite3.connect('file:'+str(Path(a.chart).resolve())+'?mode=ro',uri=True) as db:
  charts=[json.loads(r[0]) for r in db.execute('SELECT payload FROM chart_minute ORDER BY id')]
 examples=[];overlaps=conflicts=0;by_field={k:0 for k in FIELDS};one_minute_boundaries=0
 for item in charts:
  if item.get('source')!='LS_DEMO_O3103_CHART_RESEARCH' or item.get('clock_policy')!='CHICAGO_END_HYPOTHESIS':raise SystemExit('UNEXPECTED_CHART_PROVENANCE')
  key=pd.Timestamp(item['start_at']).tz_convert('UTC').isoformat()
  if key not in entries:continue
  overlaps+=1
  values,receipt=entries[key];changed=[k for k,x in zip(FIELDS,values) if Decimal(str(x))!=Decimal(str(item[k]))]
  if not changed:continue
  conflicts+=1
  for k in changed:by_field[k]+=1
  if len(examples)<a.max_examples:
   examples.append({'start_at_utc':key,'changed_fields':changed,
    'history_received_at':receipt,'chart_received_at':item.get('received_at'),
    'history_ohlcv':dict(zip(FIELDS,values)),
    'chart_ohlcv':{k:item[k] for k in FIELDS}})
 print(json.dumps({'status':'READ_ONLY_O3103_OVERLAP_AUDIT','history_bars':len(history),
 'chart_bars':len(charts),'overlaps':overlaps,'conflicts':conflicts,
 'conflict_fields':by_field,'history_revision_rows':revision_count,
 'examples':examples,'original_data_modified':False,
 'source_preference_applied':False,'orders_enabled':False},indent=2))
if __name__=='__main__':main()
