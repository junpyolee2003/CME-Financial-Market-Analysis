"""Actual ProgramGarden HTTPRequestNode -> local W1/B+ coordinator.

No broker/account nodes, hosted execution, external source or operational model.
The capability is newly generated local QA material, never printed/saved.
"""
import asyncio
import json
import secrets
import sys
import tempfile
import threading
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from services.trading.bplus.w2.coordinator import ManagedRuntime
from services.trading.bplus.w2.server import LoopbackServer,context_to_wire
from services.trading.bplus.w2.contracts import make_request
from services.trading.bplus.w1.qa import T,qa_event,qa_inputs,qa_registry
from services.trading.bplus.validation import content_hash


async def main():
    from programgarden import WorkflowExecutor
    with tempfile.TemporaryDirectory(prefix='w2-hybrid-') as directory:
        path=Path(directory)
        runtime=ManagedRuntime(path/'Q.sqlite3',role='SYNTHETIC_QA',owner='W2-HYBRID',now=T,
            initialize=True,registry=[qa_registry()],lease_seconds=3600)
        capability=secrets.token_hex(32)
        server=LoopbackServer(('127.0.0.1',0),runtime,capability=capability,snapshot_root=path/'snapshots')
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        executor=WorkflowExecutor(allow_code_node=True);cases=[];outputs=[]
        f,l,b=qa_inputs();event=qa_event(identity='pg-process')
        process_payload={'event':event,'context':context_to_wire({'frames':f,'layers':l,'bridge':b})}
        requests=[('STATUS','status',{}),('PROCESS','pg-process',process_payload),
                  ('PROCESS','pg-process',process_payload),('KILL','kill',{'at_utc':T.isoformat()}),
                  ('SNAPSHOT','snapshot',{})]
        try:
            for index,(operation,rid,payload) in enumerate(requests):
                request=make_request(operation,payload,role=runtime.role,request_id=rid,manifest_hash=runtime.manifest_hash)
                workflow={'id':'w2-loopback-hybrid','version':'1.0.0','name':'W2 locked local hybrid QA',
                    'nodes':[{'id':'start','type':'StartNode'},{'id':'rpc','type':'HTTPRequestNode',
                        'method':'POST','url':'http://127.0.0.1:'+str(server.server_address[1])+'/w2/v1',
                        'body':request,'headers':{'X-W2-Local-Capability':capability},'auth_required':False,'timeout_seconds':15}],
                    'edges':[{'from':'start','to':'rpc'}],'credentials':[]}
                valid=executor.validate(workflow)
                if not valid.is_valid:raise RuntimeError('W2_SDK_HTTP_SCHEMA_BLOCKED:'+str(valid.errors).replace(capability,'<REDACTED>'))
                job=await executor.execute(workflow,context_params={'dry_run':True,'max_cycles':1},storage_dir=str(path/('pg-'+str(index))))
                await asyncio.wait_for(job._task,30)
                node=job.get_state()['nodes']['rpc'];output=node['outputs']
                if node['state']!='completed' or output.get('status_code')!=200 or not output.get('success'):
                    raise RuntimeError('W2_SDK_HTTP_RUNTIME_BLOCKED:'+json.dumps(output).replace(capability,'<REDACTED>'))
                body=output['response']
                if isinstance(body,str):body=json.loads(body)
                assert body['execution_permitted'] is False
                assert body['cloud_state']=='CLOUD_HOSTING_PENDING_COUPON'
                outputs.append(body)
                cases.append({'case':operation+('_DUPLICATE' if index==2 else ''),'passed':True,
                    'response_hash':content_hash(body),'transport':'ACTUAL_SDK_HTTPRequestNode_TO_LOOPBACK'})
            assert outputs[1]==outputs[2]
            assert outputs[1]['payload']['decision']['quantity']>1
            assert outputs[3]['payload']['halted']
            assert outputs[4]['payload']['backup_method']=='SQLITE_BACKUP_API_COMMITTED_WAL_INCLUDED'
            snapshot=runtime.broker.snapshot();assert snapshot['fills']==[] and snapshot['state']['halted']
            receipt={'version':'w2.hybrid.sdk.receipt.v1','scope':'SYNTHETIC_QA_ONLY','cases':cases,'case_count':len(cases),
                'passed':True,'actual_sdk_http_calls':len(cases),'local_process_only':True,
                'hosted_programgarden_verified':False,'actual_cloud_deployed':False,'broker_nodes':0,
                'account_requests':0,'external_market_observations':0,'execution_permitted':False,
                'cloud_state':'CLOUD_HOSTING_PENDING_COUPON'}
            receipt['receipt_hash']=content_hash(receipt)
            target=ROOT/'data/runtime/competition2026/w2/cloud/hybrid_receipt.json';target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text(json.dumps(receipt,sort_keys=True,indent=2)+'\n')
            print(json.dumps(receipt,sort_keys=True,indent=2))
        finally:server.shutdown();server.server_close();thread.join(5)


if __name__=='__main__':asyncio.run(main())
