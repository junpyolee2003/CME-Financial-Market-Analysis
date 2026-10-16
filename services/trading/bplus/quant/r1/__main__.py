"""Bounded foreground data-only JSONL consumer. No external endpoint or keys."""
import argparse,json,time
from pathlib import Path
from datetime import datetime,timezone
from .collector import Collector
from ..core_ml.forward import ForwardLedger
from ..core_ml.portable import core_digest

def atomic(path,value):
    temp=path.with_suffix('.tmp');temp.write_text(json.dumps(value,indent=2)+'\n');temp.replace(path)

def main():
    p=argparse.ArgumentParser(__doc__);p.add_argument('operation',choices=['run','status','stop']);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--models',type=Path);p.add_argument('--source',type=Path);p.add_argument('--calendar',type=Path);p.add_argument('--input',type=Path)
    p.add_argument('--seconds',type=int,default=0);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    if a.operation=='status':print((a.out/'status.json').read_text());return
    if a.operation=='stop':(a.out/'STOP').write_text('requested\n');print('STOP_REQUESTED_DATA_ONLY');return
    if not a.models:raise ValueError('FROZEN_RESEARCH_MODELS_REQUIRED')
    models={str(h):json.loads((a.models/(str(h)+'_TECHNICAL_ridge.json')).read_text()) for h in (5,15,60)}
    if not all((a.source,a.calendar,a.input)):
        # Freeze exactly chosen simple research baseline before a future feed;
        # no fake calendar/source authorization or hypothetical live observation.
        plan={'version':'r1.forward.unavailable.v1','model_hashes':{h:b['model_hash'] for h,b in models.items()},'source':'UNAVAILABLE',
            'feature_versions':{h:b['feature_version'] for h,b in models.items()},'preprocessing_hashes':{h:core_digest(b['transform']) for h,b in models.items()},
            'targets_minutes':[5,15,60],'cost_assumptions':{h:{k:b['config'][k] for k in ('commission_side_usd','slippage_ticks_side')} for h,b in models.items()},
            'decision_clock':'MEASURED_LOCAL_RECEIPT_AFTER_COMPLETED_BAR','roll_policy':'FIXED_MNQZ26_NEW_CONTRACT_REQUIRES_NEW_FROZEN_RUN','risk_policy':'NO_ORDERS_INDEPENDENT_RISKGATE_UNCHANGED',
            'source_commit':'cfd30839062bbddec8ea867c1b8fe03b064e510f','contract':'MNQZ26','research_approved':False,'registry_approved':False,'execution_permitted':False}
        now=datetime.now(timezone.utc)
        for h,b in models.items():
            ledger=ForwardLedger(a.out/('forward_'+h+'.sqlite3'))
            import sqlite3
            with sqlite3.connect(ledger.path) as db:old=db.execute('SELECT plan,model FROM freeze').fetchone()
            if old and old!=(core_digest(plan),core_digest(b)):raise ValueError('FROZEN_PLAN_CHANGED')
            if not old:ledger.freeze(b,plan,clock=now)
        atomic(a.out/'plan.json',plan);status={'version':'r1.forward.status.v1','status':'LIVE_DATA_BLOCKED_NO_AUTHORIZED_SOURCE',
            'forward_live_received_rows':0,'forward_predictions_preregistered':0,'matured_future_outcomes':0,'provider_verified':False,
            'research_models_frozen':3,'calendar_verified':False,'data_age_distribution_seconds':None,'first_received_utc':None,'last_received_utc':None,
            'hosted_background_worker_installed':False,'research_approved':False,'registry_approved':False,'execution_permitted':False,'asof_utc':now.isoformat()}
        atomic(a.out/'status.json',status);print(json.dumps(status));return
    c=Collector(a.out,models,json.loads(a.source.read_text()),json.loads(a.calendar.read_text()))
    if not c.source_allowed():c.stop();raise ValueError('NO_AUTHORIZED_MARKET_DATA_ONLY_SOURCE')
    deadline=time.monotonic()+max(0,a.seconds);offset=0;buffer='';identity=None;(a.out/'STOP').unlink(missing_ok=True)
    try:
        while True:
            c.acquire(datetime.now(timezone.utc))
            if a.input.exists():
                stat=a.input.stat();new_identity=(stat.st_dev,stat.st_ino)
                if identity is not None and (identity!=new_identity or stat.st_size<offset):offset=0;buffer=''
                identity=new_identity
                with a.input.open() as f:
                    f.seek(offset);data=f.read();offset=f.tell()
                buffer+=data
                while '\n' in buffer:
                    line,buffer=buffer.split('\n',1)
                    if line.strip():c.observe(json.loads(line))
            c.mature(datetime.now(timezone.utc));atomic(a.out/'status.json',c.status()|{'asof_utc':datetime.now(timezone.utc).isoformat()})
            if (a.out/'STOP').exists() or time.monotonic()>=deadline:break
            time.sleep(1)
    finally:
        c.stop();atomic(a.out/'status.json',c.status()|{'asof_utc':datetime.now(timezone.utc).isoformat(),'worker_stopped':True})
    print(json.dumps(c.status()))
if __name__=='__main__':main()
