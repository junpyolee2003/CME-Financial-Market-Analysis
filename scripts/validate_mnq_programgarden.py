"""Validate actual ProgramGarden library and execute credential-free parity fixtures."""
import asyncio
from copy import deepcopy
from dataclasses import asdict,replace
from datetime import datetime,timedelta,timezone
import importlib.metadata
import json
from pathlib import Path
import sys
import tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from services.trading.core import Bar,generate_signal
from services.trading.selection import shadow_guard

def fixtures():
    t=datetime(2026,10,1,0,5,tzinfo=timezone.utc)
    def bars(direction=1,n=210):
        result=[]
        for i in range(n):
            price=30000+direction*i*3
            result.append(Bar(t+timedelta(minutes=5*i),price-direction,price+2,price-2,price))
        return result
    long=bars()
    return {'long':long,'short':bars(-1),'empty':[],'insufficient':bars(n=30),
            'flat':[replace(b,open=30000,high=30002,low=29998,close=30000) for b in long],
            'duplicate':long[:-1]+[long[-2]],'missing_recent':long[:-8]+long[-7:],
            'missing_old':long[:100]+long[101:],'unaligned':[replace(b,close_time=b.close_time+timedelta(minutes=1)) for b in long]}

def native_data(bars):
    return [dict(t=int(b.close_time.timestamp()),open=b.open,high=b.high,low=b.low,close=b.close,volume=b.volume) for b in bars]

def workflow(data):
    code=(ROOT/'docs/competition2026/programgarden/code_node.py').read_text()
    return {'id':'mnq-offline-parity','version':'1.0.0','name':'MNQ 개발 전용 기준전략',
            'description':'Broker credentials and order nodes are absent. Offline parity only.',
            'nodes':[{'id':'start','type':'StartNode'},
                     {'id':'strategy','type':'CodeNode','code':code,'data':data},
                     {'id':'guard','type':'CodeNode','code':(ROOT/'services/trading/selection.py').read_text()+"\ndef execute(data,params,context):\n    return shadow_guard(data,params)\n",
                      'data':'{{ nodes.strategy.result }}','params':{'registry':[],'mode':'FAKE_PAPER'}}],
            'edges':[{'from':'start','to':'strategy'},{'from':'strategy','to':'guard'}],'credentials':[]}

async def main():
    from programgarden import WorkflowExecutor
    executor=WorkflowExecutor(allow_code_node=True)
    summary=[];samples=[]
    for name,bars in fixtures().items():
        definition=workflow(native_data(bars))
        validation=executor.validate(definition)
        if not validation.is_valid:raise RuntimeError(validation.model_dump_json())
        with tempfile.TemporaryDirectory(prefix='mnq-pg-') as storage:
            job=await executor.execute(definition,context_params={'dry_run':True,'max_cycles':1},storage_dir=storage)
            # The installed version returns a started job; wait on its actual task.
            await asyncio.wait_for(job._task,timeout=20)
            state=job.get_state()
            result=state['nodes']['strategy']['outputs'].get('result')
            if state['nodes']['strategy']['state']!='completed' or not isinstance(result,dict):
                raise RuntimeError(json.dumps(state,default=str))
            expected=generate_signal(bars)
            assert result['side']==expected.side,(name,result,expected)
            assert result['quantity']==(0 if expected.side=='FLAT' else 1)
            assert result['reason']==expected.reason,(name,result,expected)
            for key in ('atr_points','stop_distance_points','target_distance_points'):
                a,b=result[key],getattr(expected,key)
                assert (a is None and b is None) or (a is not None and b is not None and abs(a-b)<1e-9),(name,key,a,b)
            assert result['execution_permitted'] is False
            guard=state['nodes']['guard']['outputs'].get('result')
            assert guard==shadow_guard(result,definition['nodes'][2]['params'])
            assert guard['side']=='FLAT' and guard['quantity']==0 and guard['execution_permitted'] is False
            summary.append({'case':name,'validation_passed':True,'dry_run_passed':True,'decision_parity_passed':True,'selector_risk_rejection_parity_passed':True,'broker_mutations':0})
            samples.append({'case':name,'input':native_data(bars),'output':result})
    folder=ROOT/'docs/competition2026/programgarden'
    report={'library_versions':{n:importlib.metadata.version(n) for n in ('programgarden','programgarden-core','programgarden-finance')},
            'scope':'OFFLINE_BASELINE_AND_SHADOW_SELECTOR_RISK_CODENODES','hosted_competition_import_verified':False,
            'broker_execution_verified':False,'cases':summary,'passed':True,
            'limitations':['NO_BROKER_OR_ORDER_NODE','NO_HOSTED_CONTEST_ACCOUNT_ACCESS','CHALLENGER_ML_MODELS_NOT_PORTED',
                           'PRODUCTION_BROKER_AUTHORITATIVE_STATE_AND_ORDER_PARITY_STILL_REQUIRED']}
    (folder/'parity_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    (folder/'samples.jsonl').write_text('\n'.join(json.dumps(s,ensure_ascii=False) for s in samples)+'\n')
    (folder/'workflow.json').write_text(json.dumps(workflow([]),ensure_ascii=False,indent=2))
    print(json.dumps(report,ensure_ascii=False))
if __name__=='__main__':asyncio.run(main())
