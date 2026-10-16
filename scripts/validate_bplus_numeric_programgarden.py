"""Real CodeNode JSON linear inference parity; no training/credentials/order nodes."""
import asyncio,json,sys,tempfile,importlib.metadata
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from services.trading.bplus.quant.portable import infer,digest

def expected(data):
    try:return {'status':'RESEARCH_PREDICTION','prediction':infer(data['bundle'],data['features']),'execution_permitted':False}
    except ValueError as exc:return {'status':'BLOCKED','reason':str(exc),'execution_permitted':False}

def fixtures():
    data=json.loads((ROOT/'docs/competition2026/bplus_numeric_portable_fixture.json').read_text())
    cases={'valid':data,'model_tampered':{**data,'bundle':{**data['bundle'],'alpha':999}}}
    f=json.loads(json.dumps(data['features']));f['values']['vix']=999
    cases['features_tampered']={**data,'features':f}
    f=json.loads(json.dumps(data['features']));f['decision_time_utc']='2026-08-01T00:00:00+00:00';f['feature_vector_hash']=digest({k:v for k,v in f.items() if k!='feature_vector_hash'})
    cases['model_not_yet_available']={**data,'features':f}
    b={**data['bundle'],'scope':'EXPLORATORY_RETROSPECTIVE'};b['model_hash']=digest({k:v for k,v in b.items() if k!='model_hash'})
    cases['retrospective_model_blocked']={**data,'bundle':b}
    return cases

def workflow(data):
    code=(ROOT/'services/trading/bplus/quant/portable.py').read_text()+'''
def execute(data,params,context):
    try:return {'status':'RESEARCH_PREDICTION','prediction':infer(data['bundle'],data['features']),'execution_permitted':False}
    except ValueError as exc:return {'status':'BLOCKED','reason':str(exc),'execution_permitted':False}
'''
    return {'id':'bplus-numeric-offline','version':'1.0.0','name':'BPlus JSON linear research inference',
            'nodes':[{'id':'start','type':'StartNode'},{'id':'numeric','type':'CodeNode','code':code,'data':data}],
            'edges':[{'from':'start','to':'numeric'}],'credentials':[]}

async def main():
    from programgarden import WorkflowExecutor
    executor=WorkflowExecutor(allow_code_node=True);results=[]
    for name,data in fixtures().items():
        spec=workflow(data);valid=executor.validate(spec)
        if not valid.is_valid:raise RuntimeError(valid.model_dump_json())
        with tempfile.TemporaryDirectory() as folder:
            job=await executor.execute(spec,context_params={'dry_run':True,'max_cycles':1},storage_dir=folder)
            await asyncio.wait_for(job._task,timeout=30)
            node=job.get_state()['nodes']['numeric'];actual=node['outputs'].get('result')
            assert node['state']=='completed' and actual==expected(data),(name,node,expected(data))
            results.append({'case':name,'passed':True,'output_hash':digest(actual),'status':actual['status']})
    result={'scope':'SYNTHETIC_PG_JSON_LINEAR_INFERENCE_PARITY','cases':results,'passed':True,'broker_nodes':0,
            'external_mutations':0,'execution_permitted':False,'hosted_import_verified':False,
            'tree_models_ported':False,'training_inside_codenode':False,'library_version':importlib.metadata.version('programgarden')}
    (ROOT/'docs/competition2026/bplus_numeric_pg_parity.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))
if __name__=='__main__':asyncio.run(main())
