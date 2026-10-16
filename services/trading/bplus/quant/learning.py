"""Train-only linear studies, chronological calibration, common WFO and sealed holdout.

Close-to-close, non-overlapping research trades are NOT execution backtests.
"""
from dataclasses import dataclass, asdict
import math
import sqlite3
import numpy as np
from sklearn.linear_model import Ridge, LogisticRegression
from .contract import DICTIONARY, VERSION, timestamp
from .portable import design, infer
from ..validation import content_hash, performance

ABLATIONS={'TECHNICAL':('technical',),'TECH_MACRO':('technical','macro'),
           'TECH_NEWS':('technical','news'),'FULL':('technical','macro','news')}
@dataclass(frozen=True)
class StudyConfig:
    horizons: tuple = (5,15,60)
    min_train: int = 300
    validation_size: int = 120
    calibration_size: int = 60
    holdout_fraction: float = .2
    embargo_bars: int = 12
    max_features: int = 32
    alphas: tuple = (.1,1.,10.)
    commission_side_usd: float = 1.
    slippage_ticks_side: float = 1.
    seed: int = 20261016
    def __post_init__(self):
        if not self.horizons or any(h not in (5,15,60) for h in self.horizons):raise ValueError('HORIZON_REQUIRED')
        if self.embargo_bars<max(self.horizons)//5 or self.min_train<150 or self.calibration_size<40 or self.validation_size<30: raise ValueError('INSUFFICIENT_SPLIT_PROTECTION')
        if not 0<self.holdout_fraction<.4 or self.max_features<1 or not self.alphas or any(a<=0 for a in self.alphas): raise ValueError('INVALID_STUDY_CONFIG')
        if min(self.commission_side_usd,self.slippage_ticks_side)<0:raise ValueError('NEGATIVE_COST')

def matrix(rows,names):
    return np.array([[np.nan if r['features']['values'].get(n) is None else r['features']['values'][n] for n in names] for r in rows],dtype=float)

def fit_transform(rows,names,y,max_features,winsor_quantile=0):
    raw=matrix(rows,names); usable=np.flatnonzero(np.isfinite(raw).any(axis=0))
    if not len(usable): raise ValueError('NO_OBSERVED_TRAINING_FEATURES')
    raw=raw[:,usable];names=[names[i] for i in usable]
    med=np.array([np.median(c[np.isfinite(c)]) for c in raw.T]); filled=np.where(np.isnan(raw),med,raw)
    bounds=None
    if winsor_quantile:
        lo=np.quantile(filled,winsor_quantile,axis=0);hi=np.quantile(filled,1-winsor_quantile,axis=0)
        filled=np.clip(filled,lo,hi);bounds=(lo,hi)
    means=filled.mean(axis=0); scales=filled.std(axis=0);scales[scales<1e-12]=1
    z=(filled-means)/scales;center=np.array(y)-np.mean(y)
    # Supervised screening is fitted on training rows only; ties by dictionary order.
    strength=np.abs(z.T@center); indices=sorted(range(len(names)),key=lambda i:(-strength[i],names[i]))[:max_features]
    tr={'names':[names[i] for i in indices],'median':med[indices].tolist(),'mean':means[indices].tolist(),'scale':scales[indices].tolist(),
        'selection':'TRAIN_ONLY_ABSOLUTE_COVARIANCE','imputation':'TRAIN_MEDIAN_WITH_EXPLICIT_MISSING_INDICATORS'}
    if bounds is not None:tr.update(lower=bounds[0][indices].tolist(),upper=bounds[1][indices].tolist(),winsor_quantile=winsor_quantile)
    return tr,np.array([design(r['features']['values'],tr) for r in rows])

def head(model):return {'coef':np.ravel(model.coef_).tolist(),'intercept':float(np.ravel(np.asarray(model.intercept_))[0])}
def estimator(kind,alpha,seed):return Ridge(alpha=alpha) if kind=='ridge' else LogisticRegression(C=1/alpha,max_iter=1500,random_state=seed,solver='lbfgs')

def fit_bundle(rows,names,kind,horizon,config,*,scope,data_hash):
    from .core_ml.exposure import assert_training_archive_only
    assert_training_archive_only(rows)
    k=horizon//5;cut=len(rows)-config.calibration_size-k
    if cut<80:raise ValueError('INSUFFICIENT_TRAIN_CALIBRATION_ROWS')
    train=rows[:cut];cal=rows[cut+k:];y=np.array([r['labels'][str(horizon)]['return'] for r in train]); labels=(y>0).astype(int)
    if len(set(labels))<2:raise ValueError('SINGLE_TRAIN_CLASS')
    # Inner hyperparameter search, before calibration. Feature selection/scaling refitted for inner train only.
    split=int(len(train)*.75);inner=train[:split-k];valid=train[split:]
    yi=np.array([r['labels'][str(horizon)]['return'] for r in inner]); iv=np.array([r['labels'][str(horizon)]['return'] for r in valid])
    if len(set(yi>0))<2:raise ValueError('SINGLE_INNER_CLASS')
    tr,xi=fit_transform(inner,names,yi,config.max_features,getattr(config,'winsor_quantile',0));xv=np.array([design(r['features']['values'],tr) for r in valid]);scores=[]
    for alpha in config.alphas:
        m=estimator(kind,alpha,config.seed).fit(xi,yi if kind=='ridge' else yi>0)
        pred=m.predict(xv) if kind=='ridge' else m.predict_proba(xv)[:,1]
        loss=float(np.mean((pred-(iv if kind=='ridge' else iv>0))**2));scores.append((loss,alpha))
    alpha=min(scores)[1];tr,x=fit_transform(train,names,y,config.max_features,getattr(config,'winsor_quantile',0))
    model=estimator(kind,alpha,config.seed).fit(x,y if kind=='ridge' else labels)
    xc=np.array([design(r['features']['values'],tr) for r in cal]);yc=np.array([r['labels'][str(horizon)]['return'] for r in cal])
    score=model.predict(xc) if kind=='ridge' else model.decision_function(xc)
    # Fixed train-scale before sigmoid calibration avoids Ridge's tiny-return unit penalty.
    s=max(float(np.std(model.predict(x) if kind=='ridge' else model.decision_function(x))),1e-8)
    calibrator=None
    if len(set(yc>0))==2:
        cm=LogisticRegression(C=1.,max_iter=1500,random_state=config.seed).fit((score/s).reshape(-1,1),yc>0)
        calibrator={'version':'sigmoid.chronological.v1','slope':float(cm.coef_[0,0]/s),'intercept':float(cm.intercept_[0]),
                    'rows':len(cal),'start':cal[0]['decision_time_utc'],'end':cal[-1]['decision_time_utc']}
    pos=float(y[y>0].mean());neg=float(y[y<=0].mean())
    predicted=score if kind=='ridge' else model.predict_proba(xc)[:,1]*pos+(1-model.predict_proba(xc)[:,1])*neg
    residual=sorted(abs(yc-predicted));q=float(residual[min(len(residual)-1,math.ceil((len(residual)+1)*.90)-1)])
    adverse={}
    for side,label in [('LONG','adverse_long'),('SHORT','adverse_short')]:
        adverse[side]=head(Ridge(alpha=alpha).fit(x,[r['labels'][str(horizon)][label] for r in train]))
    bundle={'version':'bplus.linear.v1','feature_version':rows[0]['features']['version'] if scope=='EXPLORATORY_RETROSPECTIVE' else VERSION,'kind':kind,'horizon_minutes':horizon,'transform':tr,
            'head':head(model),'adverse_heads':adverse,'calibrator':calibrator,'return_residual_q90':q,
            'positive_mean':pos,'negative_mean':neg,'alpha':alpha,'scope':scope,'data_hash':data_hash,
            'fit_end_utc':train[-1]['decision_time_utc'],'fit_label_end_utc':max(r['labels'][str(horizon)]['label_end_utc'] for r in train),
            'calibration_label_end_utc':max(r['labels'][str(horizon)]['label_end_utc'] for r in cal),
            'training_rows':len(train),'calibration_rows':len(cal),'release_status':'RESEARCH','execution_permitted':False}
    return {**bundle,'model_hash':content_hash(bundle)}

def evaluate(bundle,rows,config,*,predictor=infer):
    h=str(bundle['horizon_minutes']); predictions=[];trades=[];last_exit=None;errors=[];briers=[];cover=[];adverse_errors=[]
    for r in rows:
        if timestamp(r['decision_time_utc'])<=timestamp(bundle['calibration_label_end_utc']):raise ValueError('EVALUATION_LABEL_OVERLAP')
        p=predictor(bundle,r['features']);label=r['labels'][h];predictions.append(p);errors.append(abs(p['raw_return_prediction']-label['return']))
        if p['calibrated_probability'] is not None:briers.append((p['calibrated_probability']-(label['return']>0))**2)
        cover.append(p['return_interval90'][0]<=label['return']<=p['return_interval90'][1]);side=1 if p['raw_return_prediction']>0 else -1
        adverse_errors.append(abs(p['adverse_fraction']['LONG' if side==1 else 'SHORT']-label['adverse_long' if side==1 else 'adverse_short']))
        if last_exit and timestamp(r['decision_time_utc'])<timestamp(last_exit):continue
        cost=(2*config.commission_side_usd+2*config.slippage_ticks_side*.25*2)/(2*label['entry_price'])
        if abs(p['raw_return_prediction'])<=cost or p['out_of_distribution']:continue
        net=side*label['execution_return']-cost;trades.append({'at':r['decision_time_utc'],'exit':label['label_end_utc'],'net':net,'net_double_cost':net-cost})
        last_exit=label['label_end_utc']
    rets=[t['net'] for t in trades];metrics=performance(rets) if rets else {'trade_count':0,'net_compounded_return':0.,'mdd_fraction':0.,'cvar95_loss_fraction':None,'fees_already_included':True}
    metrics.update(return_mae=float(np.mean(errors)),brier=float(np.mean(briers)) if briers else None,
                   interval90_coverage=float(np.mean(cover)),adverse_mae=float(np.mean(adverse_errors)),
                   expected_net_per_trade=float(np.mean(rets)) if rets else None,
                   expected_net_double_cost=float(np.mean([t['net_double_cost'] for t in trades])) if trades else None,
                   directional_accuracy=float(np.mean([(p['raw_return_prediction']>0)==(r['labels'][h]['return']>0) for p,r in zip(predictions,rows)])),
                   evaluated_rows=len(rows),execution_backtest=False)
    return {'metrics':metrics,'prediction_hash':content_hash(predictions),'trades':trades}

def splits(n,config):
    k=max(config.horizons)//5;hold=int(n*(1-config.holdout_fraction));folds=[]
    start=config.min_train+k+config.embargo_bars
    while start+config.validation_size<=hold-k:
        folds.append({'train_end':start-k-config.embargo_bars,'eval_start':start,'eval_end':start+config.validation_size})
        start+=config.validation_size
    if len(folds)<2:raise ValueError('AT_LEAST_TWO_WALK_FORWARD_BLOCKS_REQUIRED')
    return folds,hold

def validate_rows(rows,scope):
    if not rows:raise ValueError('NO_STUDY_ROWS')
    for i,r in enumerate(rows):
        if r['source_scope']!=scope:raise ValueError('DATA_SCOPE_MISMATCH')
        if i and timestamp(rows[i-1]['decision_time_utc'])>=timestamp(r['decision_time_utc']):raise ValueError('CHRONOLOGICAL_ROWS_REQUIRED')
        f=r['features']; body={k:v for k,v in f.items() if k!='feature_vector_hash'}
        if content_hash(body)!=f['feature_vector_hash'] or timestamp(f['decision_time_utc'])!=timestamp(r['decision_time_utc']):raise ValueError('SNAPSHOT_HASH_OR_TIME_MISMATCH')
        if f['version']!=VERSION or not set(f['values'])<=DICTIONARY.keys():raise ValueError('FEATURE_SCHEMA_MISMATCH')
        for n,v in f['values'].items():
            if v is not None and (type(v) not in (int,float) or not math.isfinite(v)):raise ValueError('FINITE_FEATURE_REQUIRED')
            if f['missing_mask'].get(n)!=(v is None):raise ValueError('MISSING_MASK_MISMATCH')
        for n,c in f['provenance'].items():
            if c['received_at'] is None or c['availability_basis']!='MEASURED_RECEIPT' or max(timestamp(c['available_at']),timestamp(c['received_at']),timestamp(c['published_at']),timestamp(c['corrected_at'] or c['published_at']))>timestamp(r['decision_time_utc']):raise ValueError('PIT_FEATURE_LEAKAGE')
            if c['role']!=('SYNTHETIC_QA_ONLY' if scope=='SYNTHETIC_QA_ONLY' else 'VERIFIED_PIT'):raise ValueError('UNQUALIFIED_STUDY_SOURCE')
        for h,label in r['labels'].items():
            start=timestamp(label.get('label_start_utc',r['decision_time_utc']));decision=timestamp(r['decision_time_utc'])
            if timestamp(label['label_end_utc'])-start!=__import__('datetime').timedelta(minutes=int(h)) or not start<=decision<start+__import__('datetime').timedelta(minutes=5):raise ValueError('TARGET_HORIZON_MISMATCH')
            if not all(math.isfinite(label[n]) for n in ('return','execution_return','entry_price','adverse_long','adverse_short')) or label['entry_price']<=0:raise ValueError('INVALID_TARGET')

def reserve_holdout_samples(ledger,rows,plan_hash):
    """Protect the same time window even if training features/labels/dataset hash change.

    An interrupted reserved evaluation burns the window; reuse is never silent.
    """
    # Canonical UTC timestamps and target coverage prevent reuse by changing
    # timestamp spelling, receipt delay, or shifting into already exposed labels.
    from .core_ml.exposure import assert_unexposed
    assert_unexposed(rows)
    keys=set()
    for r in rows:
        labels=list(r['labels'].values())
        start=timestamp(labels[0].get('label_start_utc',r['decision_time_utc']))
        end=max(timestamp(x['label_end_utc']) for x in labels)
        while start<=end:
            keys.add(content_hash({'scope':r['source_scope'],'at':start.isoformat(),'universe':'BPLUS_NQ_MNQ_5M'}))
            start+=__import__('datetime').timedelta(minutes=5)
    keys=sorted(keys)
    with sqlite3.connect(ledger.path) as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS numeric_holdout_samples(sample_id TEXT PRIMARY KEY, plan_hash TEXT)')
        if any(db.execute('SELECT 1 FROM numeric_holdout_samples WHERE sample_id=?',(k,)).fetchone() for k in keys):raise ValueError('HOLDOUT_WINDOW_ALREADY_RESERVED')
        from .core_ml.exposure import interval,overlaps
        db.execute('CREATE TABLE IF NOT EXISTS global_exposure(start TEXT,end TEXT,plan TEXT)')
        existing=list(db.execute('SELECT start,end FROM global_exposure'))
        if any(overlaps(r,existing) for r in rows):raise ValueError('HOLDOUT_WINDOW_ALREADY_RESERVED_GLOBAL')
        db.executemany('INSERT INTO global_exposure VALUES(?,?,?)',[(a.isoformat(),b.isoformat(),plan_hash) for a,b in map(interval,rows)])
        db.executemany('INSERT INTO numeric_holdout_samples VALUES(?,?)',[(k,plan_hash) for k in keys])

def reference_baselines(rows,horizon,config):
    result={};h=str(horizon)
    for strategy in ('NO_TRADE','ALWAYS_LONG','MOMENTUM_5M'):
        returns=[];last=None
        for r in rows:
            if strategy=='NO_TRADE':continue
            if last and timestamp(r['decision_time_utc'])<timestamp(last):continue
            label=r['labels'][h];v=r['features']['values'].get('5m.return1')
            if strategy=='MOMENTUM_5M' and (v is None or v==0):continue
            side=1 if strategy=='ALWAYS_LONG' or v>0 else -1
            cost=(2*config.commission_side_usd+2*config.slippage_ticks_side*.25*2)/(2*label['entry_price'])
            returns.append(side*label['execution_return']-cost);last=label['label_end_utc']
        result[strategy]=performance(returns) if returns else {'trade_count':0,'net_compounded_return':0.,'mdd_fraction':0.,'cvar95_loss_fraction':None}
    return result

def run_study(rows,*,scope,stage1_manifest,ledger,config=StudyConfig()):
    if scope=='EXPLORATORY_RETROSPECTIVE':
        from .retrospective.study import run_single
        return run_single(rows,manifest=stage1_manifest,ledger=ledger,config=config)
    if scope not in ('SYNTHETIC_QA_ONLY','REAL_PIT_REVIEWED'):raise ValueError('STUDY_SCOPE_REQUIRED')
    if scope!='SYNTHETIC_QA_ONLY' and not all(stage1_manifest.get(k) is True for k in ('approved_for_unqualified_research','nq_continuous_verified','mnq_execution_labels_verified','historical_receipt_verified')):raise ValueError('STAGE1_REAL_TRAINING_BLOCKED')
    validate_rows(rows,scope);folds,hold=splits(len(rows),config);data_hash=content_hash(rows)
    plan={'version':'quant.study.v1','config':asdict(config),'folds':folds,'holdout_start':hold,'n':len(rows),'ablations':ABLATIONS,
          'candidate_kinds':['ridge','logistic'],'selection_rule':'PRE_HOLDOUT_WFO_MEAN_NET_NO_AUTOMATIC_APPROVAL',
          'optional_trees':'SKIPPED_INSUFFICIENT_REVIEWED_REAL_DATA','scope':scope}
    plan_hash=content_hash(plan);ledger.register(data_hash,plan_hash);models={};report=[]
    for horizon in config.horizons:
        for group,groups in ABLATIONS.items():
            names=sorted(n for n,d in DICTIONARY.items() if d['group'] in groups)
            for kind in ('ridge','logistic'):
                blocks=[]
                for fold in folds:
                    b=fit_bundle(rows[:fold['train_end']],names,kind,horizon,config,scope=scope,data_hash=data_hash)
                    blocks.append(evaluate(b,rows[fold['eval_start']:fold['eval_end']],config))
                key=f'{horizon}:{group}:{kind}'
                score=float(np.mean([x['metrics']['expected_net_per_trade'] or 0 for x in blocks]))
                report.append({'key':key,'horizon':horizon,'ablation':group,'kind':kind,'walk_forward':blocks,'selection_net':score})
                end=hold-max(config.horizons)//5-config.embargo_bars
                models[key]=fit_bundle(rows[:end],names,kind,horizon,config,scope=scope,data_hash=data_hash)
    # Freeze group choices BEFORE reading holdout labels for evaluation; no news/macro forced adoption.
    chosen={}
    for horizon in config.horizons:
        candidates=[r for r in report if r['horizon']==horizon];base=max([r for r in candidates if r['ablation']=='TECHNICAL'],key=lambda r:(r['selection_net'],r['key']))
        best=max(candidates,key=lambda r:(r['selection_net'],r['key']))
        chosen[str(horizon)]={'candidate':best['key'] if best['selection_net']>base['selection_net'] else base['key'],
                             'incremental_net_vs_technical':max(0,best['selection_net']-base['selection_net']),
                             'status':'RESEARCH_CANDIDATE_ONLY_NOT_RELEASE_APPROVAL'}
    # Reserve dataset holdout once, atomically, before any holdout evaluation.
    reserve_holdout_samples(ledger,rows[hold:],plan_hash)
    ledger.consume(data_hash,plan_hash,content_hash({'frozen_choices':chosen,'reservation':'BEFORE_HOLDOUT_EVALUATION'}))
    for r in report:
        r['model_hash']=models[r['key']]['model_hash']
        r['holdout']=evaluate(models[r['key']],rows[hold:],config)
    result={'version':'quant.study.v1','scope':scope,'data_hash':data_hash,'plan_hash':plan_hash,'plan':plan,'comparisons':report,
            'holdout_reference_baselines':{str(h):reference_baselines(rows[hold:],h,config) for h in config.horizons},
            'feature_group_coverage':{group:sum(v is not None for r in rows for n,v in r['features']['values'].items() if DICTIONARY[n]['group']==group) for group in ('technical','macro','news')},
            'pre_holdout_choices':chosen,'holdout_used_for_selection':False,'holdout_scope':'ONE_PREDECLARED_FAMILY_OF_24_COMPARISONS',
            'real_model_adoptions':0,'strategy_profitability_validated':False,'model_registry_status':'RESEARCH_ARTIFACTS_ONLY',
            'multiple_testing_adjusted':False,'approval_blockers':['NO_REAL_PIT_RELEASE','NO_G0_G5_RELEASE','NO_MULTIPLE_TESTING_ADJUSTED_EDGE','NO_EXECUTION_FILL_BACKTEST'],
            'execution_permitted':False}
    return {**result,'report_hash':content_hash(result)},models

def optional_tree_candidates(rows,scope):
    """Eligibility check. Optional fits use the same outer/inner protocol in caller, never auto-selected."""
    import importlib.util
    return {name:{'installed':importlib.util.find_spec(module) is not None,
                  'eligible':scope=='REAL_PIT_REVIEWED' and len(rows)>=5000,
                  'status':'RESEARCH_COMPARISON_REQUIRED' if scope=='REAL_PIT_REVIEWED' and len(rows)>=5000 else 'SKIPPED_INSUFFICIENT_REVIEWED_REAL_DATA'}
            for name,module in [('LightGBM','lightgbm'),('XGBoost','xgboost')]}
