"""Optional historical WSL soak; not a required acceptance gate since Work7.

Current acceptance: services.trading.bplus.evidence.bounded_recovery.
Long-soak records remain evidence of their actual duration only.
"""
import argparse,json,sys,time
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.trading.bplus.evidence.durability import target_inventory,soak
from services.trading.bplus.evidence.asof import digest


def run(target,*,seconds=120,interval=60):
    if not 1<=seconds<=172800 or not .05<=interval<=300:raise ValueError('BOUNDED_HOST_SOAK_REQUIRED')
    target=Path(target).resolve();inventory=target_inventory(target)
    base={'version':'work3.host.acceptance.v1','inventory':inventory,'requested_soak_seconds':seconds,
      'scope':'WINDOWS_WSL2_EXT4_OFFLINE_QA_ONLY','G_INT3':'BLOCKED','approved_models':0,
      'approved_strategies':0,'account_requests':0,'external_orders':0,'execution_permitted':False}
    if not inventory['wsl_ext4_target_available']:
        return {**base,'status':'BLOCKED_TARGET_NOT_AVAILABLE','database_runs':0,'actual_elapsed_seconds':0,
          'long_soak_24h_pass':False}
    out=target/('work3_host_'+str(time.time_ns()));out.mkdir(mode=0o700)
    if target_inventory(out)['target']!=inventory['target']:raise ValueError('HOST_OUTPUT_MOUNT_CHANGED')
    started=time.monotonic();plan={**base,'started_at_utc':datetime.now(timezone.utc).isoformat()}
    (out/'plan.json').write_text(json.dumps(plan,indent=2)+'\n')
    try:
        from services.trading.bplus.w2.faults import run_crash_matrix,run_storage_errors
        from services.trading.bplus.w3.faults import run as w3_faults
        crashes=run_crash_matrix(out/'w2-crash');errors=run_storage_errors(out/'w2-errors');w3=w3_faults(out/'w3-faults')
        measured=soak(out,seconds=seconds,interval=interval,control=False)
        success=crashes['passed']==58 and errors['passed']==15 and w3['passed']==9
        result={**base,'status':'OFFLINE_QA_COMPLETED_NOT_G_INT3_APPROVAL' if measured.get('status')=='COMPLETED' else 'SOAK_INCOMPLETE_NOT_ACCEPTED','actual_elapsed_seconds':time.monotonic()-started,
          'w2_crash_passed':crashes['passed'],'w2_error_passed':errors['passed'],'w3_passed':w3['passed'],
          'soak':measured,'long_soak_24h_pass':success and measured['long_soak_24h_pass'],
          'historical_sqlite_root_cause_solved':False,'automatic_trading_resume':False}
    except BaseException as e:
        result={**base,'status':'FAILED_CLOSED','error_type':type(e).__name__,
          'actual_elapsed_seconds':time.monotonic()-started,'long_soak_24h_pass':False}
        (out/'failure.json').write_text(json.dumps(result,indent=2)+'\n');raise
    result['receipt_hash']=digest(result);(out/'receipt.json').write_text(json.dumps(result,indent=2)+'\n');return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--target',required=True);p.add_argument('--seconds',type=float,default=120);p.add_argument('--interval',type=float,default=60);p.add_argument('--out',required=True);a=p.parse_args()
    result=run(a.target,seconds=a.seconds,interval=a.interval)
    with Path(a.out).open('x') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(result,indent=2))
