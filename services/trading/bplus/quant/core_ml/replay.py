"""Verify saved WFO models/prediction hashes without tuning or a new final test."""
import argparse,json,gzip
from pathlib import Path
from .study import diagnostics
from .learning import CoreConfig,fit
from .portable import core_digest

def main():
    p=argparse.ArgumentParser();p.add_argument('--archive',type=Path,required=True);p.add_argument('--study',type=Path,required=True);a=p.parse_args()
    plan=json.loads((a.study/'plan.json').read_text());report=json.loads((a.study/'report.json').read_text())
    with gzip.open(a.archive/'research_rows.jsonl.gz','rt') as f:rows=[json.loads(x) for x in f]
    index={r['decision_time_utc']:r for r in rows};c=CoreConfig(**plan['config']);checked=0
    for comparison in report['comparisons']:
        folder=a.study/'fold_models'/comparison['key'].replace(':','_')
        for i,fold in enumerate(plan['folds']):
            b=json.loads((folder/(str(i)+'.json')).read_text());valid=[index[t] for t in fold['eval_times']]
            actual=diagnostics(b,valid,c)
            if actual!=comparison['walk_forward'][i]:raise ValueError('SAVED_WFO_REPLAY_FAILED:'+comparison['key'])
            checked+=1
    refits=[]
    # Full research artifact training set is all pre-exposed development rows.
    from .exposure import interval,EXPOSED
    from ..contract import timestamp
    dev=[r for r in rows if interval(r)[1]<timestamp(EXPOSED[0][0])]
    dictionary=json.loads((a.archive/'feature_dictionary.json').read_text())
    names=sorted(n for n,d in dictionary.items() if d['group']=='technical' and any(r['features']['values'].get(n) is not None for r in dev))
    for kind in ('ridge','logistic','lightgbm','xgboost'):
        expected=json.loads((a.study/'models'/('15_TECHNICAL_'+kind+'.json')).read_text())
        actual=fit(dev,names,kind,15,c,data_hash=plan['data_hash'])
        if expected!=actual:raise ValueError('ACTUAL_DATA_REFIT_HASH_FAILED:'+kind)
        refits.append({'kind':kind,'model_hash':actual['model_hash'],'equal':True})
    result=dict(saved_outer_models_replayed=checked,actual_data_refits=refits,old_holdout_evaluations=0,passed=True,execution_permitted=False)
    result['hash']=core_digest(result);(a.study/'replay_verification.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
if __name__=='__main__':main()
