"""Actual offline CodeNode contract parity; no broker or account nodes."""
import asyncio
import copy
import json
import sys
import tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from services.trading.bplus.w1.contracts import envelope,validate_envelope
from services.trading.bplus.quant.core_ml.portable import core_digest


def fixtures():
    base=envelope('MarketEvent',{'kind':'TICK','price':29600.},role='SYNTHETIC_QA',
       contract='MNQZ26',decision_time_utc='2026-10-17T00:00:00+00:00',source_id='W1_SYNTHETIC_QA',source_hash='a'*64)
    future=copy.deepcopy(base);future['available_at_utc']='2026-10-17T00:00:01+00:00'
    future['envelope_hash']=core_digest({k:v for k,v in future.items() if k!='envelope_hash'})
    tampered=copy.deepcopy(base);tampered['payload']['price']=1
    instrument=copy.deepcopy(base);instrument['contract']='NQZ26'
    instrument['envelope_hash']=core_digest({k:v for k,v in instrument.items() if k!='envelope_hash'})
    unlocked=copy.deepcopy(base);unlocked['execution_permitted']=True
    unlocked['envelope_hash']=core_digest({k:v for k,v in unlocked.items() if k!='envelope_hash'})
    return {'qa_contract':{'event':base,'role':'SYNTHETIC_QA'},
      'cross_role':{'event':base,'role':'RETROSPECTIVE'},
      'future_available':{'event':future,'role':'SYNTHETIC_QA'},
      'tampered':{'event':tampered,'role':'SYNTHETIC_QA'},
      'analysis_only_nq':{'event':instrument,'role':'SYNTHETIC_QA'},
      'transport_unlock':{'event':unlocked,'role':'SYNTHETIC_QA'}}


def expected(data):
    try:
        value=validate_envelope(data['event'],kind='MarketEvent',role=data['role'])
        return {'status':'VALID_OFFLINE_CONTRACT','hash':value['envelope_hash'],'execution_permitted':False}
    except (ValueError,KeyError,TypeError) as e:
        return {'status':'BLOCKED','reason':str(e),'execution_permitted':False}


async def main():
    from programgarden import WorkflowExecutor
    code=(ROOT/'services/trading/bplus/quant/core_ml/portable.py').read_text()+'\ncontent_hash=core_digest\n'
    code+='\n'.join(l for l in (ROOT/'services/trading/bplus/w1/contracts.py').read_text().splitlines() if not l.startswith('from ..'))
    code+='\n'+__import__('inspect').getsource(expected)+'\ndef execute(data,params,context):\n    return expected(data)\n'
    executor=WorkflowExecutor(allow_code_node=True);results=[]
    for name,data in fixtures().items():
        workflow={'id':'w1-offline-contract','version':'1.0.0','name':'W1 data and execution role boundaries',
            'nodes':[{'id':'start','type':'StartNode'},{'id':'contract','type':'CodeNode','code':code,'data':data}],
            'edges':[{'from':'start','to':'contract'}],'credentials':[]}
        valid=executor.validate(workflow)
        if not valid.is_valid:raise RuntimeError(valid.model_dump_json())
        with tempfile.TemporaryDirectory() as temp:
            job=await executor.execute(workflow,context_params={'dry_run':True,'max_cycles':1},storage_dir=temp)
            await asyncio.wait_for(job._task,30)
            node=job.get_state()['nodes']['contract'];actual=node['outputs'].get('result')
            assert node['state']=='completed' and actual==expected(data),(name,node)
        results.append({'case':name,'passed':True,'output_hash':core_digest(actual)})
    report={'scope':'SYNTHETIC_QA_ONLY_OFFLINE_CONTRACT_PARITY','cases':results,'passed':True,
        'execution_permitted':False,'hosted_verified':False,'broker_nodes':0,'account_requests':0}
    (ROOT/'docs/competition2026/w1_pg_parity.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':asyncio.run(main())
