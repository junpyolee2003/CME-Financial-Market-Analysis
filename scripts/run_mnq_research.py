"""Offline, credential-free research CLI; retain a single-use final evaluation log."""
import argparse
from datetime import datetime,timedelta,timezone
import json
from math import sin
from pathlib import Path
import random
import sqlite3
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from services.trading.data import DatasetIdentity,aggregate_1m,load_dataset,MacroObservation
from services.trading.research import research_candidates

def synthetic_dataset(n=2000):
    randomizer=random.Random(20261015)
    time=datetime(2026,10,1,0,5,tzinfo=timezone.utc)
    price=30000.0;bars=[]
    for i in range(n):
        drift=1.2 if i<600 else -0.7 if i<1200 else 0
        change=drift+randomizer.gauss(0,3)+sin(i/17)*0.5
        op=round(price*4)/4;price=max(1000,round((price+change)*4)/4)
        width=(randomizer.randint(2,16))/4
        bars.append({'close_time':(time+timedelta(minutes=5*i)).isoformat(),'open':op,'high':max(op,price)+width,
                     'low':min(op,price)-width,'close':price,'volume':randomizer.randint(1,100)})
    return {'identity':{'contract':'MNQZ26','provider':'SYNTHETIC_QA_ONLY','source_role':'SYNTHETIC_TEST_ONLY',
                        'interval_minutes':5,'retrieved_at_utc':time.isoformat()},'bars':bars}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--dataset')
    parser.add_argument('--synthetic-qa',action='store_true');parser.add_argument('--output',required=True)
    parser.add_argument('--macro');parser.add_argument('--state-dir',default='data/runtime/competition2026/research')
    args=parser.parse_args();output=Path(args.output);output.parent.mkdir(parents=True,exist_ok=True)
    if args.synthetic_qa:
        dataset=output.with_name('synthetic_qa_dataset.json')
        dataset.write_text(json.dumps(synthetic_dataset(),indent=2));args.dataset=str(dataset)
    if not args.dataset:parser.error('--dataset or --synthetic-qa is required')
    identity,bars,audit=load_dataset(args.dataset)
    if identity.interval_minutes==1:
        from dataclasses import replace
        bars=aggregate_1m(bars);identity=replace(identity,interval_minutes=5)
    macro=[]
    if args.macro:
        for row in json.loads(Path(args.macro).read_text()):
            for key in ('observation_at_utc','published_at_utc','available_at_utc'):
                row[key]=datetime.fromisoformat(row[key].replace('Z','+00:00'))
            macro.append(MacroObservation(**row))
    folder=Path(args.state_dir);folder.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(folder/'evaluations.sqlite3') as db:
        db.execute('CREATE TABLE IF NOT EXISTS evaluations(data_revision TEXT PRIMARY KEY,report_path TEXT,status TEXT)')
        if db.execute('SELECT 1 FROM evaluations WHERE data_revision=?',(audit['data_revision'],)).fetchone():
            parser.error('FINAL_EVALUATION_ALREADY_RESERVED_FOR_THIS_DATA_REVISION')
        db.execute('INSERT INTO evaluations VALUES(?,?,?)',(audit['data_revision'],str(output),'RESERVED'))
    report=research_candidates(bars,identity,macro)
    output.write_text(json.dumps(report,ensure_ascii=False,allow_nan=False,indent=2))
    with sqlite3.connect(folder/'evaluations.sqlite3') as db:
        db.execute('UPDATE evaluations SET status=? WHERE data_revision=?',('RECORDED',audit['data_revision']))
    print(json.dumps({'candidate_count':len(report['candidates']),'data_role':identity.source_role,
                      'backtest_status':report['backtest_status'],'runtime_selection':'NO_TRADE','approved_release':False}))
if __name__=='__main__':main()
