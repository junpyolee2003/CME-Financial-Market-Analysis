"""Run actual sklearn fits on explicitly synthetic data; audit actual Stage1 without fitting."""
from pathlib import Path
from dataclasses import replace
from datetime import datetime,timedelta,timezone
import json,tempfile,hashlib,csv,gzip
import numpy as np
from .contract import Cell,DICTIONARY,snapshot
from .features import PriceObservation,targets,feature_row
from .learning import run_study,StudyConfig,optional_tree_candidates
from .registry import ModelRegistry,shadow_decision,run_shadow_cycle
from ..validation import content_hash,HoldoutLedger
ROOT=Path(__file__).resolve().parents[4]

def synthetic_rows(n=1100):
    rng=np.random.default_rng(20261016);start=datetime(2026,9,1,tzinfo=timezone.utc)
    # Known artificial dependence for engineering tests; never market evidence.
    shocks=rng.normal(0,.0007,n);r=np.zeros(n)
    for i in range(1,n):r[i]=.18*r[i-1]+shocks[i]
    close=20000*np.exp(np.cumsum(r));prices=[]
    for i,c in enumerate(close):
        t=(start+timedelta(minutes=5*i)).isoformat();o=float(close[i-1] if i else c)
        prices.append(PriceObservation(t,o,float(max(o,c)*1.0002),float(min(o,c)*.9998),float(c),float(100+i%30),t,'QA_SEGMENT','SYNTHETIC_GENERATOR',content_hash({'i':i,'seed':20261016}),'NQ_CONTINUOUS','SYNTHETIC_QA_ONLY'))
    mnq=[replace(p,instrument='MNQZ26') for p in prices];labels={str(h):targets(prices,mnq,h) for h in (5,15,60)};rows=[]
    for i in range(220,n-12):
        p=prices[i];vals={'5m.return1':r[i],'5m.realized_vol20':float(np.std(r[i-19:i+1])),
                         '5m.ma20_distance_atr':float((close[i]-np.mean(close[i-19:i+1]))/20),
                         '5m.volume_ratio20':p.volume/115.,'vix':float(18+2*np.cos(i/30)),
                         'news.direction_score':float(np.sign(r[i])) if i%11==0 else None,
                         'news.uncertainty':.7 if i%11==0 else None}
        cells=[Cell(name,float(v) if v is not None else None,p.close_time,p.close_time,p.close_time,p.close_time,'SYNTHETIC_GENERATOR',p.source_hash,'qa.features.v1','1',DICTIONARY[name]['unit'],'SYNTHETIC_QA_ONLY') for name,v in vals.items()]
        rows.append({'decision_time_utc':p.close_time,'source_scope':'SYNTHETIC_QA_ONLY','features':snapshot(cells,p.close_time,names=sorted(vals)),
                     'labels':{h:ls[p.close_time] for h,ls in labels.items()}})
    return rows,prices,mnq

def audit_actual_stage1(folder):
    folder=Path(folder)
    if not (folder/'release_manifest.json').is_file():return {'status':'INPUT_NOT_PRESENT','training_attempted':False}
    manifest=json.loads((folder/'release_manifest.json').read_text());files={}
    for name in ('mnq_axis1_1m.csv.gz','mnq_axis1_5m.csv.gz','mnq_axis1_15m.csv.gz'):
        p=folder/name
        with gzip.open(p,'rt') as f:
            reader=csv.DictReader(f);columns=reader.fieldnames;rows=sum(1 for _ in reader)
        files[name]={'rows':rows,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'columns':columns}
    return {'status':'BLOCKED_NO_TRAINING','training_attempted':False,'source_manifest_hash':content_hash(manifest),
            'stage1_decision':manifest['decision'],'files':files,'verified_numeric_ml_features':0,
            'reason':'Actual single MNQ contract and public CPI receipt estimates cannot become verified NQ continuous plus measured-receipt features',
            'execution_permitted':False}

def run_qa(output,*,actual_folder=None):
    out=Path(output);out.mkdir(parents=True,exist_ok=True);rows,prices,mnq=synthetic_rows();config=StudyConfig()
    # Independent fresh fixture DB per reproducibility run; real CLI uses persistent --ledger.
    with tempfile.TemporaryDirectory() as tmp:
        report,models=run_study(rows,scope='SYNTHETIC_QA_ONLY',stage1_manifest={},ledger=HoldoutLedger(Path(tmp)/'holdout.sqlite3'),config=config)
        registry=ModelRegistry(Path(tmp)/'registry.sqlite3')
        rejected=False
        try:registry.register_validated(next(iter(models.values())),report,{},reviewer_attestation='0'*64)
        except ValueError:rejected=True
        assert rejected and registry.list_validated()==[]
    chosen=report['pre_holdout_choices']['15']['candidate'];bundle=models[chosen];f=rows[-1]['features']
    shadow=shadow_decision(bundle,f,{'mnq_price':prices[-13].close,'equity_usd':100000,'risk_state':'NORMAL'})
    assert shadow==shadow_decision(bundle,f,{'mnq_price':prices[-13].close,'equity_usd':100000,'risk_state':'NORMAL'})
    from ..qa import fixture_inputs
    from ..engine import BPlusEngine
    from ..broker import BPlusFakeBroker
    from .contract import timestamp
    at=timestamp(f['decision_time_utc'])
    with tempfile.TemporaryDirectory() as tmp:
        fake=BPlusFakeBroker(Path(tmp)/'fake.sqlite3',now=at,lease_seconds=3600)
        engine=BPlusEngine(fake,[],fixture=True)
        frames,layers,bridge=fixture_inputs(at)
        replay=run_shadow_cycle(engine,at,frames,layers,bridge,bundle=bundle,feature_snapshot=f,regime='TREND')
        assert replay['numeric_shadow'].get('prediction') and replay['numeric_shadow']['quantity']==0 and replay['quantity']==0
        integrated={'decision_id':replay['decision_id'],'numeric_shadow_hash':replay['numeric_shadow']['shadow_hash'],
                    'numeric_prediction_hash':replay['numeric_shadow']['prediction']['prediction_hash'],
                    'engine_side':replay['side'],'engine_quantity':replay['quantity'],'fake_fills':len(fake.snapshot()['fills']),
                    'stage1_approved':False,'execution_permitted':False,'scope':'SYNTHETIC_EMPTY_STRATEGY_REGISTRY'}
    # Exercise full completed-frame generator independently of cheap ML fixture feature construction.
    feature_example=feature_row(prices[:500],prices[499].close_time)
    actual=audit_actual_stage1(actual_folder) if actual_folder else {'status':'NOT_SUPPLIED','training_attempted':False}
    summary={'scope':'SYNTHETIC_ENGINEERING_QA_NOT_MARKET_PROFITABILITY','rows':len(rows),'feature_dictionary_count':len(DICTIONARY),
             'folds':len(report['plan']['folds']),'holdout_rows':len(rows)-report['plan']['holdout_start'],
             'data_hash':report['data_hash'],'plan_hash':report['plan_hash'],'report_hash':report['report_hash'],
             'comparisons':[{'key':r['key'],'walk_forward_net':r['selection_net'],'holdout':r['holdout']['metrics'],
                             'model_hash':models[r['key']]['model_hash']} for r in report['comparisons']],
             'optional_trees':optional_tree_candidates(rows,'SYNTHETIC_QA_ONLY'),'pre_holdout_choices':report['pre_holdout_choices'],
             'reference_baselines':report['holdout_reference_baselines'],'feature_group_coverage':report['feature_group_coverage'],
             'engine_shadow':integrated,
             'shadow_hash':shadow['shadow_hash'],'shadow_side':shadow['side'],'shadow_quantity':shadow['quantity'],
             'actual_data_audit':actual,'real_model_adoptions':0,'validated_registry_entries':0,'synthetic_registration_rejected':rejected,
             'execution_permitted':False,'reproducibility_hash':content_hash({'report':report,'models':models,'shadow':shadow,'engine':integrated})}
    for name,value in [('study_report.json',report),('models.json',models),('shadow.json',shadow),('feature_example.json',feature_example),
                       ('feature_dictionary.json',DICTIONARY),('summary.json',summary)]:
        (out/name).write_text(json.dumps(value,indent=2,allow_nan=False)+'\n')
    return summary

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True);parser.add_argument('--actual-stage1')
    args=parser.parse_args();r=run_qa(args.output,actual_folder=args.actual_stage1)
    print(json.dumps({k:v for k,v in r.items() if k not in ('comparisons','actual_data_audit')},indent=2))
