"""W2 installed ProgramGarden native parity, never a hosted board execution.

Default uses explicitly synthetic numeric fixtures. --study/--archive reuses
the actual R1 immutable JSON packages; it never refits or approves a model.
"""
import argparse
import asyncio
import copy
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from services.trading.bplus.w2.pg_native import workflow, execute_one, run_native, _native_expected, sdk_capabilities
from services.trading.bplus.quant.core_ml.portable import core_digest
from services.trading.bplus.policy import portable_decide
from scripts.validate_bplus_programgarden import fixtures as policy_fixtures


def fixtures():
    base=json.loads((ROOT/'docs/competition2026/core_ml_pg_fixture.json').read_text())['cases']
    models={}
    for h in (5,15,60):
        values=list(base.values())
        for i,kind in enumerate(('ridge','logistic','lightgbm','xgboost')):
            c=values[i%len(values)]
            bundle=copy.deepcopy(c['bundle']);bundle['horizon_minutes']=h
            bundle['model_hash']=core_digest({k:v for k,v in bundle.items() if k!='model_hash'})
            models[f'{h}:{kind}']=bundle
    data={'features':next(iter(base.values()))['features'],'models':models,'plan_hash':'a'*64,'bars':[]}
    return {'synthetic_12_expert_research_locked':data}


async def main():
    from programgarden import WorkflowExecutor
    parser=argparse.ArgumentParser();parser.add_argument('--study');parser.add_argument('--archive');parser.add_argument('--out',default='data/runtime/competition2026/w2/pg')
    args=parser.parse_args()
    if bool(args.study)!=bool(args.archive):parser.error('--study and --archive must be supplied together')
    if args.study:
        result=await run_native(args.study,args.archive,args.out)
        print(json.dumps({k:v for k,v in result.items() if k!='cases'},indent=2));return
    executor=WorkflowExecutor(allow_code_node=True);cases=[]
    for name,data in fixtures().items():
        actual,timing=await execute_one(executor,workflow(data));expected=_native_expected(data)
        assert actual==expected,(name,actual,expected)
        assert actual['decision']['quantity']==0 and actual['execution_permitted'] is False
        cases.append({'name':name,'passed':True,'output_hash':core_digest(actual),'timing':timing})
    for name,policy in policy_fixtures().items():
        actual,timing=await execute_one(executor,workflow({'operation':'POLICY_QA','policy':policy}))
        assert actual==portable_decide(policy),(name,actual)
        assert actual['execution_permitted'] is False
        cases.append({'name':'qa_'+name,'passed':True,'output_hash':core_digest(actual),'timing':timing})
    result={'scope':'SYNTHETIC_NUMERIC_FIXTURES_NOT_MARKET_EVIDENCE','cases':cases,'passed':True,
            'capabilities':sdk_capabilities(),'execution_permitted':False,'hosted_verified':False,'broker_nodes':0}
    out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
    (out/'native_qa_report.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':asyncio.run(main())
