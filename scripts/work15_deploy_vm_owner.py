"""One locked existing-VM deployment. No signing, unlock, order, or new worker.

Read the OLD running service's broker evidence before a fast-forward/restart.
Can be piped from the authenticated fetched Git branch with --root specified.
"""
import argparse,json,os,pwd,re,subprocess,time,urllib.request,urllib.error
from pathlib import Path
from datetime import datetime,timezone

UNITS=('work15-ai','work15-shadow-receiver','work15-research-shadow','work15-research-readonly')
BRANCH='work15-programgarden-model-inference-20261018'
def run(args):
    p=subprocess.run(args,capture_output=True,text=True,timeout=30)
    if p.returncode:raise RuntimeError('LOCAL_COMMAND_FAILED_'+args[0].replace('/','_'))
    return p.stdout.strip()
def env_for(unit):
    pid=run(['systemctl','show',unit,'-p','MainPID','--value'])
    if not pid.isdigit() or int(pid)<1:raise RuntimeError('EXISTING_SERVICE_NOT_RUNNING')
    return dict(v.decode().split('=',1) for v in Path('/proc/'+pid+'/environ').read_bytes().split(b'\0') if b'=' in v)
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def main():
    p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--expected-commit',required=True)
    args=p.parse_args();root=Path(args.root).resolve()
    if os.geteuid()!=0:raise RuntimeError('EXISTING_SYSTEMD_ACCESS_REQUIRED')
    if not re.fullmatch('[0-9a-f]{40}',args.expected_commit):raise RuntimeError('EXACT_COMMIT_REQUIRED')
    username=run(['systemctl','show','work15-ai','-p','User','--value'])
    if not username:raise RuntimeError('EXISTING_SERVICE_USER_REQUIRED')
    pwd.getpwnam(username)  # validate; never change the service user
    def git(*parts):return run(['sudo','-u',username,'git','-C',str(root),*parts])
    for unit in UNITS:
        if run(['systemctl','is-active',unit])!='active':raise RuntimeError('EXISTING_SERVICE_NOT_ACTIVE')
    previous_env=env_for('work15-ai')
    if previous_env.get('WORK15_ENTRY_DEPLOY_LOCK')!='1':raise RuntimeError('ENTRY_LOCK_MUST_ALREADY_BE_ACTIVE')
    token=previous_env.get('WORK15_SERVICE_TOKEN','')
    if len(token)<32:raise RuntimeError('EXISTING_SERVICE_AUTHENTICATION_UNAVAILABLE')
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def request(path,body=None):
        req=urllib.request.Request('http://127.0.0.1:8765'+path,
            data=None if body is None else json.dumps(body).encode(),
            headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
        try:
            with client.open(req,timeout=10) as r:return r.status,json.load(r)
        except urllib.error.HTTPError as e:return e.code,json.load(e)
    def require_current_flat():
        code,operations=request('/v1/operations/status');broker=operations.get('broker_runtime',{})
        protection=broker.get('protection',{})
        try:age=(datetime.now(timezone.utc)-datetime.fromisoformat(broker['observed_at'].replace('Z','+00:00'))).total_seconds()
        except (ValueError,TypeError,KeyError):age=999
        if (code!=200 or operations.get('control',{}).get('workflow_active') is not False
            or broker.get('status') not in ('BROKER_EVIDENCE_VERIFIED','REST_ONLY_ACKLESS_OBSERVING')
            or not 0<=age<=15 or protection.get('status')!='FLAT_CONFIRMED'
            or protection.get('pending_count')!=0 or broker.get('unknown_commands')!=0):
            raise RuntimeError('DEPLOYMENT_REQUIRES_CURRENT_FLAT_NO_PENDING_NO_UNKNOWN_PG_STOPPED')
        return broker
    require_current_flat()
    if git('branch','--show-current')!=BRANCH:raise RuntimeError('EXISTING_BRANCH_MISMATCH')
    if git('status','--porcelain','--untracked-files=no'):raise RuntimeError('TRACKED_CHANGES_MUST_BE_PRESERVED')
    previous=git('rev-parse','HEAD')
    if git('rev-parse','FETCH_HEAD')!=args.expected_commit:raise RuntimeError('FETCHED_COMMIT_MISMATCH')
    git('merge-base','--is-ancestor',previous,args.expected_commit)
    backup=root/'data/runtime/competition2026/deployment_backups'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup.mkdir(parents=True,mode=0o700);backup.chmod(0o700)
    (backup/'previous_commit.txt').write_text(previous+'\n')
    # Track the old unit privately for review/rollback; never print its secrets.
    unit=run(['systemctl','cat','work15-ai'])
    (backup/'work15-ai-unit.private').write_text(unit);(backup/'work15-ai-unit.private').chmod(0o600)
    git('merge','--ff-only',args.expected_commit)
    python=root/'.venv-work15/bin/python'
    checks=['tests/test_work15_vm_entry_owner.py','tests/test_work15_signed_sdk_dispatch.py',
        'tests/test_work15_protective_transport_staging.py','tests/test_work15_multicontract_fill_protection.py',
        'tests/test_work15_protective_supervision.py','tests/test_work15_cloud_order_risk_binding.py',
        'tests/test_work15_sdk_runtime_sizing_integration.py']
    # Use installed dependencies only. No package install or model validation.
    checked=subprocess.run(['sudo','-u',username,str(python),'-m','unittest',
        'tests.test_work15_vm_entry_owner','tests.test_work15_signed_sdk_dispatch',
        'tests.test_work15_protective_transport_staging','tests.test_work15_protective_supervision'],
        cwd=root,capture_output=True,text=True,timeout=60)
    if checked.returncode:raise RuntimeError('DEPLOYMENT_CODE_CHECKS_FAILED_OLD_PROCESS_RETAINED')
    print('NON_ORDER_CODE_CHECKS=PASS',flush=True)
    # Recheck immediately before interrupting the old independent protector.
    require_current_flat()
    parent=Path('/etc/systemd/system/work15-ai.service.d');parent.mkdir(exist_ok=True)
    environment=parent/'zzzz-work15-vm-owner.env';dropin=parent/'zzzz-work15-vm-owner.conf'
    for path in (environment,dropin):
        if path.is_symlink():raise RuntimeError('DEPLOYMENT_SYMLINK_REFUSED')
        if path.exists():
            dst=backup/path.name;dst.write_bytes(path.read_bytes());dst.chmod(0o600)
    environment.write_text('WORK15_ENTRY_EXECUTION_OWNER=WORK15_VM\nWORK15_ENTRY_DEPLOY_LOCK=1\n'
        'WORK15_VM_ENTRY_DISPATCH_ENABLED=0\nWORK15_DEPLOYED_COMMIT='+args.expected_commit+'\n')
    environment.chmod(0o600)
    dropin.write_text('[Service]\nEnvironmentFile='+str(environment)+'\n');dropin.chmod(0o644)
    run(['systemctl','daemon-reload']);run(['systemctl','restart','work15-ai'])
    effective=env_for('work15-ai')
    if any(effective.get(k)!=v for k,v in {'WORK15_ENTRY_EXECUTION_OWNER':'WORK15_VM',
        'WORK15_ENTRY_DEPLOY_LOCK':'1','WORK15_VM_ENTRY_DISPATCH_ENABLED':'0'}.items()):
        raise RuntimeError('EFFECTIVE_LOCKED_VM_OWNER_CONFIGURATION_MISMATCH')
    for _ in range(25):
        try:
            code,state=request('/v1/programgarden/execution-status')
            if code==200:break
        except (urllib.error.URLError,TimeoutError):pass
        time.sleep(1)
    else:raise RuntimeError('NEW_API_STARTUP_NOT_CONFIRMED_ENTRY_LOCK_RETAINED')
    # This route is provably no-dispatch even without a lease or current model.
    code,dry=request('/v1/programgarden/entry/execute',{'command_id':'0'*64,'generation':1,'dry_run':True})
    if code!=200 or dry.get('transport_attempted') is not False:
        raise RuntimeError('NON_ORDER_API_CHECK_NOT_CONFIRMED')
    for route in ('/v1/programgarden/execution-status','/v1/broker/status','/v1/programgarden/signal'):
        code,data=request(route)
        safe={k:data.get(k) for k in ('status','execution_owner','deployed_commit','entry_deploy_locked',
            'vm_entry_dispatch_enabled','signal','reason','paper_blocker','execution_permitted','order_authorized') if k in data}
        if route=='/v1/broker/status':
            broker=data.get('broker',{});safe.update(broker_status=broker.get('status'),
                protection_status=broker.get('protection',{}).get('status'),
                exit_transport_ready=broker.get('protection',{}).get('exit_transport_ready'))
        print(json.dumps({'endpoint':route,'http':code,**safe},ensure_ascii=False),flush=True)
    for unit in UNITS:print('SERVICE',unit,run(['systemctl','is-active',unit]),flush=True)
    print('DEPLOYED_COMMIT',git('rev-parse','HEAD'),flush=True)
    print('ENTRY_DEPLOY_LOCK=1; VM_DISPATCH=0; RELEASE_NOT_CREATED; ORDER_REQUESTS=0',flush=True)
if __name__=='__main__':
    try:main()
    except Exception as exc:
        code=str(exc) if type(exc) is RuntimeError and str(exc).replace('_','').isalnum() else type(exc).__name__.upper()
        print('DEPLOYMENT_BLOCKED',code,flush=True);raise SystemExit(1)
