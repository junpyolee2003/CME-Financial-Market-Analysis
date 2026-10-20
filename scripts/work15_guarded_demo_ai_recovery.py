"""One-time manual DEMO-only AI diagnostic restart under explicit flat attestation.

This is an exceptional, separately operator-attested recovery path, NOT broker
verification or permission to trade. It does not modify the existing deploy
guard, systemd environment, any database, operator release or other services.
"""
import json,os,pathlib,sqlite3,subprocess,sys,time,urllib.request

ROOT=pathlib.Path(__file__).resolve().parents[1]
DB=ROOT/'data/runtime/competition2026/work15_broker_command.sqlite'
UNITS=('work15-ai','work15-shadow-receiver','work15-research-shadow','work15-research-readonly')

def call(*args):
    p=subprocess.run(args,capture_output=True,text=True,timeout=20)
    if p.returncode:raise RuntimeError('SYSTEM_COMMAND_FAILED_'+args[0])
    return p.stdout.strip()

def main():
    if os.geteuid()!=0:raise RuntimeError('ROOT_REQUIRED')
    for unit in UNITS:
        if call('systemctl','is-active',unit)!='active':raise RuntimeError('SERVICE_NOT_ACTIVE_'+unit)
    pid=call('systemctl','show','work15-ai','-p','MainPID','--value')
    if not pid.isdecimal() or int(pid)==0:raise RuntimeError('AI_PID_NOT_RUNNING')
    env=dict(pair.decode().split('=',1) for pair in pathlib.Path('/proc/'+pid+'/environ').read_bytes().split(bytes([0])) if b'=' in pair)
    if env.get('WORK15_ENTRY_DEPLOY_LOCK')!='1' or env.get('WORK15_BROKER_READ_RUNTIME')!='1':
        raise RuntimeError('DIAGNOSTIC_READ_ONLY_LOCK_NOT_SET')
    if not DB.is_file() or DB.is_symlink():raise RuntimeError('JOURNAL_MISSING_OR_SYMLINK')
    # SQLite uses true read-only URI; do not create/acquire the owner lock.
    db=sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True,timeout=2)
    try:
        db.execute('PRAGMA query_only=ON')
        if db.execute('SELECT COUNT(*) FROM command').fetchone()[0]!=0:
            raise RuntimeError('LOCAL_JOURNAL_CONTAINS_COMMANDS')
        if db.execute('SELECT COUNT(*) FROM work15_protection_consent WHERE closed=0').fetchone()[0]!=0:
            raise RuntimeError('ACTIVE_PROTECTION_CONSENT_EXISTS')
        if db.execute('SELECT COUNT(*) FROM work15_protective_attempt').fetchone()[0]!=0:
            raise RuntimeError('PROTECTIVE_ATTEMPTS_EXIST')
        if db.execute("SELECT value FROM gate WHERE key='kill'").fetchone()!=('1',):
            raise RuntimeError('ORDER_KILL_LATCH_NOT_ACTIVE')
    finally:db.close()
    token=env.get('WORK15_SERVICE_TOKEN','')
    if len(token)<32:raise RuntimeError('SERVICE_READ_AUTH_UNAVAILABLE')
    req=urllib.request.Request('http://127.0.0.1:8765/v1/operations/status',headers={'Authorization':'Bearer '+token})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=8) as r:
        state=json.load(r)
    broker=state.get('broker_runtime',{})
    if not isinstance(broker,dict):raise RuntimeError('BROKER_STATUS_UNAVAILABLE')
    if 'ENTRY_DEPLOY_LOCK_ACTIVE' not in state.get('blockers',[]):
        raise RuntimeError('ENTRY_LOCK_NOT_EFFECTIVE')
    # A valid independently verified exposure should use the normal guarded
    # deployer instead. This branch applies ONLY to blocked evidence.
    if broker.get('status') not in ('BLOCKED','NOT_CONNECTED','STALE','CONNECTED_EVIDENCE_BLOCKED','REST_ONLY_ACKLESS_OBSERVING'):
        raise RuntimeError('UNEXPECTED_BROKER_STATE')
    # A previously observed TC3-vs-REST ID namespace mismatch is allowed
    # ONLY as a read-only AI restart, not as an authorization to trade.
    # Any already latched integrity incident stays latched.
    if broker.get('status')=='CONNECTED_EVIDENCE_BLOCKED':
        known={'BROKER_REST_TC_FILL_RECONCILIATION_FAILED',
               'BROKER_TC_SUBSCRIPTION_ACK_MISSING',
               'BROKER_TC_INTEGRITY_FAULT_LATCHED'}
        if not set(broker.get('blockers',[]))<=known:
            raise RuntimeError('UNEXPECTED_BROKER_INTEGRITY_BLOCKERS')
    if state.get('execution_permitted') is True or state.get('order_authorized') is True:
        raise RuntimeError('ORDER_AUTHORIZATION_ACTIVE')
    print('PRECHECK_LOCAL_COMMANDS=0 OPEN_CONSENTS=0 PROTECTIVE_ATTEMPTS=0 KILL_LATCH=1')
    print('BROKER_INDEPENDENT_FLAT_VERIFIED=False')
    print('STOP: You must have just checked the IDENTICAL LS DEMO account in')
    print('the LS broker UI: 0 positions and 0 open orders.')
    print('Historical fully closed/cancelled DEMO orders are permitted.')
    answer=input('Type DEMO FLAT ZERO ORDERS to authorize AI-only diagnostic restart: ').strip()
    if answer!='DEMO FLAT ZERO ORDERS':
        print('RESTART_CANCELLED');return
    # Prevent state drift during the prompt.
    if call('systemctl','show','work15-ai','-p','MainPID','--value')!=pid:
        raise RuntimeError('SERVICE_PID_CHANGED_DURING_ATTESTATION')
    verify=sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True,timeout=2)
    try:
        if verify.execute('SELECT COUNT(*) FROM command').fetchone()[0]!=0:
            raise RuntimeError('NEW_LOCAL_COMMAND_DURING_ATTESTATION')
    finally:verify.close()
    print('RESTARTING_ONLY_WORK15_AI',flush=True)
    call('systemctl','restart','work15-ai')
    for _ in range(20):
        if call('systemctl','is-active','work15-ai')=='active':
            try:
                pid2=call('systemctl','show','work15-ai','-p','MainPID','--value')
                if pid2.isdecimal() and int(pid2)!=int(pid):break
            except RuntimeError:pass
        time.sleep(1)
    else:raise RuntimeError('AI_RESTART_NOT_CONFIRMED')
    # The updated code reports failure_stage on failure; never echo secrets.
    output={}
    for _ in range(15):
        try:
            req=urllib.request.Request('http://127.0.0.1:8765/v1/broker/status',headers={'Authorization':'Bearer '+token})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=5) as reply:
                output=json.load(reply).get('broker',{})
            if output.get('failure_stage') or output.get('status') in ('BROKER_EVIDENCE_VERIFIED','REST_ONLY_ACKLESS_OBSERVING'):break
        except Exception:pass
        time.sleep(2)
    print('BROKER_DIAGNOSTIC',json.dumps({k:output.get(k) for k in ('status','blockers','failure_stage','error_class','tc_subscription_acknowledged','protective_supervisor_running','protective_dispatch','protection','rest_tc_crosscheck')},ensure_ascii=False))
    for unit in UNITS:print('UNIT',unit,call('systemctl','is-active',unit))
    print('ENTRY_LOCK_PRESERVED=1; NO_ORDER_SENT_BY_RECOVERY')

if __name__=='__main__':
    try:main()
    except Exception as exc:
        code=str(exc) if isinstance(exc,RuntimeError) and str(exc).replace('_','').isalnum() else type(exc).__name__
        print('RECOVERY_BLOCKED',code)
        sys.exit(1)
