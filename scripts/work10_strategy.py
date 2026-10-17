"""Integrated local research strategy: serve, replay, follow or configure PG."""
import argparse
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import secrets
import time
from services.trading.bplus.strategy.engine import Strategy
from services.trading.bplus.strategy.server import StrategyServer
from services.trading.bplus.strategy.handoff import workflow
from services.trading.bplus.strategy.ports import gold_snapshot,consume_forward
from services.trading.bplus.integration.files import read_json
from services.trading.bplus.quant.contract import timestamp


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('operation',choices=['serve','replay','follow','workflow'])
    p.add_argument('--ledger',default=os.getenv('MNQ_STRATEGY_LEDGER'));p.add_argument('--initialize',action='store_true');p.add_argument('--contract',default='MNQZ26')
    p.add_argument('--context');p.add_argument('--model',default=os.getenv('MNQ_MODEL_ARTIFACT') or None);p.add_argument('--input');p.add_argument('--out')
    p.add_argument('--port',type=int,default=int(os.getenv('MNQ_STRATEGY_PORT','8767')));p.add_argument('--capability-file',default=os.getenv('MNQ_LOCAL_CAPABILITY_FILE'))
    p.add_argument('--news-inbox',default=os.getenv('MNQ_GOLD_INBOX') or None)
    p.add_argument('--forward-source',default=os.getenv('MNQ_FORWARD_SOURCE') or None);a=p.parse_args()
    if a.operation=='workflow':
        capability=Path(a.capability_file).read_text().strip()
        out=Path(a.out)
        with out.open('x') as f:json.dump(workflow(read_json(a.input),url=f'http://127.0.0.1:{a.port}/strategy/v1/step',capability=capability),f,indent=2)
        print('Private workflow written; do not commit its local capability.');return
    context=read_json(a.context) if a.context else []
    clock=None;plan=None
    if a.operation=='replay':
        plan=read_json(a.input)
        if plan.get('scope')!='SYNTHETIC_QA' or not 1<=len(plan['steps'])<=1000:raise ValueError('EXPLICIT_SYNTHETIC_REPLAY_REQUIRED')
        tick=[timestamp(plan['steps'][0]['completed_bar']['received_at'])]
        clock=lambda:tick[0]
        context=plan.get('context',context)
    strategy=Strategy(a.ledger,initialize=a.initialize,contract=a.contract,model_artifact=a.model,context=context,**({'clock':clock} if clock else {}))
    try:
        if a.operation=='replay':
            for step in plan['steps']:
                tick[0]=timestamp(step['completed_bar']['received_at'])
                print(json.dumps(strategy.step(step['completed_bar'],step.get('news_snapshot')),sort_keys=True))
        elif a.operation=='follow':
            if not a.forward_source or Path(a.forward_source).resolve()==Path(a.ledger).resolve():raise ValueError('DISTINCT_READONLY_FORWARD_SOURCE_REQUIRED')
            while True:
                for result in consume_forward(strategy,a.forward_source,news_path=a.news_inbox):print(json.dumps(result),flush=True)
                time.sleep(1)
        else:
            if not a.capability_file:raise ValueError('PRIVATE_LOCAL_CAPABILITY_FILE_REQUIRED')
            cap=Path(a.capability_file)
            if cap.exists():capability=cap.read_text().strip()
            else:
                cap.parent.mkdir(parents=True,exist_ok=True);capability=secrets.token_hex(32)
                with os.fdopen(os.open(cap,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'w') as f:f.write(capability)
            server=StrategyServer(('127.0.0.1',a.port),strategy,capability=capability,
                news_provider=(lambda:gold_snapshot(a.news_inbox,strategy.clock())) if a.news_inbox else None)
            print(json.dumps({'status':'LOCAL_RESEARCH_READY','port':a.port,'external_order_permission':False}),flush=True)
            try:server.serve_forever()
            finally:server.server_close()
    finally:strategy.close()


if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:pass
