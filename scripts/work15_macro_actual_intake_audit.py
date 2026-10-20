"""Read-only Work15 PIT macro freshness/coverage audit; no API or journal writes."""
import json,sqlite3,argparse,subprocess
from pathlib import Path
import pandas as pd
from services.trading.bplus.work15.features import SERIES,validate_observation
def audit(path):
 with sqlite3.connect('file:'+str(Path(path).resolve())+'?mode=ro',uri=True) as db:
  rows=[json.loads(v) for (v,) in db.execute("SELECT payload FROM entries WHERE key LIKE 'obs:macro:%' ORDER BY seq")]
 now=pd.Timestamp.now(tz='UTC')
 covered={};invalid=[]
 for row in rows:
  try:
   validate_observation(row,now)
   at=pd.Timestamp(row['available_at']).tz_convert('UTC')
   if at<=now and (row['series'] not in covered or at>covered[row['series']]):covered[row['series']]=at
  except (ValueError,TypeError,KeyError) as exc:invalid.append(type(exc).__name__)
 missing=sorted(set(SERIES)-set(covered))
 stale=sorted(k for k,v in covered.items() if now-v>pd.Timedelta(days=120))
 try:
  units=subprocess.run(['systemctl','list-timers','--all','--no-pager','--no-legend'],capture_output=True,text=True,timeout=6)
  units_macro=[line.split()[-1] for line in units.stdout.splitlines() if 'macro' in line.lower() or 'alfred' in line.lower()]
 except (OSError,subprocess.TimeoutExpired):units_macro=[]
 return {'status':'PIT_MACRO_INTAKE_PRESENT' if not missing and not invalid and not stale else 'PIT_MACRO_NOT_READY',
 'journal_macro_rows':len(rows),'validated_macro_series':sorted(covered),
 'missing_macro_series':missing,'stale_series_120days':stale,
 'invalid_rows':len(invalid),'last_available_at_utc':max((v.isoformat() for v in covered.values()),default=None),
 'macro_named_systemd_timers':units_macro,
 'scheduled_source_updates_verified':False,
 'P_or_PN_models_use_macro':False,'PM_or_PMN_core_require_macro':True,
 'live_macro_auto_refresh_confirmed':False,'order_execution_permitted':False}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--journal',default='/var/lib/work15/work15_shadow.sqlite');a=p.parse_args()
 print(json.dumps(audit(a.journal),indent=2))
