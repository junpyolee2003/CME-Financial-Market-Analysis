"""One existing-VM deployment, real read-only startup and bounded observation.

Never creates/activates a paper release, generates a signing key or sends an
order. A known-error recovery request itself verifies live broker-flat first.
"""
import sys
import getpass,hashlib,json,os,pathlib,re,subprocess,time,urllib.request,urllib.error,pwd,secrets
from datetime import datetime,timezone,timedelta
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
    observed_at=broker.get('observed_at','')
    try:age=(datetime.now(timezone.utc)-datetime.fromisoformat(observed_at)).total_seconds()
    except (ValueError,TypeError):age=9999
    ackless_flat=(broker.get('status')=='REST_ONLY_ACKLESS_OBSERVING'
                  and broker.get('protection',{}).get('status')=='FLAT_CONFIRMED'
                  and broker.get('unknown_commands')==0 and 0<=age<=15
                  and len(broker.get('tr_results',{}))==4
                  and all(v.get('verified') is True for v in broker['tr_results'].values()))
    if before.get('protective_exit_executor')!='NOT_CONNECTED' and not never_started and not ackless_flat:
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
    operator_env=runtime_dir/'work15_operator.env'
    if operator_env.exists():extra+='EnvironmentFile="'+str(operator_env)+'"\n'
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
    if '--activate-approved-demo' in sys.argv:
        activate_approved_demo(request,ai_env,runtime_dir,identity)


def activate_approved_demo(request,previous_env,runtime_dir,identity):
    """Operator-invoked final transition for the explicitly approved DEMO scope.

    Running the activation flag is the local operator signing action. It does
    not create a signal or transmit a test order. Every real entry still uses
    PG Claim + current model/broker/risk evidence and single-owner journal.
    """
    from services.trading.bplus.work15 import paper_release
    _,state=request('/v1/operations/status');broker=state.get('broker_runtime',{})
    if (broker.get('status')!='BROKER_EVIDENCE_VERIFIED'
        or broker.get('protection',{}).get('status')!='FLAT_CONFIRMED'
        or broker.get('unknown_commands')!=0
        or not broker.get('execution_stream_evidence',{}).get('ready')):
        raise RuntimeError('ACTIVATION_REQUIRES_CURRENT_VERIFIED_FLAT_AND_STREAM')
    if state.get('control',{}).get('workflow_active') is not False:
        raise RuntimeError('ACTIVATE_WHILE_PG_STOPPED_THEN_START_EXISTING_WORKFLOW')
    _,diag=request('/v1/programgarden/diagnostics')
    if diag.get('circuit_state'):raise RuntimeError('ACTIVATION_CIRCUIT_STILL_OPEN')
    if (diag.get('model_release_status')!='ACTIVE'
        or not diag.get('model_release_id')
        or not re.fullmatch('[0-9a-f]{64}',str(diag.get('model_release_hash','')))):
        raise RuntimeError('ACTIVE_FROZEN_MODEL_IDENTITY_REQUIRED')
    if diag.get('inference_present') is not True or diag.get('inference_blockers'):
        raise RuntimeError('FROZEN_MODEL_RUNTIME_INPUT_NOT_READY_ENTRY_LOCK_RETAINED')
    account=previous_env.get('WORK15_EXPECTED_ACCOUNT_SHA256','')
    if not re.fullmatch('[0-9a-f]{64}',account):raise RuntimeError('EXISTING_ACCOUNT_HASH_REQUIRED')
    current=environment('work15-ai');secret=current.get('WORK15_OPERATOR_SIGNING_KEY','')
    if not secret:secret=secrets.token_urlsafe(48)
    if len(secret)<32:raise RuntimeError('OPERATOR_SIGNING_KEY_INVALID')
    now=datetime.now(timezone.utc)
    consent=dict(scope='LS_DEMO_ONLY',project_id=paper_release.PROJECT,contract='MNQZ26',max_quantity=1,
        entry_owner='PROGRAMGARDEN',account_sha256=account,
        model_release_id=diag['model_release_id'],model_release_hash=diag['model_release_hash'],
        not_before=now.isoformat(),expires_at=(now+timedelta(hours=24)).isoformat(),
        allow_entries=True,allow_protection=True,max_entry_commands=1000)
    document={'consent':consent,'signature':paper_release.sign(consent,secret)}
    paper_release.verify(document,secret)
    release=runtime_dir/'work15_approved_demo_release.json';envfile=runtime_dir/'work15_operator.env'
    def private_write(path,data,*,uid=0,gid=0):
        if path.is_symlink():raise RuntimeError('OPERATOR_FILE_SYMLINK_REFUSED')
        import tempfile
        fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.approved_demo_')
        try:
            os.fchmod(fd,0o600);os.fchown(fd,uid,gid)
            with os.fdopen(fd,'w') as f:f.write(data);f.flush();os.fsync(f.fileno())
            os.replace(tmp,path)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    private_write(release,json.dumps(document,sort_keys=True),uid=identity.pw_uid,gid=identity.pw_gid)
    private_write(envfile,'WORK15_OPERATOR_SIGNING_KEY='+json.dumps(secret)+'\nWORK15_PAPER_RELEASE_FILE='+json.dumps(str(release))+'\n')
    dropin=pathlib.Path('/etc/systemd/system/work15-ai.service.d/work15-operational-wiring.conf')
    config=dropin.read_text()
    # First load the signed scope under the existing entry lock.
    if 'EnvironmentFile="'+str(envfile)+'"' not in config:config+='EnvironmentFile="'+str(envfile)+'"\n'
    dropin.write_text(config);shell('systemctl','daemon-reload');shell('systemctl','restart','work15-ai')
    ready=False
    for n in range(90):
        time.sleep(1)
        if n%20==0:print('WAITING_FOR_BOUND_DEMO_REDUCER',n,flush=True)
        try:
            _,s=request('/v1/operations/status');b=s.get('broker_runtime',{})
            ready=(b.get('status')=='BROKER_EVIDENCE_VERIFIED'
                and b.get('protection',{}).get('status')=='FLAT_CONFIRMED'
                and b.get('protection',{}).get('exit_transport_ready') is True
                and b.get('unknown_commands')==0)
            if ready:break
        except (urllib.error.URLError,TimeoutError):continue
    if not ready:raise RuntimeError('SIGNED_DEMO_REDUCER_NOT_READY_ENTRY_LOCK_RETAINED')
    # Final local activation; journal kill remains until a real Claim's signed
    # operational admission rearms it. No direct SQL latch reset or fake ACK.
    if 'WORK15_ENTRY_DEPLOY_LOCK=1' not in config:raise RuntimeError('EXPECTED_ENTRY_LOCK_CONFIGURATION_REQUIRED')
    config=config.replace('WORK15_ENTRY_DEPLOY_LOCK=1','WORK15_ENTRY_DEPLOY_LOCK=0')
    dropin.write_text(config);shell('systemctl','daemon-reload');shell('systemctl','restart','work15-ai')
    print('DEMO_OPERATOR_RELEASE_INSTALLED: MNQZ26 MAX_POSITION=1 ENTRY_OWNER=PROGRAMGARDEN VALID_HOURS=24',flush=True)
    print('ENTRY_DEPLOY_LOCK=0; JOURNAL_REARM_ONLY_BY_SIGNED_CLAIM; NO_TEST_ORDER_SENT',flush=True)
    for n in range(90):
        time.sleep(1)
        try:
            _,s=request('/v1/operations/status');_,signal=request('/v1/programgarden/signal')
            b=s.get('broker_runtime',{})
            if (b.get('status')=='BROKER_EVIDENCE_VERIFIED'
                and b.get('protection',{}).get('exit_transport_ready') is True
                and set(s.get('blockers',[])) <= {'PG_LEASE_INACTIVE'}):
                print('FINAL_DEMO_STATE',json.dumps({'status':s.get('status'),'blockers':s.get('blockers'),
                    'control':s.get('control'),'stream':b.get('execution_stream_evidence'),
                    'protection':b.get('protection'),'signal':signal.get('signal'),
                    'signal_status':signal.get('status'),'signal_reason':signal.get('reason'),
                    'paper_blocker':signal.get('paper_blocker')},ensure_ascii=False),flush=True)
                return
        except (urllib.error.URLError,TimeoutError):continue
    # Revert just the entry activation if readiness cannot be regained.
    dropin.write_text(config.replace('WORK15_ENTRY_DEPLOY_LOCK=0','WORK15_ENTRY_DEPLOY_LOCK=1'))
    shell('systemctl','daemon-reload');shell('systemctl','restart','work15-ai')
    raise RuntimeError('FINAL_BROKER_NOT_READY_ENTRY_LOCK_RESTORED')

if __name__=='__main__':
    try:main()
    except Exception as exc:
        # Fixed classifications only, no exception text/raw broker payloads.
        message=str(exc)
        code=message if type(exc) is RuntimeError and message.replace('_','').isalnum() else type(exc).__name__.upper()
        print('DEPLOYMENT_BLOCKED',code,flush=True)
        raise SystemExit(1)
