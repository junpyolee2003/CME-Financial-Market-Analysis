"""Execute actual research bundles in offline CodeNode; no broker nodes."""
import argparse,asyncio,json,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from services.trading.bplus.quant.core_ml.portable import core_predict,core_digest


async def run(inputs,out):
    from programgarden import WorkflowExecutor
    executor=WorkflowExecutor(allow_code_node=True);results=[]
    code=(ROOT/'services/trading/bplus/quant/core_ml/portable.py').read_text()+'''\ndef execute(data,params,context):\n    return research_predict(data['bundle'],data['features'])\n'''
    for case in json.loads(inputs.read_text()):
        workflow={'id':'s04-real-parity','version':'1.0.0','name':'Real retrospective inference only','nodes':[{'id':'start','type':'StartNode'},{'id':'infer','type':'CodeNode','code':code,'data':{'bundle':case['bundle'],'features':case['features']}}],'edges':[{'from':'start','to':'infer'}],'credentials':[]}
        validation=executor.validate(workflow)
        if not validation.is_valid:raise ValueError(validation.model_dump_json())
        with tempfile.TemporaryDirectory() as temp:
            job=await executor.execute(workflow,context_params={'dry_run':True,'max_cycles':1},storage_dir=temp)
            await asyncio.wait_for(job._task,timeout=30);node=job.get_state()['nodes']['infer']
            assert node['state']=='completed' and node['outputs']['result']==case['expected'],case['name']
        results.append({'case':case['name'],'status':'PASS','prediction_hash':core_digest(case['expected'])})
    receipt={'scope':'REAL_MNQ_EXPOSED_DEVELOPMENT','cases':results,'broker_nodes':0,'account_requests':0,'execution_permitted':False}
    out.write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps({'cases':len(results),'status':'PASS'}))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--inputs',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();asyncio.run(run(a.inputs,a.out))
