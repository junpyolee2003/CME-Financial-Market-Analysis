"""One existing-VM deployment, real read-only startup and bounded observation.

Never creates/activates a paper release, generates a signing key or sends an
order. A known-error recovery request itself verifies live broker-flat first.
"""
import sys
import getpass,hashlib,json,os,pathlib,re,subprocess,time,urllib.request,urllib.error,pwd
from importlib.metadata import version

ROOT=pathlib.Path(__file__).resolve().parents[1]
UNITS=('work15-ai','work15-shadow-receiver','work15-research-shadow','work15-research-readonly')

def shell(*args):
    p=subprocess.run(args,capture_output=True,text=True,timeout=15)
    if p.returncode:raise RuntimeError('SYSTEM_COMMAND_FAILED_'+args[0])
    return p.stdout.strip()

def environment(unit):
    pid=shell('systemctl','show',unit,'--property=MainPID','--value')
    if not pid.isdigit() or int(pid)==0:raise RuntimeError('EXISTING_SERVICE_NOT_RUNNING')
    return dict(x.decode().split('=',1) for x in pathlib.Path('/proc/'+pid+'/environ').read_bytes().split(b'\0') if b'=' in x)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None

def main():
    os.chdir(ROOT)
    sys.path.insert(0,str(ROOT))
    if os.geteuid()!=0:raise RuntimeError('LOCAL_SYSTEMD_ACCESS_REQUIRED')
    if version('programgarden-finance')!='2.0.6':raise RuntimeError('EXPECTED_FINANCE_SDK_2_0_6')
    for unit in UNITS:
        if shell('systemctl','is-active',unit)!='active':raise RuntimeError('EXISTING_SERVICE_NOT_ACTIVE')
    ai_env=environment('work15-ai');receiver_env=environment('work15-shadow-receiver')
    token=ai_env.get('WORK15_SERVICE_TOKEN','')
    if len(token)<32:raise RuntimeError('EXISTING_AI_TOKEN_MISSING')
    if shell('systemctl','show','work15-ai','--property=User','--value')!=shell('systemctl','show','work15-shadow-receiver','--property=User','--value'):
        raise RuntimeError('SHARED_TOKEN_SERVICE_USERS_DIFFER_NO_AUTOMATIC_PERMISSION_CHANGE')
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def request(route,body=None):
        r=urllib.request.Request('http://127.0.0.1:8765'+route,
            data=json.dumps(body).encode() if body is not None else None,
            headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
        with client.open(r,timeout=15) as reply:return reply.status,json.load(reply)
    _,before=request('/v1/operations/status')
    # Never restart an already-running protector over unknown/open exposure.
    # The original deployed source explicitly reported NOT_CONNECTED. For
    # subsequent applications require independently verified flat/no pending.
    broker=before.get('broker_runtime',{})
    never_started=(broker.get('protective_supervisor_running') is False
                   and broker.get('protective_dispatch')=='NOT_CONNECTED'
                   and set(broker.get('blockers',[])) <= {
                       'BROKER_RUNTIME_FILENOTFOUNDERROR','BROKER_RUNTIME_SHARED_DEMO_TOKEN_FILE_MISSING'}
                   and bool(broker.get('blockers')))
    if before.get('protective_exit_executor')!='NOT_CONNECTED' and not never_started:
        if (broker.get('status')!='BROKER_EVIDENCE_VERIFIED'
            or broker.get('protection',{}).get('status')!='FLAT_CONFIRMED'
            or broker.get('unknown_commands',1)!=0):
            raise RuntimeError('ACTIVE_PROTECTOR_RESTART_REQUIRES_VERIFIED_FLAT')
    expected=ai_env.get('WORK15_EXPECTED_ACCOUNT_SHA256','')
    if not re.fullmatch('[0-9a-f]{64}',expected):
        # An identity comparison, never a new account/OAuth connection.
        # Store only the hash; raw account is neither logged nor written.
        account=getpass.getpass('기존 대회 LS DEMO 계좌번호 확인(숨김 입력, 하이픈 제외; 빈 입력은 계좌검증 BLOCKED 유지): ').strip().replace('-','')
        if account:
            if not re.fullmatch('[0-9]{8,20}',account):raise RuntimeError('ACCOUNT_ID_FORMAT_INVALID')
            expected=hashlib.sha256(account.encode()).hexdigest()
        del account
    runtime_dir=ROOT/'data/runtime/competition2026';runtime_dir.mkdir(parents=True,exist_ok=True)
    # The old receiver unit has ProtectHome=read-only / ProtectSystem=strict.
    # Permit only its dedicated token+outbox directory, not the repository.
    receiver_dir=runtime_dir/'work15_receiver'
    if receiver_dir.is_symlink():raise RuntimeError('RECEIVER_DIRECTORY_SYMLINK_REFUSED')
    receiver_dir.mkdir(mode=0o700,exist_ok=True)
    username=shell('systemctl','show','work15-shadow-receiver','--property=User','--value')
    identity=pwd.getpwnam(username or 'root')
    os.chown(receiver_dir,identity.pw_uid,identity.pw_gid);receiver_dir.chmod(0o700)
    shared_token=receiver_dir/'work15_demo_token.json'
    shared_setting='Environment="WORK15_SHARED_DEMO_TOKEN_FILE='+str(shared_token)+'"\n'
    started=time.strftime('%Y-%m-%d %H:%M:%S UTC',time.gmtime())

    envfile=runtime_dir/'work15_receiver_ingest.env'
    if envfile.is_symlink():raise RuntimeError('ENV_FILE_SYMLINK_REFUSED')
    fd=os.open(envfile,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as f:
        os.fchmod(f.fileno(),0o600)
        f.write('WORK15_SERVICE_TOKEN='+json.dumps(token)+'\n')
    def dropin(unit,content):
        parent=pathlib.Path('/etc/systemd/system')/(unit+'.service.d');parent.mkdir(exist_ok=True)
        p=parent/'work15-operational-wiring.conf'
        if p.is_symlink():raise RuntimeError('DROPIN_SYMLINK_REFUSED')
        p.write_text('[Service]\n'+content);p.chmod(0o644)
    dropin('work15-shadow-receiver','EnvironmentFile="'+str(envfile)+'"\nEnvironment="WORK15_OVC_PRIMARY=1"\n'
        +shared_setting+'ReadWritePaths="'+str(receiver_dir)+'"\n')
    extra='Environment="WORK15_BROKER_READ_RUNTIME=1" "WORK15_ENTRY_DEPLOY_LOCK=1"\n'
    if expected:extra+='Environment="WORK15_EXPECTED_ACCOUNT_SHA256='+expected+'"\n'
    dropin('work15-ai',extra+shared_setting+'ReadWritePaths="'+str(runtime_dir)+'"\n')
    shell('systemctl','daemon-reload')
    shell('systemctl','restart','work15-shadow-receiver')
    shell('systemctl','restart','work15-ai')
    # Verify the restarted producer really uses the new environment, then
    # wait for its publication rather than misclassifying HTTP health as SDK readiness.
    running=environment('work15-shadow-receiver')
    if (running.get('WORK15_OVC_PRIMARY')!='1'
        or running.get('WORK15_SHARED_DEMO_TOKEN_FILE')!=str(shared_token)):
        raise RuntimeError('RECEIVER_EFFECTIVE_ENVIRONMENT_MISMATCH')
    for n in range(30):
        if shared_token.exists():
            # Validate privately; token values never reach stdout.
            from services.trading.bplus.work15.shared_demo_token import consume
            try:consume(shared_token)
            except ValueError:time.sleep(1);continue
            print('SHARED_DEMO_TOKEN_READY',str(shared_token),flush=True)
            break
        time.sleep(1)
    else:print('SHARED_DEMO_TOKEN_NOT_PUBLISHED',str(shared_token),flush=True)
    # Wait once for startup then one complete receiver minute. No repeated
    # broker probes, training/model archive tests or other-service restarts.
    for n in range(30):
        try:request('/health');break
        except (urllib.error.URLError,TimeoutError):time.sleep(1)
    else:raise RuntimeError('AI_HTTP_STARTUP_NOT_READY')
    print('DEPLOYED_EXISTING_SERVICES; ENTRY_DEPLOY_LOCK=1; NO_PAPER_RELEASE_CREATED',flush=True)
    for n in range(105):
        if n%20==0:print('WAITING_FOR_ONE_COMPLETE_OVC_MINUTE',n,flush=True)
        time.sleep(1)
        if n%5==0:
            _,diag=request('/v1/programgarden/diagnostics')
            if diag.get('operational_bar_count',0)>0:
                _,broker_state=request('/v1/broker/status')
                if broker_state.get('broker',{}).get('status')=='BROKER_EVIDENCE_VERIFIED':break
    code,recovery=request('/v1/operations/recover-known-internal-error',{'expected_reason':'INTERNAL_SERVICE_ERROR'})
    print('KNOWN_ERROR_RECOVERY',code,json.dumps({k:recovery[k] for k in ('status','blockers') if k in recovery}),flush=True)
    for unit in UNITS:print('SERVICE',unit,shell('systemctl','is-active',unit))
    for route in ('/v1/operations/status','/v1/programgarden/diagnostics','/v1/programgarden/signal','/v1/broker/status'):
        code,data=request(route)
        keep=('status','signal','reason','blockers','operational_bar_count','inference_present','inference_blockers','circuit_state','paper_blocker','execution_permitted','order_authorized','broker_runtime','broker','research_pipeline','control')
        print('RUNTIME',route,'HTTP',code,json.dumps({k:data[k] for k in keep if k in data},ensure_ascii=False),flush=True)
    raw=shell('journalctl','-u','work15-shadow-receiver','--since',started,'-n','100','-o','cat','--no-pager')
    for line in raw.splitlines():
        try:r=json.loads(line)
        except ValueError:continue
        if not isinstance(r,dict):continue
        if r.get('event') not in ('RECEIVER_RUNTIME','OVC_PRIMARY_INGEST','MINUTE_DIAGNOSTIC','MINUTE_CHART_CROSSCHECK','MINUTE_CHART_RECHECK') and r.get('status')!='DISCONNECTED_FAIL_CLOSED':continue
        keep=('event','status','reason','contract','start_at','end_at','messages','dual_clock_checked_messages','sum_trdq','totq_delta','differences','blockers','http_status','stream_fault_reasons','source','shared_token_file','ovc_primary_enabled','error_class','file_role','file_path','errno')
        print('RECEIVER',json.dumps({k:r[k] for k in keep if k in r}),flush=True)
    print('ORDERS_SENT_BY_DEPLOYMENT=0; EXISTING_RESEARCH_SERVICES_AND_CONTEST_LINK_PRESERVED')

if __name__=='__main__':
    try:main()
    except Exception as exc:
        # Fixed classifications only, no exception text/raw broker payloads.
        message=str(exc)
        code=message if type(exc) is RuntimeError and message.replace('_','').isalnum() else type(exc).__name__.upper()
        print('DEPLOYMENT_BLOCKED',code,flush=True)
        raise SystemExit(1)
