"""Twelve bounded CFA fits on existing DEVELOPMENT WFO, never forward labels."""
import argparse,json,gzip,math,hashlib
from pathlib import Path
import numpy as np
import pandas as pd
from .features import augment,NAMES,FEATURE_VERSION
from .portable import combine
from ..core_ml.learning import fit,CoreConfig
from ..core_ml.portable import research_predict as core_predict,core_digest,forest_value
from ..core_ml.exposure import assert_unexposed,assert_training_archive_only
from ..core_ml.study import diagnostics
from ..learning import evaluate,reference_baselines
from ..retrospective.study import usd_metrics
from ..retrospective.shadow import ohlc_replay
from ..portable import design

KINDS=('ridge','logistic','lightgbm','xgboost')
def raw(bundle,values):
    x=design(values,bundle['transform']);h=bundle['return_head']
    if h.get('classifier_return'):
        ch=bundle['class_head'];score=ch['intercept']+sum(a*b for a,b in zip(ch['coef'],x));prob=1/(1+math.exp(-max(-700,min(700,score))))
        return prob*h['positive_mean']+(1-prob)*h['negative_mean']
    return forest_value(h,x) if 'trees' in h else h['intercept']+sum(a*b for a,b in zip(h['coef'],x))

def measure(bundle,rows,c,predictions=None):
    predictor=core_predict if predictions is None else lambda b,f:(predictions[f['decision_time_utc']] | {'out_of_distribution':predictions[f['decision_time_utc']]['out_of_distribution'] or predictions[f['decision_time_utc']].get('policy_abstain',False)})
    e=evaluate(bundle,rows,c,predictor=predictor);e['horizon_minutes']=bundle['horizon_minutes']
    return {'metrics':e['metrics'],'one_mnq':usd_metrics(e,rows,c),'prediction_hash':e['prediction_hash']}

def aggregate(blocks):
    m=[b['one_mnq'] for b in blocks];rows=sum(b['metrics']['evaluated_rows'] for b in blocks)
    return {'net_usd':sum(x['net_pnl_usd'] for x in m),'trades':sum(x['trade_count'] for x in m),
        'turnover_contracts':2*sum(x['trade_count'] for x in m),'cost2_usd':sum(x['cost_stress_usd']['2x_round_trip_cost'] for x in m),
        'cost4_usd':sum(x['cost_stress_usd']['4x_round_trip_cost'] for x in m),'max_fold_mdd':max(x['mdd_fraction'] for x in m),
        'max_fold_cvar95_usd':max(x['cvar95_loss_usd'] or 0 for x in m),
        'mae':sum(b['metrics']['return_mae']*b['metrics']['evaluated_rows'] for b in blocks)/rows,
        'brier':sum(b['metrics']['brier']*b['metrics']['evaluated_rows'] for b in blocks)/rows if all(b['metrics']['brier'] is not None for b in blocks) else None,
        'evaluated_rows':rows}

def ensembles_from_predictions(predictions,plan,index,config,out,folder_group="CFA8"):
    ensembles=[];correlations={}
    for h in (5,15,60):
        blocks=[]
        for i,fold in enumerate(plan['folds']):
            valid=[index[t] for t in fold['eval_times']];ps={}
            for r in valid:
                ts=r['decision_time_utc'];members=[predictions[f'{h}:CFA8:{k}'][i][ts] for k in KINDS]
                ps[ts]=combine(members,'SAME_TARGET_EQUAL_MEAN',plan['plan_hash'])
            b=json.loads((out/'fold_models'/f'{h}_{folder_group}_ridge'/(str(i)+'.json')).read_text());blocks.append(measure(b,valid,config,ps))
        ensembles.append(dict(key=f'{h}:EQUAL_MEAN_SAME_TARGET',blocks=blocks,summary=aggregate(blocks),calibration='UNAVAILABLE_NO_SEPARATE_ENSEMBLE_CALIBRATION'))
    for kind in KINDS:
        blocks=[];errs=[]
        for i,fold in enumerate(plan['folds']):
            valid=[index[t] for t in fold['eval_times']];ps={}
            for r in valid:
                ts=r['decision_time_utc'];members=[predictions[f'{h}:CFA8:{kind}'][i][ts] for h in (5,15,60)]
                ps[ts]=combine(members,'15M_PAYOFF_SIGN_CONSENSUS',plan['plan_hash'])
                errs.append({str(h):p['raw_return_prediction']-r['labels'][str(h)]['return'] for h,p in zip((5,15,60),members)})
            b=json.loads((out/'fold_models'/f'15_{folder_group}_{kind}'/(str(i)+'.json')).read_text());blocks.append(measure(b,valid,config,ps))
        ensembles.append(dict(key=f'15:SIGN_AGREEMENT_5_15_60:{kind}',blocks=blocks,summary=aggregate(blocks),target='15m only; other horizons veto entry, never rescale their returns'))
        correlations[kind]={'rows':len(errs),'error_correlation':pd.DataFrame(errs).corr().to_dict(),'caution':'OVERLAPPING_HORIZON_ERRORS_NOT_INDEPENDENT_ALPHA_EVIDENCE'}
    correlations['same_horizon_across_learners']={}
    for h in (5,15,60):
        errors=[]
        for i,fold in enumerate(plan['folds']):
            for t in fold['eval_times']:
                errors.append({k:predictions[f'{h}:CFA8:{k}'][i][t]['raw_return_prediction']-index[t]['labels'][str(h)]['return'] for k in KINDS})
        correlations['same_horizon_across_learners'][str(h)]=pd.DataFrame(errors).corr().to_dict()
    return ensembles,correlations

def main():
    p=argparse.ArgumentParser();p.add_argument('--archive',type=Path,required=True);p.add_argument('--baseline',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    if (a.out/'plan.json').exists():raise ValueError('PLAN_ALREADY_FROZEN')
    with gzip.open(a.archive/'research_rows.jsonl.gz','rt') as f:allrows=[json.loads(x) for x in f]
    baseplan=json.loads((a.baseline/'plan.json').read_text());oldreport=json.loads((a.baseline/'report.json').read_text())
    if core_digest(allrows)!=baseplan['data_hash'] or core_digest({k:v for k,v in oldreport.items() if k!='report_hash'})!=oldreport['report_hash']:raise ValueError('BASELINE_INPUT_BINDING_FAILED')
    from ..core_ml.exposure import interval,EXPOSED
    from ..contract import timestamp
    original=[r for r in allrows if interval(r)[1]<timestamp(EXPOSED[0][0])];assert_unexposed(original);assert_training_archive_only(original)
    bars=pd.read_csv(a.archive/'mnq_5m.csv.gz');rows=augment(original,bars);index={r['decision_time_utc']:r for r in rows};orig={r['decision_time_utc']:r for r in original}
    config=CoreConfig(**baseplan['config']);names=sorted(n for n in rows[0]['features']['values'] if n.startswith(('5m.','15m.','1h.','1d.','cfa.')) and any(r['features']['values'][n] is not None for r in rows))
    data_hash=core_digest([{'at':r['decision_time_utc'],'feature_hash':r['features']['feature_vector_hash'],'labels':r['labels']} for r in rows])
    plan={'version':'r1.cfa.plan.v1','source_commit':'cfd30839062bbddec8ea867c1b8fe03b064e510f','source_data_hash':baseplan['data_hash'],
        'baseline_report_hash':oldreport['report_hash'],'data_hash':data_hash,'source_bars_sha256':hashlib.sha256((a.archive/'mnq_5m.csv.gz').read_bytes()).hexdigest(),
        'features':NAMES,'feature_version':FEATURE_VERSION,'horizons':[5,15,60],'kinds':KINDS,'new_feature_sets':['TECH_PLUS_FIXED_CFA8'],
        'new_fit_budget':12,'outer_fits':72,'hyperparameter_budget_per_fit':2,'config':baseplan['config'],'folds':baseplan['folds'],
        'ensemble_specs':['SAME_HORIZON_EQUAL_MEAN_FOUR_LEARNERS_UNCALIBRATED','15M_PAYOFF_WITH_5_15_60_SIGN_AGREEMENT_NO_RETURN_RESCALING'],
        'importance':'15M_CFA8_TRAIN_MEDIAN_REPLACEMENT_DELTA_MAE_EACH_OUTER_FOLD_NOT_CAUSAL_NOT_SIGNAL',
        'primary_criterion':'DEVELOPMENT_2X_NET_AND_ALL_FOLDS_STABILITY_NO_AUTOMATIC_ADOPTION',
        'scope':'EXPLORATORY_RETROSPECTIVE','new_independent_final_rows':0,'forward_data_used':False,'execution_permitted':False}
    plan['plan_hash']=core_digest(plan);(a.out/'plan.json').write_text(json.dumps(plan,indent=2)+'\n')
    # No evaluation or model fitting occurs before the frozen plan write above.
    comparisons=[];predictions={};importance=[];ohlc={};stability=[]
    for h in (5,15,60):
        for kind in KINDS:
            key=f'{h}:CFA8:{kind}';blocks=[];predictions[key]=[];replays=[]
            for i,fold in enumerate(plan['folds']):
                train=[index[t] for t in fold['train_times']];valid=[index[t] for t in fold['eval_times']]
                assert_unexposed(train+valid);bundle=fit(train,names,kind,h,config,data_hash=data_hash)
                folder=a.out/'fold_models'/key.replace(':','_');folder.mkdir(parents=True,exist_ok=True)
                (folder/(str(i)+'.json')).write_text(json.dumps(bundle,sort_keys=True)+'\n')
                ps={r['decision_time_utc']:core_predict(bundle,r['features']) for r in valid};predictions[key].append(ps);blocks.append(measure(bundle,valid,config,ps))
                for n in NAMES:
                    tv=[r['features']['values'][n] for r in train if r['features']['values'][n] is not None];vv=[r['features']['values'][n] for r in valid if r['features']['values'][n] is not None]
                    stability.append({'key':key,'fold':i,'feature':n,'train_nonnull':len(tv),'eval_nonnull':len(vv),'train_mean':float(np.mean(tv)) if tv else None,'eval_mean':float(np.mean(vv)) if vv else None})
                if h==15:
                    for n in NAMES:
                        if n not in bundle['transform']['names']:importance.append({'kind':kind,'fold':i,'feature':n,'selected':False,'delta_return_mae':None});continue
                        med=bundle['transform']['median'][bundle['transform']['names'].index(n)];errors=[]
                        for r in valid:
                            values=r['features']['values']|{n:med};errors.append(abs(raw(bundle,values)-r['labels']['15']['return']))
                        importance.append({'kind':kind,'fold':i,'feature':n,'selected':True,'delta_return_mae':float(np.mean(errors))-blocks[-1]['metrics']['return_mae']})
                    subset=bars[bars.decision_time_utc<=fold['eval_end']]
                    replays.append(ohlc_replay(bundle,valid,subset,fold['eval_start'],config,predictor=core_predict))
            final=fit(rows,names,kind,h,config,data_hash=data_hash,native_dir=a.out/'native'/key.replace(':','_'))
            folder=a.out/'models';folder.mkdir(exist_ok=True);(folder/(key.replace(':','_')+'.json')).write_text(json.dumps(final,sort_keys=True)+'\n')
            old=next(r for r in oldreport['comparisons'] if r['key']==f'{h}:TECHNICAL:{kind}')
            summary=aggregate(blocks);baseline=aggregate(old['walk_forward'])
            comparisons.append(dict(key=key,blocks=blocks,summary=summary,baseline=baseline,incremental_net_usd=summary['net_usd']-baseline['net_usd'],incremental_cost2_usd=summary['cost2_usd']-baseline['cost2_usd'],model_hash=final['model_hash']))
            if replays:ohlc[kind]=replays
            print(json.dumps({'key':key,**summary}),flush=True)
            (a.out/'progress.json').write_text(json.dumps(comparisons,indent=2)+'\n')
    ensembles,correlations=ensembles_from_predictions(predictions,plan,index,config,a.out)
    from .comparison import baseline_ensembles
    baseline_ens,baseline_corr=baseline_ensembles(original,a.baseline,plan,config)
    for e in ensembles:
        b=next(b for b in baseline_ens if b['key']==e['key']);e['baseline_ensemble_summary']=b['summary'];e['incremental_cost2_usd_vs_same_rule_baseline']=e['summary']['cost2_usd']-b['summary']['cost2_usd']
    # Feature importance is development counterfactual error, not fabricated PIT features.
    report=dict(version='r1.cfa.report.v1',scope='EXPLORATORY_RETROSPECTIVE',status='INSUFFICIENT_EVIDENCE',plan_hash=plan['plan_hash'],
        input_rows=len(allrows),development_rows=len(rows),evaluation_rows_per_model=sum(len(f['eval_times']) for f in plan['folds']),comparisons=comparisons,
        reference_baselines=oldreport['reference_baselines'],ensembles=ensembles,baseline_ensembles=baseline_ens,error_correlations=correlations,baseline_error_correlations=baseline_corr,feature_importance=importance,feature_stability=stability,
        ohlc_research=ohlc,source_pit_certified=False,forward_rows_used=0,old_966_used=False,approved_models=0,operating_selection='NO_TRADE',execution_permitted=False)
    report['report_hash']=core_digest(report);(a.out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    with gzip.open(a.out/'development_rows.jsonl.gz','wt') as f:
        for r in rows:f.write(json.dumps(r,sort_keys=True)+'\n')
    print(json.dumps({'status':report['status'],'report_hash':report['report_hash'],'new_models':12}))
if __name__=='__main__':main()
