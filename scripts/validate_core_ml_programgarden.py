"""Real offline CodeNode tree inference + research selector parity, no broker nodes."""
import asyncio,copy,json,sys,tempfile,importlib.metadata
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from services.trading.bplus.quant.core_ml.integration import shadow
from services.trading.bplus.quant.core_ml.portable import core_digest

def expected(d):
    try:return shadow(d['bundle'],d['features'],d['account'],d['setups'])
    except (ValueError,KeyError) as e:return {'status':'BLOCKED','reason':str(e),'execution_permitted':False}

def fixtures():
    source=json.loads((ROOT/'docs/competition2026/core_ml_pg_fixture.json').read_text())['cases'];cases={}
    for kind,data in source.items():
        cases[kind]=data
        d=copy.deepcopy(data);d['bundle']['kind']='tampered';cases[kind+'_tampered']=d
        d=copy.deepcopy(data);d['account']['contract']='NQZ26';cases[kind+'_non_mnq']=d
        d=copy.deepcopy(data);d['features']['decision_time_utc']='2026-01-01T00:00:00+00:00';d['features']['feature_vector_hash']=core_digest({k:v for k,v in d['features'].items() if k!='feature_vector_hash'});cases[kind+'_pretraining']=d
    return cases

def workflow(data):
    code='\n'.join((ROOT/p).read_text() for p in ['services/trading/bplus/quant/core_ml/portable.py','services/trading/bplus/policy.py'])
    integration=(ROOT/'services/trading/bplus/quant/core_ml/integration.py').read_text()
    code+='\n'+'\n'.join(line for line in integration.splitlines() if not line.startswith('from .'))
    code+='''
def execute(data,params,context):
    try:return shadow(data['bundle'],data['features'],data['account'],data['setups'])
    except (ValueError,KeyError) as e:return {'status':'BLOCKED','reason':str(e),'execution_permitted':False}
'''
    return {'id':'core-ml-offline','version':'1.0.0','name':'Research tree + BPlus selector',
        'nodes':[{'id':'start','type':'StartNode'},{'id':'core','type':'CodeNode','code':code,'data':data}],
        'edges':[{'from':'start','to':'core'}],'credentials':[]}

async def main():
    from programgarden import WorkflowExecutor
    e=WorkflowExecutor(allow_code_node=True);results=[]
    for name,data in fixtures().items():
        w=workflow(data);v=e.validate(w)
        if not v.is_valid:raise RuntimeError(v.model_dump_json())
        with tempfile.TemporaryDirectory() as temp:
            job=await e.execute(w,context_params={'dry_run':True,'max_cycles':1},storage_dir=temp)
            await asyncio.wait_for(job._task,timeout=30);n=job.get_state()['nodes']['core'];actual=n['outputs'].get('result')
            assert n['state']=='completed' and actual==expected(data),(name,n,expected(data))
            results.append(dict(case=name,passed=True,output_hash=core_digest(actual)))
    result=dict(scope='SYNTHETIC_FIXTURE_ACTUAL_TREE_FITS_NOT_PERFORMANCE',cases=results,passed=True,broker_nodes=0,
        library_version=importlib.metadata.version('programgarden'),hosted_verified=False,execution_permitted=False)
    (ROOT/'docs/competition2026/core_ml_pg_parity.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':asyncio.run(main())
