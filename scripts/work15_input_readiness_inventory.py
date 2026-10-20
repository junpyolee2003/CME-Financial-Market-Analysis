"""Read-only inventory for Work15's actual MNQ model inputs.

No broker queries, no database writes, no simulated fills, no promotion of
uncertified o3103 history into the live observation journal.
"""
from __future__ import annotations

import json
import sqlite3
import subprocess
from pathlib import Path
import pandas as pd

from services.trading.bplus.work15.m15_warmup import diagnose_m15
from scripts.work15_history_audit import audit as history_audit
from services.trading.ls_mnq_history import DEFAULT_ARCHIVE


def inventory(db_path, archive=DEFAULT_ARCHIVE, contract='MNQZ26', now=None):
    now=pd.Timestamp.now(tz='UTC') if now is None else pd.Timestamp(now)
    if now.tzinfo is None:
        raise ValueError('UTC_AWARE_TIME_REQUIRED')
    path=Path(db_path)
    if not path.is_file() or not path.name.startswith('work15_'):
        raise ValueError('EXISTING_WORK15_RESEARCH_DB_REQUIRED')
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as db:
        raw=db.execute("SELECT payload FROM entries WHERE key LIKE 'obs:%' ORDER BY seq").fetchall()
        circuit=db.execute("SELECT value FROM state WHERE key='circuit'").fetchone()
    events=[json.loads(item[0]) for item in raw]
    bars=sorted([r for r in events if r.get('kind')=='bar' and r.get('contract')==contract],
                key=lambda r:r['start_at'])
    history=history_audit(archive,contract)
    result={'contract':contract,'research_circuit':json.loads(circuit[0]) if circuit else None,
            'accepted_live_bars':len(bars),'staging_history':history,
            'staging_automatically_admitted':False,
            'execution_permitted':False}
    if not bars:
        result['blockers']=['NO_ACTUAL_COMPLETED_MNQ_BARS']
        return result
    stamps=pd.DatetimeIndex([pd.Timestamp(r['start_at']) for r in bars])
    z=pd.DataFrame([{k:r[k] for k in ('open','high','low','close','volume')} for r in bars],index=stamps)
    z['segment']=(z.index.to_series().diff().dt.total_seconds()!=60).cumsum().to_numpy()
    try:
        m15=diagnose_m15(z,now)
    except ValueError as exc:
        m15={'status':'BLOCKED','reason':type(exc).__name__}
    et_days=stamps.tz_convert('America/New_York').normalize()
    days=sorted(set(str(x.date()) for x in et_days))
    last=stamps[-1]+pd.Timedelta(minutes=1)
    result.update(last_accepted_minute_end=last.isoformat(),
                  last_bar_age_seconds=int((now-last).total_seconds()),
                  distinct_et_calendar_dates=len(days),
                  daily_context_minimum_dates=21,
                  daily_context_available=(len(days)>=21),
                  consecutive_minute_segments=int(z.segment.nunique()),
                  m15_warmup=m15)
    blockers=[]
    if (now-last).total_seconds()>120:blockers.append('STALE_MNQ_DATA')
    if m15.get('status')!='M15_WARMUP_READY':blockers.append('CONTIGUOUS_M15_WARMUP_MISSING')
    if len(days)<21:blockers.append('PRIOR_20DAY_MNQ_CONTEXT_MISSING')
    if history.get('status')!='HISTORY_AUDITED_UNCERTIFIED':
        blockers.append('NO_AUDITED_STAGING_HISTORY')
    else:
        blockers.append('STAGING_HISTORY_UNCERTIFIED_NOT_ADMITTED')
    result['blockers']=blockers
    return result


def main():
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db')
    p.add_argument('--archive',default=str(DEFAULT_ARCHIVE))
    opts=p.parse_args()
    db=opts.db
    if not db:
        pid=subprocess.check_output(['systemctl','show','work15-ai','-p','MainPID','--value'],text=True).strip()
        if not pid.isdigit() or int(pid)<2:raise ValueError('SERVICE_NOT_RUNNING')
        args=Path('/proc/'+pid+'/cmdline').read_bytes().rstrip(b'\0').decode().split('\0')
        if '--db' not in args:raise ValueError('SERVICE_DB_ARGUMENT_MISSING')
        db=args[args.index('--db')+1]
    print(json.dumps(inventory(db,opts.archive),ensure_ascii=False,default=str,indent=2))


if __name__=='__main__':
    main()
