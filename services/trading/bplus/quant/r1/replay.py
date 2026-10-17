"""Re-evaluate frozen saved outer bundles; no refits, tuning or final-test labels."""
import argparse,json,gzip
from pathlib import Path
from .research import ensembles_from_predictions,measure
from ..core_ml.learning import CoreConfig
from ..core_ml.portable import research_predict as core_predict,core_digest

def main():
    p=argparse.ArgumentParser();p.add_argument('--study',type=Path,required=True);a=p.parse_args()
    with gzip.open(a.study/'development_rows.jsonl.gz','rt') as f:rows=[json.loads(x) for x in f]
    index={r['decision_time_utc']:r for r in rows};plan=json.loads((a.study/'plan.json').read_text());report=json.loads((a.study/'report.json').read_text());c=CoreConfig(**plan['config']);predictions={};replayed=0
    for comparison in report['comparisons']:
        key=comparison['key'];predictions[key]=[]
        for i,fold in enumerate(plan['folds']):
            b=json.loads((a.study/'fold_models'/key.replace(':','_')/(str(i)+'.json')).read_text());valid=[index[t] for t in fold['eval_times']]
            ps={r['decision_time_utc']:core_predict(b,r['features']) for r in valid};predictions[key].append(ps)
            actual=measure(b,valid,c,ps)
            if actual!=comparison['blocks'][i]:raise ValueError('R1_SAVED_MODEL_REPLAY_FAILED:'+key)
            replayed+=1
    ens,corr=ensembles_from_predictions(predictions,plan,index,c,a.study)
    report.update(ensembles=ens,error_correlations=corr);report.pop('report_hash');report['report_hash']=core_digest(report)
    (a.study/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    with gzip.open(a.study/'outer_predictions.jsonl.gz','wt') as f:
        for key,folds in predictions.items():
            for i,ps in enumerate(folds):
                for at,pred in ps.items():f.write(json.dumps({'key':key,'fold':i,'at':at,'prediction':pred},sort_keys=True)+'\n')
    receipt={'outer_models_replayed':replayed,'passed':True,'plan_hash':plan['plan_hash'],'report_hash_at_replay':report['report_hash'],'learner_comparisons_hash':core_digest(report['comparisons']),'old_966_used':False,'forward_used':False,'execution_permitted':False}
    (a.study/'replay_receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt))
if __name__=='__main__':main()
