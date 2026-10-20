"""Read-only diagnosis of the Work15 AUTO_SHADOW_FAILED snapshot path.

Reads the running service command line and its research SQLite journal.
Never imports the service app, clears a circuit, creates a signal, or sends orders.
"""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import traceback

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    if os.geteuid()!=0:
        raise RuntimeError('ROOT_READ_ONLY_SERVICE_CONTEXT_REQUIRED')
    pid=subprocess.check_output(['systemctl','show','work15-ai','-p','MainPID','--value'],text=True).strip()
    if not pid.isdigit() or int(pid)<=1:
        raise RuntimeError('RUNNING_AI_PID_REQUIRED')
    args=Path('/proc/'+pid+'/cmdline').read_bytes().rstrip(b'\0').decode().split('\0')
    def flag(name):
        if name not in args or args.index(name)+1>=len(args):
            raise RuntimeError('MISSING_SERVICE_ARGUMENT_'+name.strip('-').upper())
        return args[args.index(name)+1]
    dbpath=Path(flag('--db')).resolve()
    assets=Path(flag('--assets')).resolve()
    if not dbpath.name.startswith('work15_'):
        raise RuntimeError('UNEXPECTED_DATABASE')
    uri='file:'+str(dbpath)+'?mode=ro'
    conn=sqlite3.connect(uri,uri=True)
    try:
        entries=conn.execute("SELECT payload FROM entries WHERE key LIKE 'obs:%' ORDER BY seq").fetchall()
        state=conn.execute("SELECT value FROM state WHERE key='circuit'").fetchone()
    finally:
        conn.close()
    import pandas as pd
    from services.trading.bplus.work15.features import shadow_frame,minute_features
    obs=[json.loads(e[0]) for e in entries]
    bars=[x for x in obs if x.get('kind')=='bar' and x.get('contract')=='MNQZ26']
    print('AUTO_SHADOW_READ_ONLY', 'observations',len(obs),'bars',len(bars),flush=True)
    print('CIRCUIT_REASON',json.loads(state[0]).get('reason') if state else 'NONE',flush=True)
    cases=json.loads((assets/'cases.json').read_text())
    if isinstance(cases,list):
        cases={x['id']:x for x in cases}
    case_id='w14_2025H2_linear_P_h240_net_selected'
    if '--case' in args:
        case_id=flag('--case')
    case=cases[case_id]
    if not bars:
        print('SNAPSHOT_BLOCKER NO_ACTUAL_COMPLETED_MNQ_BARS')
        return
    z=pd.DataFrame([{k:r[k] for k in ('open','high','low','close','volume')} for r in bars],
                   index=pd.DatetimeIndex([pd.Timestamp(r['start_at']) for r in bars]))
    try:
        x=minute_features(z)
        print('MINUTE_FEATURES_OK', 'rows',len(x),
              'warm_rows',int(x['warm'].fillna(False).sum()) if 'warm' in x else 'MISSING_WARM',flush=True)
    except Exception as exc:
        print('MINUTE_FEATURES_FAILURE',type(exc).__name__,flush=True)
        frames=traceback.extract_tb(exc.__traceback__)
        for frame in frames[-4:]:
            filename=Path(frame.filename).name
            print('FAULT_LOCATION',filename,frame.name,'line',frame.lineno,flush=True)
        # Continue to the full policy evaluation, which may now explicitly
        # classify an insufficient warmup as a blocked-but-healthy state.
    try:
        frame, blockers=shadow_frame(obs,pd.Timestamp.now(tz='UTC'),case,'MNQZ26')
        print('SHADOW_FRAME', 'READY' if frame is not None else 'BLOCKED',flush=True)
        print('SHADOW_BLOCKERS',json.dumps(blockers),flush=True)
    except Exception as exc:
        print('SHADOW_FRAME_FAILURE',type(exc).__name__,flush=True)
        for frame in traceback.extract_tb(exc.__traceback__)[-4:]:
            print('FAULT_LOCATION',Path(frame.filename).name,frame.name,'line',frame.lineno,flush=True)


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print('READ_ONLY_DIAGNOSTIC_BLOCKED',type(exc).__name__,flush=True)
        raise SystemExit(1)
