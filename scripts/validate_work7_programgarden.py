"""Actual offline SDK execution of shared scoped readiness; not hosted/UI proof."""
import argparse
import asyncio
from copy import deepcopy
import inspect
from importlib.metadata import version
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.trading.bplus.integration.portable import scoped_permissions
from services.trading.bplus.w2.pg_native import execute_one


def workflow(data):
    code=inspect.getsource(scoped_permissions)+'\ndef execute(data,params,context):\n    return scoped_permissions(data)\n'
    return {'id':'work7-scoped-research','version':'1.0.0','name':'Scoped research readiness',
        'nodes':[{'id':'start','type':'StartNode'},{'id':'native','type':'CodeNode','code':code,'data':data}],
        'edges':[{'from':'start','to':'native'}],'credentials':[]}


def fixtures():
    base={'price_processed':True,'technical_ready':True,'news_ready':False,'model_ready':False,
          'proposal_present':True,'mode':'RESEARCH',
          'safety':{k:True for k in ('ledger_integrity','owner_fence','orders_known','position_reconciled','loss_limit_ok','protection_ok')}}
    base['safety']['duplicate_request']=False
    news={**base,'news_ready':True};fake={**base,'mode':'OFFLINE_PAPER'}
    unknown=deepcopy(fake);unknown['safety']['orders_known']=False
    return {'price_without_news':base,'price_with_news':news,'explicit_fake_only':fake,
            'unknown_order':unknown,'live_still_locked':{**base,'mode':'LIVE'}}


async def run(out):
    from programgarden import WorkflowExecutor
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    executor=WorkflowExecutor(allow_code_node=True);results=[]
    for name,data in fixtures().items():
        spec=workflow(data);actual,timing=await execute_one(executor,spec)
        assert actual==scoped_permissions(data)
        assert not actual['external_order_permitted'] and not actual['execution_permitted']
        results.append({'case':name,'status':'PASS_TESTED','output':actual,'timing':timing})
    (out/'workflow.json').write_text(json.dumps(workflow(fixtures()['price_without_news']),indent=2)+'\n')
    result={'status':'PASS_TESTED','sdk_cases_passed':len(results),'cases':results,
        'recorded_at_utc':datetime.now(timezone.utc).isoformat(),
        'versions':{name:version(name) for name in ('programgarden','programgarden-core','programgarden-finance')},
        'hosted_verified':False,'desktop_execution_verified':False,'broker_nodes':0,
        'account_requests':0,'external_orders':0,'execution_permitted':False}
    (out/'receipt.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',required=True);a=p.parse_args()
    print(json.dumps(asyncio.run(run(a.out))))
