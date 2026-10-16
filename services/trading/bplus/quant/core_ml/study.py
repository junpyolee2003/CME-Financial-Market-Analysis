"""Development-only nested WFO. Exposed final windows are never evaluated."""
from dataclasses import asdict
from datetime import timedelta
import json,math,hashlib,importlib.metadata
from pathlib import Path
import numpy as np
from .exposure import EXPOSED,ARCHIVE_FRONTIER,interval,assert_unexposed,purged_before
from .learning import fit,CoreConfig
from .portable import core_predict
from ..learning import evaluate,reference_baselines
from ..retrospective.study import usd_metrics,validate
from ..contract import timestamp
from ...validation import content_hash

KINDS=('ridge','logistic','lightgbm','xgboost')
GROUPS={'TECHNICAL':('technical',),'TECH_MACRO':('technical','macro')}

def diagnostics(bundle,rows,c):
    out=evaluate(bundle,rows,c,predictor=core_predict);out['horizon_minutes']=bundle['horizon_minutes']
    ps=[core_predict(bundle,r['features']) for r in rows];ys=np.array([r['labels'][str(bundle['horizon_minutes'])]['return']>0 for r in rows])
    bins=[];probs=[p['calibrated_probability'] for p in ps]
    if all(p is not None for p in probs):
        probs=np.clip(np.array(probs),1e-8,1-1e-8)
        for low in np.arange(0,1,.1):
            mask=(probs>=low)&(probs<low+.1)
            if any(mask):bins.append(dict(lower=float(low),rows=int(sum(mask)),mean_probability=float(probs[mask].mean()),actual_up=float(ys[mask].mean())))
        ece=sum(b['rows']*abs(b['mean_probability']-b['actual_up']) for b in bins)/len(rows)
        logloss=float(-np.mean(ys*np.log(probs)+(1-ys)*np.log(1-probs)))
    else:ece=logloss=None
    # Availability/volatility strata are diagnostics, not extra model selection.
    strata={}
    for r,p in zip(rows,ps):
        v=r['features']['values'].get('5m.realized_vol20');name='VOL_GE_0.001' if v is not None and v>=.001 else 'VOL_LT_0.001' if v is not None else 'VOL_UNKNOWN'
        d=strata.setdefault(name,{'rows':0,'absolute_error_sum':0.});d['rows']+=1;d['absolute_error_sum']+=abs(p['raw_return_prediction']-r['labels'][str(bundle['horizon_minutes'])]['return'])
    return {'metrics':{**out['metrics'],'ece10':ece,'log_loss':logloss,'turnover_contracts':2*len(out['trades'])},
        'one_mnq':usd_metrics(out,rows,c),'calibration_bins':bins,'volatility_strata':strata,
        'roll_strata':'UNAVAILABLE_SINGLE_MNQZ26_NO_VERIFIED_ROLL','event_strata':'UNAVAILABLE_NO_PIT_EVENT_CORPUS',
        'prediction_hash':content_hash(ps)}

def prepare(rows,dictionary,manifest,old_report,c):
    validate(rows,manifest,dictionary)
    if content_hash({k:v for k,v in old_report.items() if k!='report_hash'})!=old_report.get('report_hash'):raise ValueError('OLD_EXPOSURE_REPORT_HASH_MISMATCH')
    if old_report.get('plan',{}).get('data_hashes',{}).get('BROAD')!=content_hash(rows):raise ValueError('ARCHIVE_NOT_BOUND_TO_PRIOR_MANIFEST')
    # All of the archive was exposed in prior development, including thin/tail
    # rows. Removing the old final set does not create a new blind final test.
    cutoff=timestamp(EXPOSED[0][0]);dev=[r for r in rows if interval(r)[1]<cutoff]
    clean=[r for r in dev if r['clean21']];folds=[]
    for start in range(1400,len(clean)-399,400):
        window=clean[start:start+400];boundary=timestamp(window[-1]['decision_time_utc'])
        valid=[r for r in window if interval(r)[1]<boundary]
        train=purged_before(dev,valid[0]['decision_time_utc'],embargo_minutes=c.embargo_minutes,
            forbidden_events={e for r in valid for e in r.get('event_ids',())})
        if len(train)<c.calibration_size+500:continue
        assert_unexposed(train+valid)
        folds.append(dict(train_times=[r['decision_time_utc'] for r in train],eval_times=[r['decision_time_utc'] for r in valid],
            train_last_label=max(r['labels']['60']['label_end_utc'] for r in train),eval_start=valid[0]['decision_time_utc'],eval_end=valid[-1]['decision_time_utc']))
    if len(folds)<2:raise ValueError('INSUFFICIENT_DEVELOPMENT_FOLDS')
    plan={'version':'core_ml.plan.v1','scope':'EXPLORATORY_RETROSPECTIVE','data_hash':content_hash(rows),'dictionary_hash':content_hash(dictionary),
        'raw_input_sha256':manifest['input_sha256'],'old_report_hash':old_report['report_hash'],'old_holdout_rows':966,'blocked_utc_intervals':EXPOSED,
        'examined_archive_frontier':ARCHIVE_FRONTIER,'development_rows':len(dev),'excluded_rows':len(rows)-len(dev),
        'folds':folds,'kinds':KINDS,'groups':GROUPS,'horizons':[5,15,60],'config':asdict(c),
        'primary_criterion':'DEVELOPMENT_MEAN_2X_COST_NET_EXPECTANCY_WITH_POSITIVE_ALL_FOLDS_AND_TAIL_REVIEW_NO_PROMOTION',
        'inner_selection':'TWO_EXPANDING_OOF_BLOCKS_TRAIN_ONLY_MSE_OR_BRIER','calibration':'SEPARATE_CHRONOLOGICAL_SIGMOID',
        'parameter_budget_per_fit':2,'new_final_holdout':'NEW_FINAL_HOLDOUT_UNAVAILABLE','forward_required':True,
        'news_full':'UNAVAILABLE_NO_TIMESTAMPED_NEWS_ARCHIVE','nq_continuous':'UNAVAILABLE_NO_VERIFIED_VENDOR_HISTORY',
        'multiple_testing_adjusted':False,'execution_permitted':False}
    return dev,{**plan,'plan_hash':content_hash(plan)}

def run(rows,dictionary,manifest,old_report,out,c=CoreConfig()):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    if (out/'plan.json').exists():raise ValueError('EXPERIMENT_DIRECTORY_ALREADY_FROZEN_USE_NEW_VERSION')
    dev,plan=prepare(rows,dictionary,manifest,old_report,c)
    (out/'plan.json').write_text(json.dumps(plan,indent=2)+'\n') # freeze BEFORE any new fits/evaluations
    index={r['decision_time_utc']:r for r in dev};comparisons=[];models={}
    for h in (5,15,60):
        for group,which in GROUPS.items():
            names=sorted(n for n,d in dictionary.items() if d['group'] in which and any(r['features']['values'].get(n) is not None for r in dev))
            for kind in KINDS:
                key=f'{h}:{group}:{kind}';blocks=[]
                for i,f in enumerate(plan['folds']):
                    train=[index[t] for t in f['train_times']];valid=[index[t] for t in f['eval_times']]
                    bundle=fit(train,names,kind,h,c,data_hash=plan['data_hash'])
                    fold_dir=out/'fold_models'/key.replace(':','_');fold_dir.mkdir(parents=True,exist_ok=True)
                    (fold_dir/(str(i)+'.json')).write_text(json.dumps(bundle,sort_keys=True)+'\n')
                    blocks.append(diagnostics(bundle,valid,c))
                # Final *research* artifact uses only the allowed development rows.
                bundle=fit(dev,names,kind,h,c,data_hash=plan['data_hash'],native_dir=out/'native'/key.replace(':','_'))
                models[key]=bundle
                Path(out/'models').mkdir(exist_ok=True)
                path=out/'models'/(key.replace(':','_')+'.json');path.write_text(json.dumps(bundle,sort_keys=True)+'\n')
                restored=json.loads(path.read_text())
                # Numerical replay uses future snapshot, but never its outcome.
                probe=rows[-1]['features'];p1=core_predict(bundle,probe);p2=core_predict(restored,probe)
                if p1!=p2:raise ValueError('JSON_RELOAD_PARITY_FAILED')
                row={'key':key,'kind':kind,'horizon':h,'ablation':group,'walk_forward':blocks,'model_hash':bundle['model_hash'],
                    'features_fitted':bundle['transform']['names'],'native_persistence':bundle['persistence_parity'],
                    'json_reload_equal':True,'training_rows':bundle['training_rows'],'calibration_rows':bundle['calibration_rows'],
                    'mean_net_2x_usd_per_trade':float(np.mean([b['one_mnq']['cost_stress_usd']['2x_round_trip_cost']/max(1,b['one_mnq']['trade_count']) for b in blocks])),
                    'sum_development_net_usd':sum(b['one_mnq']['net_pnl_usd'] for b in blocks),'final_holdout_evaluated':False}
                comparisons.append(row);print(json.dumps({k:v for k,v in row.items() if k in ('key','sum_development_net_usd','mean_net_2x_usd_per_trade')}),flush=True)
                (out/'progress.json').write_text(json.dumps(comparisons,indent=2)+'\n')
    baselines={str(h):[reference_baselines([index[t] for t in f['eval_times']],h,c) for f in plan['folds']] for h in (5,15,60)}
    selections={}
    for h in (5,15,60):
        candidates=[x for x in comparisons if x['horizon']==h];best=max(candidates,key=lambda x:(x['mean_net_2x_usd_per_trade'],x['key']))
        all_positive=all(b['one_mnq']['cost_stress_usd']['2x_round_trip_cost']>0 for b in best['walk_forward'])
        selections[str(h)]={'development_candidate':best['key'] if best['mean_net_2x_usd_per_trade']>0 and all_positive else 'NO_TRADE',
            'operating_selection':'NO_TRADE','reason':'NO_NEW_UNSEEN_PIT_FINAL_G0_G5_APPROVAL'}
    report=dict(version='core_ml.report.v1',scope='EXPLORATORY_RETROSPECTIVE',status='INSUFFICIENT_EVIDENCE',plan_hash=plan['plan_hash'],
        data_hash=plan['data_hash'],raw_rows=manifest['raw_rows'],source_sha256=manifest['input_sha256'],input_model_rows=len(rows),development_rows=len(dev),
        comparisons=comparisons,reference_baselines=baselines,selections=selections,actual_trained_models=len(models),
        final_holdout_status='NEW_FINAL_HOLDOUT_UNAVAILABLE',old_966_evaluated=False,independent_final_rows=0,forward_observations=0,
        actual_nq_rows=0,actual_news_events=0,approved_models=0,execution_permitted=False,
        environment={p:importlib.metadata.version(p) for p in ('numpy','scikit-learn','lightgbm','xgboost')})
    report['report_hash']=content_hash(report);(out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    return report,models,dev,plan
