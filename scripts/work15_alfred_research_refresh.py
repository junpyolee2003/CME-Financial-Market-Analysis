"""Bounded ALFRED cache refresh with a receipt-stamped research manifest.

The cache is research data only. Never writes the Work15 observation journal or
claims that historical ALFRED release dates equal verified first receipt times.
"""
import argparse,json,os
from datetime import datetime,timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from src.operations.market_inputs import load_env_file
from src.operations.alfred_calendar import load_config,refresh_alfred_calendar
from services.trading.bplus.work15.features import SERIES

ROOT=Path(__file__).resolve().parents[1]
def main():
 p=argparse.ArgumentParser()
 p.add_argument('--env-file',default=str(ROOT/'.env'))
 p.add_argument('--alternate-env',default=str(Path.home()/'.config/work15/service.env'))
 p.add_argument('--config',default=str(ROOT/'config/alfred_calendar_v1.yaml'))
 a=p.parse_args()
 load_env_file(Path(a.env_file));load_env_file(Path(a.alternate_env))
 config=load_config(Path(a.config))
 if not os.environ.get(config.api_key_env):
  print(json.dumps({'status':'BLOCKED','reason':'FRED_API_KEY_MISSING','execution_permitted':False}));raise SystemExit(2)
 receipt_start=datetime.now(timezone.utc)
 status,_,new=refresh_alfred_calendar(config,as_of=datetime.now(ZoneInfo('America/New_York')).date())
 receipt_end=datetime.now(timezone.utc)
 successful=sorted(status.loc[status.status=='ok','series_id'].astype(str).tolist())
 missing=sorted(set(SERIES)-set(successful))
 # A standalone receipt log, with observation time distinguished from release
 # time. Write atomically, and never publish it as PIT model observations.
 out=config.output_dir/'_work15_refresh_receipts.jsonl'
 record={'started_at_utc':receipt_start.isoformat(),'completed_at_utc':receipt_end.isoformat(),
 'successful_series':successful,'missing_series':missing,'new_reference_periods':len(new),
 'historical_first_receipts_verified':False,'work15_macro_journal_written':False,
 'model_admitted':False,'execution_permitted':False}
 out.parent.mkdir(parents=True,exist_ok=True)
 import fcntl
 with open(out,'a',encoding='utf-8') as f:
  fcntl.flock(f,fcntl.LOCK_EX)
  f.write(json.dumps(record,ensure_ascii=False)+'\n');f.flush();os.fsync(f.fileno())
 # Snapshot values seen in THIS refresh; never imply first-release receipt.
 snapshots=[]
 if not missing:
  import pandas as pd
  provider=pd.read_csv(config.output_dir/'provider_release_calendar.csv')
  for sid in SERIES:
   part=provider.loc[provider.series_id==sid].sort_values('date')
   if part.empty:continue
   latest=part.iloc[-1]
   if pd.isna(latest['latest_value']):continue
   snapshots.append({'series':sid,'observation_date':str(latest['date']),
    'first_release_date':str(latest['first_release_date']),
    'observed_value':float(latest['latest_value']),
    'value_kind':'LATEST_REVISED_IN_CURRENT_ALFRED_QUERY',
    'received_at_utc':receipt_end.isoformat(),
    'historical_first_receipt_verified':False,
    'work15_macro_vintage_verified':False,'work15_operational_admitted':False})
  if len(snapshots)==len(SERIES):
   snapfile=config.output_dir/'_work15_research_macro_snapshots.jsonl'
   with open(snapfile,'a',encoding='utf-8') as f:
    fcntl.flock(f,fcntl.LOCK_EX)
    for item in snapshots:f.write(json.dumps(item,ensure_ascii=False)+'\n')
    f.flush();os.fsync(f.fileno())
 result={'status':'ALFRED_RESEARCH_REFRESH_OK' if not missing else 'ALFRED_RESEARCH_REFRESH_PARTIAL',**record,'research_macro_snapshots_written':len(snapshots) if len(snapshots)==len(SERIES) else 0}
 print(json.dumps(result,indent=2))
 if missing:raise SystemExit(1)
if __name__=='__main__':main()
