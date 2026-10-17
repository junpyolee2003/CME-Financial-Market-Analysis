"""One synthetic integrated scenario through actual SDK HTTP + CodeNode.

Existing JSON research artifacts are loaded, not trained or selected for return.
No market, account or externally hosted endpoint is contacted.
"""
import argparse
import asyncio
from datetime import datetime,timezone,timedelta
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import secrets
import threading
from services.trading.core import Bar
from services.trading.bplus.strategy.engine import Strategy
from services.trading.bplus.strategy.handoff import workflow,build,ROOT
from services.trading.bplus.strategy.server import StrategyServer
from services.trading.bplus.integration.runtime import bars_payload
from services.trading.bplus.integration.gold_feed import GoldFeed
from services.trading.bplus.w2.pg_native import execute_one


def assets():
    if (ROOT/'models/lightgbm.json').exists():
        return {n:json.loads((ROOT/'models'/(n+'.json')).read_text()) for n in ('lightgbm','xgboost')}
    fixture=json.loads((ROOT/'docs/competition2026/core_ml_pg_fixture.json').read_text())
    return {n:c['bundle'] for n,c in fixture['cases'].items()}


def scenario():
    at=datetime(2026,10,20,15,tzinfo=timezone.utc);history=[]
    for i in range(60):
        price=29000-(i*i//4)*.25
        history.append(Bar(at-timedelta(minutes=5*(59-i)),price+.25,price+.5,price-.5,price,100+i))
    steps=[];close=history[-1].close
    for i in range(6):
        now=at+timedelta(minutes=5*i)
        if i==0:b=history[-1]
        elif i==1:b=Bar(now,close,close+.5,close-8.5,close-8,160)
        else:b=Bar(now,close,close+.5,close-.5,close-.25,160)
        close=b.close
        news=None
        if i in (0,1,3):
            row={'id':'WalterBloomberg-301','sourceId':'WalterBloomberg','externalId':'301','sourceUrl':'https://t.me/WalterBloomberg/301',
                'headline':'SYNTHETIC QA Nasdaq direction','bodyHash':hashlib.sha256(b'SYNTHETIC QA').hexdigest(),
                'publishedAt':(now-timedelta(seconds=15)).isoformat(),'receivedAt':(now-timedelta(seconds=14)).isoformat(),
                'classifiedAt':(now-timedelta(seconds=13)).isoformat(),'storedAt':(now-timedelta(seconds=12)).isoformat(),
                'assets':['NASDAQ'],'categories':['INFLATION'],'countries':['US'],'eventType':'INFLATION','duplicateGroupId':'synthetic-work10',
                'direction':[{'asset':'NASDAQ','direction':'bullish' if i==3 else 'bearish','confidence':'medium','basis':'SYNTHETIC_QA'}],'revision':0}
            feed=GoldFeed(clock=lambda:now);feed.ingest([row]);news=feed.snapshot(now.isoformat())
        if i==2:news={'state':'SOURCE_ERROR','events':[]}
        steps.append({'completed_bar':{**bars_payload([b])[0],'contract':'MNQZ26','received_at':now.isoformat(),'complete':True},'news_snapshot':news})
    return {'scope':'SYNTHETIC_QA','context':bars_payload(history[:-1]),'steps':steps}


async def run(out):
    from programgarden import WorkflowExecutor
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    plan=scenario();models=assets();clock=[datetime.fromisoformat(plan['steps'][0]['completed_bar']['received_at'])]
    strategy=Strategy(out/'qa-strategy.sqlite3',initialize=True,model_artifact=models['lightgbm'],context=plan['context'],clock=lambda:clock[0])
    capability=secrets.token_hex(32)
    server=StrategyServer(('127.0.0.1',0),strategy,capability=capability)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    executor=WorkflowExecutor(allow_code_node=True);outputs=[];timings=[]
    try:
        for i,data in enumerate(plan['steps']):
            clock[0]=datetime.fromisoformat(data['completed_bar']['received_at'])
            if i==3:
                strategy.close()
                strategy=Strategy(out/'qa-strategy.sqlite3',model_artifact=models['lightgbm'],clock=lambda:clock[0])
                server.strategy=strategy
            spec=workflow(data,url=f'http://127.0.0.1:{server.server_address[1]}/strategy/v1/step',capability=capability)
            result,timing=await execute_one(executor,spec)
            assert result['execution_permitted'] is False and result['model_used'] is True
            assert strategy.step(data['completed_bar'],data['news_snapshot'])==result
            outputs.append(result);timings.append(timing)
        phases=[r['state']['phase'] for r in outputs]
        assert 'ENTRY_PENDING' in phases and 'HOLDING' in phases and 'EXIT_PENDING' in phases and phases[-1]=='FLAT',phases
        assert any(r['decision']=='SHORT' for r in outputs)
        assert len(outputs[-1]['state']['snapshot']['orders'])==1
        assert [f['kind'] for f in outputs[-1]['state']['snapshot']['fills']]==['ENTRY','EXIT']
        assert any(e['kind']=='POSITION_CLOSED' and e.get('reason')=='RESEARCH_TIME_EXIT' for e in outputs[-1]['state']['snapshot']['events'])
        receipt={'version':'work10.integrated.sdk.scenario.v1','status':'PASS_TESTED','scope':'SYNTHETIC_QA_NOT_PERFORMANCE',
            'steps':len(outputs),'decisions':[r['decision'] for r in outputs],'phases':phases,'model_inferences':sum(r['model_used'] for r in outputs),
            'model_hash':models['lightgbm']['model_hash'],'sample_model_not_selected_as_best':True,
            'actual_sdk_http_and_codenode':True,'restart_verified':True,'idempotence_verified':True,
            'versions':{n:version(n) for n in ('programgarden','programgarden-core','programgarden-finance')},
            'timings':timings,'account_requests':0,'external_orders':0,'hosted_runtime_verified':False,'desktop_runtime_verified':False,
            'approved_models':0,'approved_strategies':0,'execution_permitted':False}
        (out/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
        (out/'scenario.json').write_text(json.dumps(plan,indent=2)+'\n')
        (out/'outputs.json').write_text(json.dumps(outputs,indent=2)+'\n')
        doc=ROOT/'docs/competition2026/work10/TRANSFER.md'
        readme=(doc if doc.exists() else ROOT/'README.md').read_text()
        package=build(out/'MNQ_Work10_Transfer',sample=plan['steps'][0],models=models,readme=readme,plan=plan)
        (out/'package_receipt.json').write_text(json.dumps(package,indent=2)+'\n')
        # The ZIP includes the executable scenario/context, so no repository fixtures are needed.
        return receipt,package
    finally:server.shutdown();server.server_close();thread.join(5);strategy.close()


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',required=True);a=p.parse_args()
    receipt,package=asyncio.run(run(a.out));print(json.dumps({'receipt':receipt,'package':package}))
