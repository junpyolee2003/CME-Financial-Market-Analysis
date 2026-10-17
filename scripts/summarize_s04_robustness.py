"""Recompute fixed baselines and 24-candidate multiplicity on exposed folds."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from services.trading.bplus.w1.models import _study
from services.trading.bplus.quant.learning import reference_baselines
from services.trading.bplus.quant.core_ml.learning import CoreConfig
from services.trading.bplus.evidence.statistics import fold_sign_diagnostic


def run(study,ml,technical,out):
    s=_study(str(study.resolve()));c=CoreConfig(**s['plan']['config']);recomputed={}
    for h in (5,15,60):
        recomputed[str(h)]=[reference_baselines([s['index'][t] for t in f['eval_times']],h,c) for f in s['plan']['folds']]
    assert recomputed==s['report']['reference_baselines']
    refit=json.loads(ml.read_text());base=json.loads(technical.read_text());candidates=[]
    for x in refit['comparisons']:
        old=next(r for r in s['report']['comparisons'] if r['key']==x['key']);candidates.append((x['key'],[b['one_mnq']['cost_stress_usd']['2x_round_trip_cost'] for b in old['blocks']]))
    for x in base['comparisons']:candidates.append((x['key'],[b['one_mnq']['cost_stress_usd']['2x_round_trip_cost'] for b in x['blocks']]))
    result=fold_sign_diagnostic(candidates);result.update(reference_baselines_recomputed=recomputed,new_independent_rows=0)
    out.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({'family_size':len(candidates),'holm_rejections':sum(x['reject_at_05'] for x in result['candidates']),'actual_approvals':0}))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for n in ('study','ml','technical','out'):p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args();run(a.study,a.ml,a.technical,a.out)
