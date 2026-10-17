"""Execute NEW paper status contract through actual CodeNode SDK, fake data only."""
import argparse
import asyncio
from dataclasses import replace
from datetime import datetime, timezone, timedelta
from importlib.metadata import version
import inspect
import json
from pathlib import Path
from services.trading.core import Bar
from services.trading.bplus.integration.paper_session import PaperSession, paper_view
from services.trading.bplus.w2.pg_native import execute_one


async def run(out):
    from programgarden import WorkflowExecutor
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    at=datetime(2026,10,20,15,0,tzinfo=timezone.utc)
    history=[]
    for i in range(60):
        close=29000+(i*i//4)*.25
        history.append(Bar(at-timedelta(minutes=5*(59-i)),close-.25,close+.5,close-.5,close,100+i))
    session=PaperSession(out/'paper.sqlite3',now=at,initialize=True,role='SYNTHETIC_QA')
    cases=[session.step(history,now=at,request_id='submit',submit=True)]
    at+=timedelta(minutes=5);last=history[-1]
    history.append(replace(last,close_time=at,open=last.close,close=last.close+.25))
    cases.append(session.step(history,now=at,request_id='fill',news={'state':'SOURCE_ERROR','events':[]}))
    at+=timedelta(minutes=5)
    history.append(replace(history[-1],close_time=at,high=last.close+500,low=last.close-500))
    cases.append(session.step(history,now=at,request_id='protect'))
    # Completed result survives a real owner restart; outstanding lease expires.
    resumed=PaperSession(out/'paper.sqlite3',now=at+timedelta(seconds=601),role='SYNTHETIC_QA',owner='restart')
    assert resumed.step(history,now=at+timedelta(seconds=601),request_id='protect')==cases[-1]
    executor=WorkflowExecutor(allow_code_node=True);results=[]
    for case in cases:
        spec={'id':'work8-paper-observer','version':'1.0.0','name':'Local paper observer',
            'nodes':[{'id':'start','type':'StartNode'},{'id':'native','type':'CodeNode',
                'code':inspect.getsource(paper_view)+'\ndef execute(data,params,context):\n    return paper_view(data)\n','data':case}],
            'edges':[{'from':'start','to':'native'}],'credentials':[]}
        actual,timing=await execute_one(executor,spec)
        assert actual==case['view']
        results.append({'request_id':case['request_id'],'status':'PASS_TESTED','output':actual,'timing':timing})
    (out/'workflow.json').write_text(json.dumps(spec,indent=2)+'\n')
    report={'status':'PASS_TESTED','scope':'SYNTHETIC_LOCAL_FAKEBROKER_AND_ACTUAL_SDK',
        'cases':results,'restart_replay_verified':True,'versions':{name:version(name) for name in ('programgarden','programgarden-core','programgarden-finance')},
        'desktop_executor_verified':False,'external_orders':0,'account_connections':0,'execution_permitted':False}
    (out/'receipt.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',required=True);a=p.parse_args()
    print(json.dumps(asyncio.run(run(a.out))))
