"""Bounded deterministic nested fitting and transparent JSON forest export."""
from dataclasses import dataclass,asdict
from datetime import timedelta
import json,math
import numpy as np
from sklearn.linear_model import Ridge,LogisticRegression
from ..learning import fit_transform,head
from ..portable import design
from ...validation import content_hash
from ..contract import timestamp
from .exposure import purged_before,assert_training_archive_only
from .portable import core_predict,forest_value
from . import VERSION

@dataclass(frozen=True)
class CoreConfig:
    seed:int=20261016
    max_features:int=24
    calibration_size:int=200
    embargo_minutes:int=60
    trees:int=48
    inner_folds:int=2
    commission_side_usd:float=1.
    slippage_ticks_side:float=1.
    def __post_init__(self):
        if self.embargo_minutes<60 or self.calibration_size<60 or self.inner_folds!=2 or not 8<=self.trees<=128 or self.max_features<1:raise ValueError('UNSAFE_CORE_CONFIG')
        if min(self.commission_side_usd,self.slippage_ticks_side)<0:raise ValueError('NEGATIVE_COST')

def make_estimator(kind,classification,parameter,c):
    if kind in ('ridge','logistic'):
        return LogisticRegression(C=1/parameter,random_state=c.seed,max_iter=2000) if classification else Ridge(alpha=parameter)
    common=dict(n_estimators=c.trees,max_depth=3,learning_rate=.04,random_state=c.seed,n_jobs=1)
    if kind=='lightgbm':
        from lightgbm import LGBMRegressor,LGBMClassifier
        return (LGBMClassifier if classification else LGBMRegressor)(**common,num_leaves=7,min_child_samples=64,
            reg_lambda=parameter,reg_alpha=.1,verbosity=-1,deterministic=True,force_col_wise=True)
    if kind=='xgboost':
        from xgboost import XGBRegressor,XGBClassifier
        return (XGBClassifier if classification else XGBRegressor)(**common,min_child_weight=32,reg_lambda=parameter,reg_alpha=.1,
            tree_method='hist',subsample=1.,colsample_bytree=1.,objective='binary:logistic' if classification else 'reg:squarederror')
    raise ValueError('UNKNOWN_LEARNER')

def export_head(model,kind,classification):
    if kind in ('ridge','logistic'):return head(model)
    if kind=='lightgbm':
        d=model.booster_.dump_model()
        def convert(n):
            if 'leaf_value' in n:return {'leaf':n['leaf_value']}
            if n['decision_type']!='<=':raise ValueError('UNSUPPORTED_TREE_SPLIT')
            return dict(feature=n['split_feature'],threshold=float(n['threshold']),comparison='<=',left=convert(n['left_child']),right=convert(n['right_child']))
        return {'base':0.,'precision':'float64','trees':[convert(t['tree_structure']) for t in d['tree_info']]}
    booster=model.get_booster();config=json.loads(booster.save_config());base=json.loads(config['learner']['learner_model_param']['base_score'])
    base=float(base[0] if isinstance(base,list) else base)
    if classification:base=math.log(base/(1-base))
    def convert(n):
        if 'leaf' in n:return {'leaf':n['leaf']}
        children={c['nodeid']:c for c in n['children']}
        return dict(feature=int(n['split'].lstrip('f')),threshold=float(np.float32(n['split_condition'])),comparison='<',left=convert(children[n['yes']]),right=convert(children[n['no']]))
    return {'base':base,'precision':'float32','trees':[convert(json.loads(t)) for t in booster.get_dump(dump_format='json')]}

def predict_raw(model,kind,x,classification=False):
    if not classification:return model.predict(x)
    if kind in ('ridge','logistic'):return model.decision_function(x)
    if kind=='lightgbm':return model.booster_.predict(x,raw_score=True)
    return model.predict(x,output_margin=True)

def split_fit_cal(rows,c):
    cal=rows[-c.calibration_size:]
    train=purged_before(rows[:-c.calibration_size],cal[0]['decision_time_utc'],embargo_minutes=c.embargo_minutes,
        forbidden_events={e for r in cal for e in r.get('event_ids',())})
    if len(train)<150:raise ValueError('INSUFFICIENT_PURGED_TRAIN')
    return train,cal

def fit(rows,names,kind,horizon,c,*,data_hash,native_dir=None):
    assert_training_archive_only(rows)
    train,cal=split_fit_cal(rows,c)
    parameters=(.1,10.) if kind in ('ridge','logistic') else (10.,50.)
    search=[]
    # Two expanding chronological inner OOF blocks, all before calibration.
    for parameter in parameters:
        losses=[];windows=[]
        for fraction in (.6,.8):
            start=int(len(train)*fraction);stop=min(len(train),start+max(60,int(len(train)*.2)))
            valid=train[start:stop];inner=purged_before(train[:start],valid[0]['decision_time_utc'],embargo_minutes=c.embargo_minutes,
                forbidden_events={e for r in valid for e in r.get('event_ids',())})
            if len(inner)<80:raise ValueError('INSUFFICIENT_INNER_OOF')
            yi=np.array([r['labels'][str(horizon)]['return'] for r in inner]);yv=np.array([r['labels'][str(horizon)]['return'] for r in valid])
            tr,xi=fit_transform(inner,names,yi,c.max_features,.01);xv=np.array([design(r['features']['values'],tr) for r in valid])
            classification=kind=='logistic'
            target_scale=10000. if kind in ('lightgbm','xgboost') else 1.
            m=make_estimator(kind,classification,parameter,c).fit(xi,yi>0 if classification else yi*target_scale)
            prediction=m.predict_proba(xv)[:,1] if classification else m.predict(xv)/target_scale
            loss=float(np.mean((prediction-(yv>0 if classification else yv))**2));losses.append(loss)
            windows.append({'train_rows':len(inner),'train_last_label':max(x['labels']['60']['label_end_utc'] for x in inner),
                            'validation_start':valid[0]['decision_time_utc'],'validation_end':valid[-1]['decision_time_utc'],'loss':loss})
        search.append({'parameter':parameter,'loss':float(np.mean(losses)),'folds':windows})
    parameter=min(search,key=lambda s:(s['loss'],s['parameter']))['parameter']
    y=np.array([r['labels'][str(horizon)]['return'] for r in train]);tr,x=fit_transform(train,names,y,c.max_features,.01)
    # Each family carries a return regressor + direction classifier. Linear keys
    # retain distinct Ridge-vs-Logistic primary return definitions.
    target_scale=10000. if kind in ('lightgbm','xgboost') else 1.
    rm=make_estimator(kind,False,parameter,c).fit(x,y*target_scale)
    cm=make_estimator(kind,True,parameter,c).fit(x,y>0)
    return_head=export_head(rm,kind,False);class_head=export_head(cm,kind,True)
    if target_scale!=1.:return_head['output_scale']=1/target_scale
    xc=np.array([design(r['features']['values'],tr) for r in cal]);yc=np.array([r['labels'][str(horizon)]['return'] for r in cal])
    score=predict_raw(cm,kind,xc,True);pred=rm.predict(xc)/target_scale
    calibrator=None
    scale=max(float(np.std(predict_raw(cm,kind,x,True))),1e-8)
    if len(set(yc>0))==2:
        calibrator_model=LogisticRegression(C=1.,max_iter=2000,random_state=c.seed).fit((score/scale).reshape(-1,1),yc>0)
        calibrator=dict(version='chronological.sigmoid.v2',slope=float(calibrator_model.coef_[0,0]/scale),intercept=float(calibrator_model.intercept_[0]),rows=len(cal))
    pos=float(y[y>0].mean());neg=float(y[y<=0].mean())
    if kind=='logistic':
        # Convert fitted direction into empirical TRAIN return magnitudes.
        probs=1/(1+np.exp(-score));pred=probs*pos+(1-probs)*neg
        return_head={'classifier_return':True,'positive_mean':pos,'negative_mean':neg}
    residual=sorted(abs(yc-pred));q=float(residual[min(len(residual)-1,math.ceil((len(residual)+1)*.9)-1)])
    adverse={s:head(Ridge(alpha=parameter).fit(x,[r['labels'][str(horizon)][label] for r in train])) for s,label in [('LONG','adverse_long'),('SHORT','adverse_short')]}
    b=dict(version=VERSION,kind=kind,feature_version=rows[0]['features']['version'],horizon_minutes=horizon,transform=tr,
        return_head=return_head,class_head=class_head,adverse_heads=adverse,calibrator=calibrator,return_residual_q90=q,
        scope='EXPLORATORY_RETROSPECTIVE',data_hash=data_hash,release_status='RESEARCH',execution_permitted=False,
        training_rows=len(train),calibration_rows=len(cal),fit_end_utc=train[-1]['decision_time_utc'],
        calibration_label_end_utc=max(r['labels']['60']['label_end_utc'] for r in cal),
        train_hash=content_hash([{'at':r['decision_time_utc'],'features':r['features']['feature_vector_hash'],'labels':r['labels']} for r in train]),calibration_hash=content_hash([{'at':r['decision_time_utc'],'features':r['features']['feature_vector_hash'],'labels':r['labels']} for r in cal]),config=asdict(c),inner_search=search,selected_parameter=parameter)
    # Native tree persistence is exercised before exporting portable models.
    parity={}
    if kind in ('lightgbm','xgboost'):
        from pathlib import Path
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(native_dir or temp);folder.mkdir(parents=True,exist_ok=True)
            for label,m,cls in [('return',rm,False),('direction',cm,True)]:
                path=folder/(label+('.txt' if kind=='lightgbm' else '.json'))
                if kind=='lightgbm':
                    import lightgbm as lgb
                    m.booster_.save_model(str(path));restored=lgb.Booster(model_file=str(path));rp=restored.predict(xc,raw_score=cls)
                else:
                    import xgboost as xgb
                    m.get_booster().save_model(str(path));restored=xgb.Booster();restored.load_model(str(path));rp=restored.predict(xgb.DMatrix(xc),output_margin=cls)
                original=predict_raw(m,kind,xc,cls)
                if not cls:original=original/target_scale;rp=rp/target_scale
                export=class_head if cls else return_head
                portable=np.array([forest_value(export,v) for v in xc])
                delta=float(np.max(np.abs(original-portable)));tolerance=2e-6 if cls else 2e-8
                if not np.allclose(original,rp,atol=1e-10,rtol=0) or delta>tolerance:raise ValueError(f'NATIVE_PORTABLE_PARITY:{kind}:{label}:{delta}')
                parity[label]={'native_reload_max_error':float(np.max(abs(original-rp))),'portable_max_error':delta,'native_sha256':__import__('hashlib').sha256(path.read_bytes()).hexdigest()}
    b['persistence_parity']=parity
    return {**b,'model_hash':content_hash(b)}
