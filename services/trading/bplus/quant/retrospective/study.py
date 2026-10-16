"""Isolated real-archive experiments with common-calendar ablation/quality splits."""
from dataclasses import dataclass,asdict
from datetime import timedelta
import math
import numpy as np
from . import SCOPE,VERSION
from .inference import infer_retrospective
from ..contract import timestamp,DICTIONARY
from ..learning import StudyConfig,fit_bundle,evaluate,splits,reserve_holdout_samples,reference_baselines
from ...validation import content_hash

@dataclass(frozen=True)
class ResearchConfig(StudyConfig):
    min_train:int=1200
    validation_size:int=400
    calibration_size:int=200
    winsor_quantile:float=.01
    def __post_init__(self):
        super().__post_init__()
        if not 0<=self.winsor_quantile<.1:raise ValueError('TRAIN_ONLY_ROBUST_PREPROCESSOR_REQUIRED')

def validate(rows,manifest,dictionary):
    if manifest.get('exploratory_use_authorized') is not True:raise ValueError('EXPLICIT_EXPLORATORY_SCOPE_REQUIRED')
    if manifest.get('execution_permitted') is not False or manifest.get('continuous_nq_created') is not False:raise ValueError('RESEARCH_BOUNDARY_REQUIRED')
    if not rows:raise ValueError('NO_ARCHIVED_RESEARCH_ROWS')
    for i,r in enumerate(rows):
        if r['source_scope']!=SCOPE or not str(r.get('contract','')).startswith('MNQ'):raise ValueError('ACTUAL_MNQ_SINGLE_CONTRACT_SCOPE_REQUIRED')
        if i and timestamp(rows[i-1]['decision_time_utc'])>=timestamp(r['decision_time_utc']):raise ValueError('CHRONOLOGICAL_RESEARCH_ROWS_REQUIRED')
        f=r['features'];now=timestamp(r['decision_time_utc'])
        if f['version']!=VERSION or f.get('scope')!=SCOPE or content_hash({k:v for k,v in f.items() if k!='feature_vector_hash'})!=f['feature_vector_hash']:raise ValueError('RESEARCH_SNAPSHOT_INTEGRITY')
        if not set(f['values'])<=dictionary.keys():raise ValueError('UNKNOWN_EXPERIMENT_FEATURE')
        for n,v in f['values'].items():
            if v is not None and (type(v) not in (int,float) or not math.isfinite(v)):raise ValueError('FINITE_FEATURE_REQUIRED')
            if f['missing_mask'].get(n)!=(v is None):raise ValueError('MISSING_MASK_MISMATCH')
            if v is not None and n not in f['provenance']:raise ValueError('PER_FEATURE_LINEAGE_REQUIRED')
        for p in f['provenance'].values():
            if p['role']!='RETROSPECTIVE_NOT_PIT_VERIFIED' or not p.get('availability_basis') or len(p['source_hash'])!=64:raise ValueError('RESEARCH_PROVENANCE_REQUIRED')
            if timestamp(p['available_at'])>now or (p.get('published_at') and timestamp(p['published_at'])>now):raise ValueError('KNOWN_FUTURE_PUBLICATION')
        for h,label in r['labels'].items():
            if label['contract']!=r['contract'] or label['segment']!=r['segment_id']:raise ValueError('TARGET_CONTRACT_SEGMENT_CROSSING')
            if timestamp(label['label_end_utc'])-timestamp(label['label_start_utc'])!=timedelta(minutes=int(h)):raise ValueError('TARGET_HORIZON_MISMATCH')

def usd_metrics(evaluation,rows,config):
    """Translate the existing non-overlapping close-to-close trades to 1 MNQ/E0.

    This does not claim next-open fills, stop execution or margin feasibility.
    """
    lookup={r['decision_time_utc']:r for r in rows};trades=evaluation['trades'];equity=peak=100000.;mdd=0.;pnls=[];sessions={};regimes={};stress={}
    for t in trades:
        r=lookup[t['at']];p=r['labels'][str(evaluation.get('horizon_minutes',5))]['entry_price'] if str(evaluation.get('horizon_minutes',5)) in r['labels'] else r['labels']['5']['entry_price']
        usd=t['net']*p*2;pnls.append(usd);equity+=usd;peak=max(peak,equity);mdd=max(mdd,1-equity/peak)
        sessions[r['session_date']]=sessions.get(r['session_date'],0)+usd
        ma=r['features']['values'].get('5m.ma20_distance_atr');regime='UP' if ma is not None and ma>=0 else 'DOWN' if ma is not None else 'UNKNOWN'
        q=r.get('liquidity_partition','UNKNOWN')+':'+regime;regimes[q]=regimes.get(q,0)+usd
    base_cost=2*config.commission_side_usd+2*config.slippage_ticks_side*.25*2
    for multiplier in (1,2,4):stress[str(multiplier)+'x_round_trip_cost']=sum(pnls)-len(pnls)*base_cost*(multiplier-1)
    ece=[]
    # Calibration error is already represented by Brier/coverage in core metrics;
    # low sample calibration remains an empirical diagnostic, never release proof.
    cvar=max(0,-float(np.mean(sorted(pnls)[:max(1,math.ceil(len(pnls)*.05))]))) if pnls else None
    return {'initial_equity_usd':100000.,'fixed_contracts':1,'net_pnl_usd':sum(pnls),'ending_equity_usd':equity,
            'return_on_initial_equity':equity/100000-1,'mdd_fraction':mdd,'cvar95_loss_usd':cvar,
            'trade_count':len(trades),'by_session_pnl_usd':sessions,'by_quality_trend_pnl_usd':regimes,'cost_stress_usd':stress,
            'cost_assumption':'RESEARCH_1_USD_PER_SIDE_PLUS_1_TICK_PER_SIDE_NOT_VERIFIED_LS_TARIFF','execution_backtest':False}

def compact_eval(bundle,rows,config):
    out=evaluate(bundle,rows,config,predictor=infer_retrospective);out['horizon_minutes']=bundle['horizon_minutes']
    return {'metrics':out['metrics'],'one_mnq':usd_metrics(out,rows,config),'prediction_hash':out['prediction_hash']}

def run_comparison(partitions,*,dictionary,manifest,ledger,config=ResearchConfig()):
    for rows in partitions.values():validate(rows,manifest,dictionary)
    base=partitions.get('CLEAN21',next(iter(partitions.values())));rawfolds,hold=splits(len(base),config)
    hold_start=base[hold]['decision_time_utc'];hold_times={r['decision_time_utc'] for r in base[hold:]}
    plans=[]
    for f in rawfolds:
        eval_rows=base[f['eval_start']:f['eval_end']];start=eval_rows[0]['decision_time_utc'];end=eval_rows[-1]['decision_time_utc']
        cutoff=min(timestamp(base[f['train_end']-1]['decision_time_utc']),timestamp(start)-timedelta(minutes=5*(max(config.horizons)//5+config.embargo_bars)))
        plans.append({'train_cutoff_utc':cutoff.isoformat(),'eval_start_utc':start,'eval_end_utc':end,'times':{r['decision_time_utc'] for r in eval_rows}})
    hashes={k:content_hash(v) for k,v in partitions.items()};data_hash=content_hash(hashes)
    groups={'TECHNICAL':('technical',),'TECH_MACRO':('technical','macro'),'TECH_NEWS':('technical','news'),'FULL':('technical','macro','news')}
    # Never compare a news-free copy as if news was observed. Detect availability
    # using pre-holdout rows only, so even feature-family eligibility is not tuned on holdout.
    observed={group:any(v is not None for r in base[:hold] for n,v in r['features']['values'].items() if dictionary[n]['group']==group) for group in ('macro','news')}
    availability={g:('AVAILABLE' if g=='TECHNICAL' or (g=='TECH_MACRO' and observed['macro']) or (g=='TECH_NEWS' and observed['news']) or (g=='FULL' and all(observed.values())) else 'UNAVAILABLE_NO_ARCHIVED_FEATURE_GROUP') for g in groups}
    enabled={g:gs for g,gs in groups.items() if availability[g]=='AVAILABLE'}
    plan={'version':'retrospective.study.v1','scope':SCOPE,'config':asdict(config),'partitions':list(partitions),'data_hashes':hashes,
          'folds':[{k:v for k,v in f.items() if k!='times'} for f in plans],'holdout_start':hold_start,'common_holdout_rows':len(hold_times),
          'ablation_status':availability,'dictionary_hash':content_hash(dictionary),'selection_rule':'COMMON_CALENDAR_PRE_HOLDOUT_WFO_ONLY',
          'news_or_macro_missing_not_neutral':True,'pit_certified':False,'execution_permitted':False}
    plan_hash=content_hash(plan);ledger.register(data_hash,plan_hash);models={};comparisons=[]
    for partition,rows in partitions.items():
        for h in config.horizons:
            for group,which in enabled.items():
                names=sorted(n for n,d in dictionary.items() if d['group'] in which)
                for kind in ('ridge','logistic'):
                    blocks=[]
                    for f in plans:
                        train=[r for r in rows if timestamp(r['decision_time_utc'])<=timestamp(f['train_cutoff_utc']) and all(timestamp(x['label_end_utc'])<timestamp(f['eval_start_utc'])-timedelta(minutes=5*config.embargo_bars) for x in r['labels'].values())]
                        valid=[r for r in rows if r['decision_time_utc'] in f['times']]
                        if len(train)<config.calibration_size+150 or not valid:raise ValueError('COMMON_FOLD_TRAINING_TOO_SMALL')
                        bundle=fit_bundle(train,names,kind,h,config,scope=SCOPE,data_hash=data_hash)
                        blocks.append(compact_eval(bundle,valid,config))
                    cutoff=timestamp(hold_start)-timedelta(minutes=5*(max(config.horizons)//5+config.embargo_bars))
                    train=[r for r in rows if timestamp(r['decision_time_utc'])<=cutoff and all(timestamp(x['label_end_utc'])<timestamp(hold_start)-timedelta(minutes=5*config.embargo_bars) for x in r['labels'].values())]
                    bundle=fit_bundle(train,names,kind,h,config,scope=SCOPE,data_hash=data_hash)
                    key=f'{partition}:{h}:{group}:{kind}';models[key]=bundle
                    score=float(np.mean([b['metrics']['expected_net_per_trade'] or 0 for b in blocks]))
                    comparisons.append({'key':key,'partition':partition,'horizon':h,'ablation':group,'kind':kind,'model_hash':bundle['model_hash'],
                                        'walk_forward':blocks,'selection_net':score,'fit_rows':len(train),'features_fitted':bundle['transform']['names']})
    choices={}
    for partition in partitions:
        for h in config.horizons:
            candidates=[c for c in comparisons if c['partition']==partition and c['horizon']==h]
            best=max(candidates,key=lambda c:(c['selection_net'],c['key']))
            choices[f'{partition}:{h}']={'candidate':best['key'] if best['selection_net']>0 else 'NO_TRADE','status':'RESEARCH_ONLY','wfo_mean_net':best['selection_net']}
    # One predeclared family, one reservation shared by broad/clean comparisons.
    hold_rows={r['decision_time_utc']:r for rows in partitions.values() for r in rows if r['decision_time_utc'] in hold_times}
    reserve_holdout_samples(ledger,list(hold_rows.values()),plan_hash)
    ledger.consume(data_hash,plan_hash,content_hash({'choices':choices,'state':'RESERVED_BEFORE_HOLDOUT'}))
    for c in comparisons:
        valid=[r for r in partitions[c['partition']] if r['decision_time_utc'] in hold_times]
        c['holdout']=compact_eval(models[c['key']],valid,config)
        # Coefficient magnitude after train-only standardization: descriptive,
        # correlated feature coefficients are not causal attributions.
        b=models[c['key']];n=len(b['transform']['names']);coefs=b['head']['coef']
        c['coefficient_contributions']=[{'feature':name,'standardized_coefficient':coefs[i],'missing_coefficient':coefs[n+i]} for i,name in enumerate(b['transform']['names'])]
    result={'version':'retrospective.study.v1','scope':SCOPE,'status':'INSUFFICIENT_EVIDENCE','actual_archive_training_completed':True,
            'data_hash':data_hash,'plan_hash':plan_hash,'plan':plan,'comparisons':comparisons,'pre_holdout_choices':choices,
            'ablation_status':availability,'holdout_used_for_selection':False,'holdout_nonreusable':True,
            'pit_valid_oos':False,'real_model_adoptions':0,'strategy_profitability_validated':False,'validated_registry_entries':0,
            'approval_blockers':['CONDITIONAL_PROVIDER_CLOCK_CALENDAR_ROLL','BACKFILL_NOT_HISTORICAL_RECEIPT','RETROSPECTIVE_FEATURE_AVAILABILITY','INSUFFICIENT_INDEPENDENT_EVENTS','NO_BROKER_FILL_VALIDATION','NO_MULTIPLE_TESTING_ADJUSTED_RELEASE'],
            'cost_assumptions':asdict(config),'execution_permitted':False}
    return {**result,'report_hash':content_hash(result)},models

def run_single(rows,*,manifest,ledger,config):
    dictionary=manifest.get('feature_dictionary') or DICTIONARY
    return run_comparison({'ARCHIVE':rows},dictionary=dictionary,manifest=manifest,ledger=ledger,config=config)
