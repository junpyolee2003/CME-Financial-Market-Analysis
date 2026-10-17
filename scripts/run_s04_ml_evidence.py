"""Refit 4x3 real research models and replay all 72 frozen outer models.

Previously exposed R1 development WFO only. Writes new files; never promotes a
model or calls a broker. The original 966 holdout is not loaded.
"""
import argparse,gzip,json,hashlib,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from services.trading.bplus.w1.models import _study,KINDS,validate_study
from services.trading.bplus.quant.core_ml.learning import fit,CoreConfig
from services.trading.bplus.quant.core_ml.portable import research_predict as core_predict,core_digest
from services.trading.bplus.quant.r1.research import measure,aggregate


def run(study,out):
    s=_study(str(study.resolve()));out.mkdir(parents=True,exist_ok=False)
    plan={'version':'s04.ml.refit.v1','source_plan_hash':s['plan']['plan_hash'],'source_data_hash':s['plan']['data_hash'],
          'refit_fold':0,'refits':12,'frozen_outer_replays':72,'evaluation_rows_per_model':2325,
          'config':s['plan']['config'],'scope':'ALREADY_EXPOSED_DEVELOPMENT_WFO',
          'new_independent_rows':0,'old_966_used':False,'approved_models':0,'execution_permitted':False}
    plan['plan_hash']=core_digest(plan);(out/'plan.json').write_text(json.dumps(plan,indent=2)+'\n')
    rows=s['rows'];names=sorted(n for n in rows[0]['features']['values'] if n.startswith(('5m.','15m.','1h.','1d.','cfa.')) and any(r['features']['values'][n] is not None for r in rows))
    c=CoreConfig(**s['plan']['config']);comparisons=[];parity=[];samples=[]
    for h in (5,15,60):
        for kind in KINDS:
            key=f'{h}:CFA8:{kind}';fold=s['plan']['folds'][0];train=[s['index'][t] for t in fold['train_times']];valid=[s['index'][t] for t in fold['eval_times']]
            b=fit(train,names,kind,h,c,data_hash=s['plan']['data_hash'],native_dir=out/'native'/key.replace(':','_'))
            path=out/(key.replace(':','_')+'.json');path.write_text(json.dumps(b,sort_keys=True)+'\n');reloaded=json.loads(path.read_text())
            assert b==reloaded
            refit=measure(reloaded,valid,c)
            blocks=[]
            for i,f in enumerate(s['plan']['folds']):
                vv=[s['index'][t] for t in f['eval_times']];blocks.append(measure(s['bundles'][(i,h,kind)],vv,c))
            summary=aggregate(blocks);original=next(x for x in s['report']['comparisons'] if x['key']==key)
            if summary!=original['summary']:raise ValueError('FROZEN_WFO_METRICS_CHANGED:'+key)
            comparisons.append({'key':key,'frozen_wfo':summary,'baseline':original['baseline'],
              'incremental_cost2_usd':original['incremental_cost2_usd'],'fold0_new_refit':refit,
              'native_reload_parity':b['persistence_parity'],'new_model_hash':b['model_hash'],
              'frozen_fold0_model_hash':s['bundles'][(0,h,kind)]['model_hash'],
              'new_refit_equals_frozen':b['model_hash']==s['bundles'][(0,h,kind)]['model_hash']})
            for label,bundle in [('new_refit',reloaded),('frozen_outer',s['bundles'][(0,h,kind)])]:
                r=valid[0];a=core_predict(bundle,r['features']);assert a==core_predict(bundle,r['features'])
                samples.append({'name':key+':'+label,'bundle':bundle,'features':r['features'],'expected':a})
            print(json.dumps({'model':key,'new_training_rows':b['training_rows'],'new_calibration_rows':b['calibration_rows'],'frozen_cost2_usd':summary['cost2_usd']}),flush=True)
            (out/'progress.json').write_text(json.dumps(comparisons,indent=2)+'\n')
    report={'plan':plan,'models':validate_study(study),'actual_new_refits':12,'replayed_outer_models':72,
      'frozen_inferences':27900,'comparisons':comparisons,'reference_baselines':s['report']['reference_baselines'],
      'feature_stability':s['report']['feature_stability'],'status':'INSUFFICIENT_EVIDENCE',
      'nq_news_ablation':'UNAVAILABLE_NO_VERIFIED_NQ_OR_NEWS','source_pit_certified':False,
      'approved_models':0,'execution_permitted':False}
    report['report_hash']=core_digest(report);(out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    (out/'real_parity_inputs.json').write_text(json.dumps(samples)+'\n')
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--study',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();run(a.study,a.out)
