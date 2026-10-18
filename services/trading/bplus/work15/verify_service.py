"""Actual authenticated HTTP + actual SDK execution + process restart checks."""
from pathlib import Path
import argparse,asyncio,copy,json,os,secrets,socket,subprocess,sys,tempfile,time
import httpx,numpy as np,pandas as pd
from ..work13.data import dump
from .workflow import build,GUARD

def free_port():
    with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]

async def run_sdk(spec,base,token,storage):
    from programgarden import WorkflowExecutor
    runtime=copy.deepcopy(spec)
    for c in runtime['credentials']:c['data']={'token':token}
    ex=WorkflowExecutor();valid=ex.validate(runtime);assert valid.is_valid,valid.model_dump_json()
    job=await ex.execute(runtime,context_params={'ai_service_base_url':base,'execution_permitted':False,'max_cycles':1},storage_dir=str(storage))
    await asyncio.wait_for(job._task,45)
    state=job.get_state();safe=json.loads(json.dumps(state,default=str))
    # The credential is never persisted in evidence files.
    assert token not in json.dumps(safe)
    return safe

def main(assets,out):
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True);assets=Path(assets).resolve();port=free_port();base=f'http://127.0.0.1:{port}';token=secrets.token_urlsafe(40)
    db=out/'work15_replay.sqlite';env={**os.environ,'WORK15_SERVICE_TOKEN':token};log=open(out/'service_process.log','w');proc=None
    def start(mode='REPLAY',database=db):
        p=subprocess.Popen([sys.executable,'-m','services.trading.bplus.work15.service','--assets',str(assets),'--db',str(database),'--mode',mode,'--port',str(port)],env=env,stdout=log,stderr=subprocess.STDOUT)
        deadline=time.monotonic()+25
        while time.monotonic()<deadline:
            if p.poll() is not None:raise RuntimeError('SERVICE_EXITED:'+str(p.returncode))
            try:
                if httpx.get(base+'/health',headers={'Authorization':'Bearer '+token},trust_env=False,timeout=1).status_code==200:return p
            except httpx.HTTPError:pass
            time.sleep(.1)
        p.terminate();raise RuntimeError('SERVICE_STARTUP_TIMEOUT')
    def stop(p):p.terminate();p.wait(timeout=10)
    results=[]
    try:
        proc=start();headers={'Authorization':'Bearer '+token}
        with httpx.Client(base_url=base,headers=headers,timeout=10,trust_env=False) as c:
            h=c.get('/health').json();assert h['execution_permitted'] is False
            assert httpx.get(base+'/health',trust_env=False).status_code==401
            assert c.post('/v1/infer',json={'execution_permitted':True}).status_code==422
            assert c.post('/orders',json={}).status_code==404
            state=asyncio.run(run_sdk(build(),base,token,out/'sdk_replay'))
            dump(out/'sdk_http_execution.json',state)
            assert state['nodes']['response_guard']['outputs']['result']['ok'] is True,state
            assert state['nodes']['virtual_journal']['outputs']['response']['status']=='JOURNALED',state
            assert c.get('/v1/ledger/status').json()['replay_rows']==1
            before=c.get('/v1/ledger/status').json()['journal']
            snap=c.get('/v1/snapshot').json();response=c.post('/v1/infer',json={'event_id':snap['event_id'],'execution_permitted':False}).json();assert response['duplicate']
            cases=json.loads((assets/'cases.json').read_text());case=next(z for z in cases if z['id']==response['result']['case_id']);err=float(np.max(abs(np.array(response['result']['prediction'])-np.array(case['expected'][0]))));assert err<1e-10
            # Workflow has finished; the independent server process still answers.
            health_after=c.get('/health').json();assert proc.poll() is None and health_after['ready']
            results.append(dict(check='actual_authenticated_HTTP_and_SDK',passed=True,max_prediction_difference=err,workflow_completed=True,server_alive_after_workflow=True,observed_server_uptime_seconds=health_after['uptime_seconds'],twentyfour_hours_proven=False))
        stop(proc);proc=start()
        with httpx.Client(base_url=base,headers=headers,timeout=10,trust_env=False) as c:
            after=c.get('/v1/ledger/status').json()['journal'];assert before==after
            response=c.post('/v1/journal',json={'inference_id':snap['event_id'],'execution_permitted':False}).json();assert response['receipt']['duplicate']
            assert c.get('/v1/ledger/status').json()['replay_rows']==1
            results.append(dict(check='process_restart_journal_idempotency',passed=True,before=before,after=after,forward_rows=1))
        stop(proc);proc=start('SHADOW',out/'work15_shadow_qa.sqlite')
        shadow=asyncio.run(run_sdk(build(),base,token,out/'sdk_shadow'))
        assert shadow['nodes']['blocked_data']['state']=='completed',shadow
        time.sleep(1.2)
        health=httpx.get(base+'/health',headers=headers,trust_env=False).json();assert health['auto_shadow_ticks']>=1 and health['auto_shadow_status']=='BLOCKED_DATA_OR_CIRCUIT'
        dump(out/'sdk_no_live_data_block.json',shadow);results.append(dict(check='no_live_data_cannot_infer',passed=True,real_time_MNQ='BLOCKED_MISSING_AUTHENTICATED_RECEIPTS',independent_background_ticks=health['auto_shadow_ticks'],background_status=health['auto_shadow_status']))
        stop(proc);proc=None
        # Real connection-refusal fallback using the same full SDK JSON.
        unavailable=asyncio.run(run_sdk(build(),base,token,out/'sdk_offline'))
        assert unavailable['nodes']['blocked_health']['state']=='completed',unavailable
        dump(out/'sdk_connection_failure.json',unavailable);results.append(dict(check='real_connection_refusal_HOLD_BLOCKED',passed=True))
        # Actual network timeout, isolated synthetic delay server (no market data).
        from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
        import threading
        class Slow(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                time.sleep(2)
                try:self.send_response(200);self.end_headers();self.wfile.write(b'{}')
                except (BrokenPipeError,ConnectionResetError):pass
        slow=ThreadingHTTPServer(('127.0.0.1',0),Slow);threading.Thread(target=slow.serve_forever,daemon=True).start()
        test_spec=build()
        for n in test_spec['nodes']:
            if n['type']=='HTTPRequestNode':n['timeout_seconds']=1
        timed=asyncio.run(run_sdk(test_spec,f'http://127.0.0.1:{slow.server_port}',token,out/'sdk_timeout'));slow.shutdown();slow.server_close()
        assert timed['nodes']['blocked_health']['state']=='completed';assert timed['nodes']['blocked_health']['outputs']['data']['operational_side']=='HOLD'
        dump(out/'sdk_timeout.json',timed);results.append(dict(check='actual_HTTP_timeout_HOLD_BLOCKED',passed=True,test_scope='SYNTHETIC_DELAY_NETWORK_QA_NOT_LIVE_DATA'))
        # Real CodeNode sandbox evaluation of old responses, with no model code.
        now=pd.Timestamp.now(tz='UTC');old={'schema_version':'work15.http.v1','generated_at':(now-pd.Timedelta(minutes=5)).isoformat(),'valid_until':(now-pd.Timedelta(minutes=4)).isoformat(),'status':'INFERRED','ready':True,'execution_permitted':False,'approved_strategies':0,'operational_side':'HOLD','operational_quantity':0}
        code_spec={'id':'work15-stale-response-qa','name':'Work15 response guard QA','nodes':[{'id':'start','type':'StartNode'},{'id':'guard','type':'CodeNode','code':GUARD,'data':{'http_success':True,'response':old}}],'edges':[{'from':'start','to':'guard'}],'credentials':[]}
        result=asyncio.run(run_sdk(code_spec,base,token,out/'sdk_stale'));guard=result['nodes']['guard']['outputs']['result'];assert guard['ok'] is False and guard['reason']=='STALE_OR_FUTURE_RESPONSE';results.append(dict(check='actual_CodeNode_stale_response_BLOCKED',passed=True,result=guard))
        dump(out/'http_sdk_restart_results.json',dict(status='PASS_LOCAL_HTTP_SDK_RESTART',checks=results,external_deployment='BLOCKED_NO_AUTHORIZED_HOST',app_import='NOT_TESTED',app_AI_edit='NOT_TESTED',PC_off_cloud_continuity='BLOCKED_NO_HOST_NO_24H_OBSERVATION',execution_permitted=False,real_orders=0))
        print('PASS_HTTP_SDK_RESTART',len(results),flush=True)
    finally:
        if proc is not None and proc.poll() is None:stop(proc)
        log.close()
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--assets',default='work15/assets');a.add_argument('--out',default='work15/proof/http');v=a.parse_args();main(v.assets,v.out)
