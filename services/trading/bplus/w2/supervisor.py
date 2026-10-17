"""Finite local process supervision; no hosted service or paid provisioning.

Standby contention is normal and never bypasses the existing shared SQLite
lease/fencing token. A fatal ledger owner exits and is not automatically retried.
"""
from datetime import datetime,timezone
import argparse
import json
import os
from pathlib import Path
import secrets
import signal
import time
import threading
import sqlite3
from .coordinator import ManagedRuntime
from .contracts import CLOUD_STATE
from .storage import StorageBlocked


def utc_now():return datetime.now(timezone.utc)


def write_status(path,payload):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name(path.name+'.'+str(os.getpid())+'.tmp')
    with temporary.open('w') as out:json.dump(payload,out,sort_keys=True,indent=2);out.flush();os.fsync(out.fileno())
    os.replace(temporary,path)


def deployment_preflight(*,coupon_available=False,host_authorized=False):
    return dict(schema_version='w2.deploy.preflight.v1',cloud_state=CLOUD_STATE,
        coupon_available=bool(coupon_available),host_authorized=bool(host_authorized),
        deployment_prepared=True,actual_cloud_deployed=False,paid_resources_created=0,
        multihost_ha_verified=False,execution_permitted=False,
        blockers=['HOST_ENTITLEMENT_AND_COUPON_NOT_VERIFIED','CONTAINER_RUNTIME_NOT_EXECUTED','AUTHORIZED_MARKET_SOURCE_NOT_CONNECTED'])


def supervise(path,*,owner,role,seconds,lease_seconds=2,heartbeat_seconds=.2,status_path,
              initialize=False,source_hash=None,model_policy_hash=None,registry=(),stop_path=None,
              serve_port=None,capability_file=None,snapshot_root=None):
    if not 0<heartbeat_seconds<lease_seconds/2:raise ValueError('W2_HEARTBEAT_BEFORE_LEASE_EXPIRY_REQUIRED')
    if not 0<seconds<=86400:raise ValueError('W2_FINITE_RUN_SECONDS_REQUIRED')
    stop=False
    def signal_stop(*_):
        nonlocal stop
        stop=True
    previous={}
    for sig in (signal.SIGTERM,signal.SIGINT):
        previous[sig]=signal.signal(sig,signal_stop)
    started=time.monotonic();runtime=None;acquisitions=0;server=None;server_thread=None
    try:
        while time.monotonic()-started<seconds and not stop and not (stop_path and Path(stop_path).exists()):
            now=utc_now()
            if runtime is None:
                try:
                    runtime=ManagedRuntime(path,role=role,owner=owner,now=now,registry=registry,
                        lease_seconds=lease_seconds,initialize=initialize,source_hash=source_hash,model_policy_hash=model_policy_hash)
                    acquisitions+=1
                    if serve_port is not None:
                        from .server import LoopbackServer
                        if not capability_file:raise ValueError('W2_LOCAL_CAPABILITY_FILE_REQUIRED')
                        cap=Path(capability_file).read_text().strip()
                        server=LoopbackServer(('127.0.0.1',serve_port),runtime,capability=cap,snapshot_root=snapshot_root)
                        server_thread=threading.Thread(target=server.serve_forever,daemon=True);server_thread.start()
                except RuntimeError as exc:
                    if str(exc)!='EXECUTION_OWNER_ALREADY_ACTIVE':raise
                    write_status(status_path,{'state':'STANDBY','owner':owner,'at_utc':now.isoformat(),
                        'cloud_state':CLOUD_STATE,'scope':'LOCAL_SHARED_SQLITE_ONLY','execution_permitted':False})
                    time.sleep(heartbeat_seconds);continue
            runtime.heartbeat(now)
            status=runtime.w2_status()
            write_status(status_path,dict(state='ACTIVE',owner=owner,at_utc=now.isoformat(),
                acquisitions=acquisitions,fence=status['fence'],manifest_hash=status['manifest_hash'],
                cloud_state=CLOUD_STATE,scope='LOCAL_SHARED_SQLITE_ONLY',execution_permitted=False))
            time.sleep(heartbeat_seconds)
        return {'state':'STOPPED','owner':owner,'acquisitions':acquisitions,'execution_permitted':False}
    except Exception as exc:
        write_status(status_path,{'state':'BLOCKED_REVIEW_REQUIRED','owner':owner,
            'error_type':type(exc).__name__,'cloud_state':CLOUD_STATE,'execution_permitted':False})
        raise
    finally:
        if server is not None:server.shutdown();server.server_close()
        if server_thread is not None:server_thread.join(3)
        for sig,handler in previous.items():signal.signal(sig,handler)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['init','run','standby','status','kill','snapshot','preflight','serve'])
    p.add_argument('--ledger');p.add_argument('--role',choices=['SYNTHETIC_QA','RETROSPECTIVE','SEALED_FORWARD'],default='RETROSPECTIVE')
    p.add_argument('--owner',default='w2-local');p.add_argument('--seconds',type=float,default=60)
    p.add_argument('--status-path',default='data/runtime/competition2026/w2/local.status.json')
    p.add_argument('--stop-path');p.add_argument('--source-hash');p.add_argument('--model-policy-hash')
    p.add_argument('--destination');p.add_argument('--port',type=int,default=8765);p.add_argument('--capability-file')
    args=p.parse_args(argv)
    if args.command=='preflight':return deployment_preflight()
    if not args.ledger:raise ValueError('W2_EXPLICIT_LEDGER_PATH_REQUIRED')
    if args.command=='status':
        from .storage import SafeSQLite
        store=SafeSQLite(args.ledger)
        with store.transaction() as db:
            lease=db.execute('SELECT owner,fence,expires FROM bplus_lease WHERE id=1').fetchone()
            pins=db.execute('SELECT manifest_hash FROM w2_runtime_pins WHERE id=1').fetchone()
            halted=json.loads(db.execute("SELECT value FROM paper_state WHERE key='halted'").fetchone()[0])
        return dict(owner=lease[0],fence=lease[1],lease_expires_at_utc=lease[2],manifest_hash=pins[0],
            halted=halted,integrity=store.integrity(),cloud_state=CLOUD_STATE,execution_permitted=False)
    if args.command in ('run','standby'):
        return supervise(args.ledger,owner=args.owner,role=args.role,seconds=args.seconds,status_path=args.status_path,
            source_hash=args.source_hash,model_policy_hash=args.model_policy_hash,stop_path=args.stop_path,
            serve_port=args.port if args.capability_file else None,capability_file=args.capability_file,snapshot_root=args.destination)
    runtime=ManagedRuntime(args.ledger,role=args.role,owner=args.owner,now=utc_now(),
        initialize=args.command=='init',source_hash=args.source_hash,model_policy_hash=args.model_policy_hash)
    if args.command=='init':return runtime.w2_status()
    if args.command=='status':return runtime.w2_status()
    if args.command=='kill':runtime.broker.halt('W2_OPERATOR_LOCAL_KILL',now=utc_now());return {'halted':True,'execution_permitted':False}
    if args.command=='snapshot':
        if not args.destination:raise ValueError('W2_NEW_SNAPSHOT_DESTINATION_REQUIRED')
        return runtime.store.backup_snapshot(args.destination)
    from .server import LoopbackServer
    if not args.capability_file:raise ValueError('W2_PRIVATE_LOCAL_CAPABILITY_FILE_REQUIRED')
    cap=Path(args.capability_file).read_text().strip()
    server=LoopbackServer(('127.0.0.1',args.port),runtime,capability=cap,snapshot_root=args.destination)
    # A finite foreground worker, no background/cloud persistence is asserted.
    server.timeout=.2;deadline=time.monotonic()+args.seconds
    try:
        while time.monotonic()<deadline:
            runtime.heartbeat(utc_now());server.handle_request()
    finally:server.server_close()
    return {'state':'STOPPED','cloud_state':CLOUD_STATE,'execution_permitted':False}


if __name__=='__main__':print(json.dumps(main(),sort_keys=True,indent=2))
