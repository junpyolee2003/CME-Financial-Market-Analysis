"""Real transferred NQ provenance -> existing gate -> real offline CodeNode.

The comparison checks rejection/portability, not model profitability or desktop
hosting. No broker node, credentials, requests or registry promotions exist.
"""
import argparse,asyncio,inspect,json,sys,tempfile,importlib.metadata
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.trading.bplus.evidence.work3_market import read_bundle,frame,sha
from services.trading.bplus.evidence.asof import digest
from services.trading.bplus.w3.shadow import input_gate,REQUIRED,ALLOWED_INPUT_FIELDS,PROVENANCE_FIELDS
from services.trading.bplus.w1.contracts import timestamp


def gate_code():
    code='from datetime import datetime,timezone\nimport math,re\n'
    code+='REQUIRED='+repr(REQUIRED)+'\nALLOWED_INPUT_FIELDS=frozenset('+repr(sorted(ALLOWED_INPUT_FIELDS))+')\nPROVENANCE_FIELDS='+repr(PROVENANCE_FIELDS)+'\n'
    code+=inspect.getsource(timestamp)+'\n'+inspect.getsource(input_gate)
    code+='\ndef execute(data,params,context):\n    return input_gate(data["inputs"],data["decision_time_utc"])\n'
    return code


async def run(bundle,audit,out,workflow_out=None):
    from programgarden import WorkflowExecutor
    objects,source=read_bundle(bundle,json.loads(Path(audit).read_text()));nq={r['provider_local_label']:r for r in objects['NQZ26']['records']}
    targets=frame(objects['MNQZ26']).to_dict('records');cases=[];executor=WorkflowExecutor(allow_code_node=True)
    if workflow_out:Path(workflow_out).mkdir(parents=True,exist_ok=False)
    for i in (0,len(targets)//2,len(targets)-1):
        row=targets[i];p=nq[row['provider_local_label']]
        inputs={'nq':{'observed_at_utc':row['decision_time_utc'],'published_at_utc':row['decision_time_utc'],
          'received_at_utc':p['source_received_at_utc'],'available_at_utc':p['source_received_at_utc'],
          'pit_verified':False,'source_id':'LS_O3103_NQZ26_BACKFILL','source_hash':objects['NQZ26']['data_hash'],
          'version':'work3.transferred.market.v1','instrument_role':'NQ_SINGLE_CONTRACT_ANALYSIS_ONLY'}}
        data={'inputs':inputs,'decision_time_utc':row['decision_time_utc']};expected=input_gate(**data)
        workflow={'id':'work3-actual-source-locked-gate','version':'1.0.0','name':'Actual LS backfill rejection parity',
          'nodes':[{'id':'start','type':'StartNode'},{'id':'gate','type':'CodeNode','code':gate_code(),'data':data}],
          'edges':[{'from':'start','to':'gate'}],'credentials':[]}
        validation=executor.validate(workflow)
        if not validation.is_valid:raise ValueError('WORK3_OFFLINE_SCHEMA_INVALID')
        exported=None
        if workflow_out:
            path=Path(workflow_out)/('work3_locked_gate_'+str(i)+'.json')
            with path.open('x') as f:json.dump(workflow,f,indent=2);f.write('\n')
            exported={'file':path.name,'sha256':sha(path.read_bytes())}
        with tempfile.TemporaryDirectory(prefix='work3-pg-offline-') as temp:
            job=await executor.execute(workflow,context_params={'dry_run':True,'max_cycles':1},storage_dir=temp)
            await asyncio.wait_for(job._task,timeout=30);node=job.get_state()['nodes']['gate']
            if node['state']!='completed' or node['outputs'].get('result')!=expected:raise AssertionError('WORK3_CODE_NODE_GATE_PARITY_FAILED')
        cases.append({'provider_label':row['provider_local_label'],'output_hash':digest(expected),'passed':True,
          'quantity':expected['quantity'],'strategy':expected['strategy']})
        if exported:cases[-1]['exported_workflow']=exported
    result={'version':'work3.actual.provenance.pg.parity.v1','source_zip_sha256':source['zip_sha256'],
      'sdk_version':importlib.metadata.version('programgarden'),'cases':cases,'broker_nodes':0,'credentials':0,
      'actual_desktop_import_verified':False,'cloud_deployed':False,'G_INT3':'BLOCKED','execution_permitted':False}
    result['receipt_hash']=digest(result)
    with Path(out).open('x') as f:json.dump(result,f,indent=2);f.write('\n')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--zip',required=True);p.add_argument('--audit',default='docs/competition2026/work3/ls_nq_mnq_sanitized_audit_2026-10-17.json');p.add_argument('--out',required=True);p.add_argument('--workflow-out');a=p.parse_args()
    print(json.dumps(asyncio.run(run(a.zip,a.audit,a.out,a.workflow_out)),indent=2))
