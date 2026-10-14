"""Headless file replay/append watcher, always FAKE-only, never date-activated."""
import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from .core import generate_signal
from .data import BarArchive, aggregate_1m, load_dataset
from .ledger import OrderLedger
from .paper import FakeBroker, PaperCoordinator, ProcessOwner
from .portable import export_candidate
from .controls import broker_mutation_blockers

BASE_COMMIT='0b9ca99ddd31dd5d24e09e63de313bbdf2479ac2'

def replay(dataset_path,state_dir,repo_commit=BASE_COMMIT):
    state_dir=Path(state_dir)
    state_dir.mkdir(parents=True,exist_ok=True)
    identity,bars,audit=load_dataset(dataset_path)
    archive=BarArchive(state_dir/'bars.sqlite3')
    archive.append(bars,identity)
    if identity.interval_minutes==1:
        bars=aggregate_1m(bars)
    broker=FakeBroker(state_dir/'paper.sqlite3')
    coordinator=PaperCoordinator(broker,OrderLedger(state_dir/'intents.sqlite3'))
    if not coordinator.reconcile():
        return broker.snapshot()
    position=broker.snapshot()['position']
    if position and position['contract'] != identity.contract:
        broker.halt('CONTRACT_ROLL_REVIEW_REQUIRED')
        return broker.snapshot()
    for i,bar in enumerate(bars):
        if not broker.on_bar(bar): continue
        if not coordinator.reconcile(): break
        signal=generate_signal(bars[max(0,i-749):i+1])
        record=export_candidate(signal,identity.contract,bar.close,identity.source_role,identity.provider,
                                repo_commit,audit['data_revision'])
        broker.record_decision(record)
        if signal.side!='FLAT':
            coordinator.submit(record['decision_id'],identity.contract,signal,bar.close)
    result=broker.snapshot()
    result['heartbeat_at_utc']=datetime.now(timezone.utc).isoformat()
    result['data_audit']=audit
    result['external_blockers']=list(broker_mutation_blockers(datetime.now(timezone.utc)))
    temp=state_dir/'status.tmp'
    temp.write_text(json.dumps(result,ensure_ascii=False,allow_nan=False),encoding='utf-8')
    temp.replace(state_dir/'status.json')
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--dataset',required=True)
    parser.add_argument('--state-dir',default='data/runtime/competition2026')
    parser.add_argument('--watch',action='store_true')
    parser.add_argument('--poll-seconds',type=float,default=10)
    args=parser.parse_args()
    if args.poll_seconds<1: parser.error('poll-seconds must be >=1')
    with ProcessOwner(Path(args.state_dir)/'owner.lock'):
        while True:
            try:
                result=replay(args.dataset,args.state_dir)
                print(json.dumps({'mode':result['mode'],'broker_mutations_enabled':False,
                                  'last_bar':result['state']['last_bar'],'halted':result['state']['halted']}),flush=True)
            except (ValueError,OSError):
                FakeBroker(Path(args.state_dir)/'paper.sqlite3').halt('DATA_INPUT_FAILURE')
                raise
            if not args.watch: break
            time.sleep(args.poll_seconds)
if __name__=='__main__': main()
