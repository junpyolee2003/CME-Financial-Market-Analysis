"""Frozen technical-only 4x3 baseline, six exposed folds, no refitting."""
import argparse,gzip,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from services.trading.bplus.quant.r1.research import measure,aggregate
from services.trading.bplus.quant.core_ml.learning import CoreConfig
from services.trading.bplus.quant.core_ml.portable import core_digest


def run(package,out):
    plan=json.loads((package/'study/plan.json').read_text());reference=json.loads((package/'baseline/report.json').read_text())
    needed={t for f in plan['folds'] for t in f['eval_times']};rows={}
    with gzip.open(package/'archive/research_rows.jsonl.gz','rt') as stream:
        for line in stream:
            r=json.loads(line)
            if r['decision_time_utc'] in needed:rows[r['decision_time_utc']]=r
    if len(rows)!=2325:raise ValueError('EXACT_EXPOSED_WFO_REQUIRED')
    c=CoreConfig(**plan['config']);result=[]
    for h in (5,15,60):
        for kind in ('ridge','logistic','lightgbm','xgboost'):
            blocks=[]
            for i,f in enumerate(plan['folds']):
                b=json.loads((package/f'baseline/fold_models/{h}_TECHNICAL_{kind}/{i}.json').read_text())
                blocks.append(measure(b,[rows[t] for t in f['eval_times']],c))
            summary=aggregate(blocks);old=next(x for x in reference['comparisons'] if x['key']==f'{h}:TECHNICAL:{kind}')
            assert summary==aggregate(old['walk_forward'])
            result.append({'key':f'{h}:TECHNICAL:{kind}','summary':summary,'blocks':blocks})
            print(json.dumps({'key':result[-1]['key'],'exact_reference_match':True}),flush=True)
    r={'version':'s04.technical.baseline.v1','comparisons':result,'saved_models_replayed':72,'inferences':27900,
       'evaluation_timestamps':2325,'scope':'ALREADY_EXPOSED_DEVELOPMENT_WFO','new_independent_rows':0,
       'old_966_used':False,'refits':0,'execution_permitted':False};r['report_hash']=core_digest(r)
    out.write_text(json.dumps(r,indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--package',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();run(a.package,a.out)
