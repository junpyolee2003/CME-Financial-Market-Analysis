"""Replay A's saved models to compare identical ensemble rules without new fits."""
import argparse,json,gzip
from pathlib import Path
from .research import ensembles_from_predictions,KINDS
from ..core_ml.portable import research_predict as core_predict,core_digest
from ..core_ml.learning import CoreConfig

def baseline_ensembles(rows,baseline,plan,c):
    index={r['decision_time_utc']:r for r in rows};preds={}
    for h in (5,15,60):
        for kind in KINDS:
            key=f'{h}:CFA8:{kind}';preds[key]=[]
            for i,fold in enumerate(plan['folds']):
                b=json.loads((baseline/'fold_models'/f'{h}_TECHNICAL_{kind}'/(str(i)+'.json')).read_text())
                preds[key].append({t:core_predict(b,index[t]['features']) for t in fold['eval_times']})
    return ensembles_from_predictions(preds,plan,index,c,baseline,folder_group='TECHNICAL')

def main():
    p=argparse.ArgumentParser();p.add_argument('--archive',type=Path,required=True);p.add_argument('--baseline',type=Path,required=True);p.add_argument('--study',type=Path,required=True);a=p.parse_args()
    with gzip.open(a.archive/'research_rows.jsonl.gz','rt') as f:rows=[json.loads(x) for x in f]
    plan=json.loads((a.study/'plan.json').read_text());report=json.loads((a.study/'report.json').read_text());c=CoreConfig(**plan['config'])
    if core_digest(rows)!=plan['source_data_hash']:raise ValueError('ORIGINAL_ARCHIVE_HASH_MISMATCH')
    ens,corr=baseline_ensembles(rows,a.baseline,plan,c)
    report.update(baseline_ensembles=ens,baseline_error_correlations=corr)
    for e in report['ensembles']:
        b=next(b for b in ens if b['key']==e['key']);e['baseline_ensemble_summary']=b['summary'];e['incremental_cost2_usd_vs_same_rule_baseline']=e['summary']['cost2_usd']-b['summary']['cost2_usd']
    report.pop('report_hash');report['report_hash']=core_digest(report);(a.study/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    (a.study/'baseline_comparison_receipt.json').write_text(json.dumps({'baseline_saved_models_replayed':72,'full_report_hash':report['report_hash'],'learner_comparisons_hash':core_digest(report['comparisons']),'plan_hash':plan['plan_hash'],'new_fits':0,'forward_used':False,'old_966_used':False,'execution_permitted':False},indent=2)+'\n')
    print(json.dumps({'baseline_ensembles_replayed':len(ens),'report_hash':report['report_hash']}))
if __name__=='__main__':main()
