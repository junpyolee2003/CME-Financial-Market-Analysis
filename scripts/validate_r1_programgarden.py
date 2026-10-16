"""Offline pure research ensemble rules; numeric fixtures are not market evidence."""
import asyncio,copy,json,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from services.trading.bplus.quant.r1.portable import combine
from services.trading.bplus.quant.core_ml.portable import core_predict,core_digest

def fixtures():
    base=json.loads((ROOT/'docs/competition2026/core_ml_pg_fixture.json').read_text())['cases']
    ps=[core_predict(v['bundle'],v['features']) for v in base.values()];common={'plan':'a'*64}
    three=[ps[0]|{'horizon_minutes':h,'raw_return_prediction':r} for h,r in [(5,-.001),(15,.002),(60,.005)]]
    return {'same_target_equal':common|{'members':ps,'rule':'SAME_TARGET_EQUAL_MEAN'},
        'mixed_targets_rejected':common|{'members':[ps[0]|{'horizon_minutes':5},ps[1]],'rule':'SAME_TARGET_EQUAL_MEAN'},
        'cross_horizon_abstain':common|{'members':three,'rule':'15M_PAYOFF_SIGN_CONSENSUS'},
        'cross_horizon_agree':common|{'members':[p|{'raw_return_prediction':.001} for p in three],'rule':'15M_PAYOFF_SIGN_CONSENSUS'},
        'different_snapshot_rejected':common|{'members':[ps[0],ps[1]|{'feature_vector_hash':'c'*64}],'rule':'SAME_TARGET_EQUAL_MEAN'},
        'promotion_rejected':common|{'members':[ps[0]|{'release_status':'APPROVED'}],'rule':'SAME_TARGET_EQUAL_MEAN'}}

def expected(d):
    try:return combine(d['members'],d['rule'],d['plan'])
    except ValueError as e:return {'status':'BLOCKED','reason':str(e),'execution_permitted':False}

async def main():
    from programgarden import WorkflowExecutor
    code=(ROOT/'services/trading/bplus/quant/core_ml/portable.py').read_text()+'\n'+'\n'.join(l for l in (ROOT/'services/trading/bplus/quant/r1/portable.py').read_text().splitlines() if not l.startswith('from .'))
    code+='''
def execute(data,params,context):
    try:return combine(data['members'],data['rule'],data['plan'])
    except ValueError as e:return {'status':'BLOCKED','reason':str(e),'execution_permitted':False}
'''
    e=WorkflowExecutor(allow_code_node=True);results=[]
    for name,data in fixtures().items():
        w={'id':'r1-offline','version':'1.0.0','name':'R1 research ensemble rule','nodes':[{'id':'start','type':'StartNode'},{'id':'rule','type':'CodeNode','code':code,'data':data}],
            'edges':[{'from':'start','to':'rule'}],'credentials':[]}
        v=e.validate(w)
        if not v.is_valid:raise RuntimeError(v.model_dump_json())
        with tempfile.TemporaryDirectory() as temp:
            job=await e.execute(w,context_params={'dry_run':True,'max_cycles':1},storage_dir=temp);await asyncio.wait_for(job._task,30)
            n=job.get_state()['nodes']['rule'];actual=n['outputs'].get('result')
            assert n['state']=='completed' and actual==expected(data),(name,n)
            results.append({'case':name,'passed':True,'output_hash':core_digest(actual)})
    r={'scope':'SYNTHETIC_NUMERIC_POLICY_FIXTURES_NOT_MARKET_FORECASTS','cases':results,'passed':True,'execution_permitted':False,'hosted_verified':False,'broker_nodes':0}
    (ROOT/'docs/competition2026/r1_pg_parity.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
if __name__=='__main__':asyncio.run(main())
