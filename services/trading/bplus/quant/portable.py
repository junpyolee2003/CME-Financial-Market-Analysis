"""JSON-only linear inference for Python and ProgramGarden. No pickle/transport."""
import math, json, hashlib
from datetime import datetime

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def design(values,transform):
    z=[]
    for i,name in enumerate(transform['names']):
        value=values.get(name)
        if value is not None and (type(value) not in (int,float) or not math.isfinite(value)): raise ValueError('INVALID_NUMERIC_INPUT')
        v=transform['median'][i] if value is None else value
        if 'lower' in transform:v=max(transform['lower'][i],min(transform['upper'][i],v))
        z.append((v-transform['mean'][i])/transform['scale'][i])
    return z+[float(values.get(n) is None) for n in transform['names']]

def linear(head,x): return head['intercept']+sum(a*b for a,b in zip(head['coef'],x))
def sigmoid(v): return 1/(1+math.exp(-max(-700,min(700,v))))

def infer(bundle,feature_snapshot):
    if bundle.get('scope')=='EXPLORATORY_RETROSPECTIVE':raise ValueError('RETROSPECTIVE_MODEL_REQUIRES_ISOLATED_RESEARCH_INFERENCE')
    body={k:v for k,v in bundle.items() if k!='model_hash'}
    if digest(body)!=bundle.get('model_hash'): raise ValueError('MODEL_HASH_MISMATCH')
    if digest({k:v for k,v in feature_snapshot.items() if k!='feature_vector_hash'})!=feature_snapshot.get('feature_vector_hash'): raise ValueError('FEATURE_HASH_MISMATCH')
    asof=datetime.fromisoformat(feature_snapshot['decision_time_utc'].replace('Z','+00:00'))
    if asof.tzinfo is None:raise ValueError('UTC_TIMESTAMP_REQUIRED')
    if asof<=datetime.fromisoformat(bundle['calibration_label_end_utc'].replace('Z','+00:00')):raise ValueError('MODEL_NOT_YET_AVAILABLE')
    for c in feature_snapshot.get('provenance',{}).values():
        times=(c['available_at'],c['published_at'],c['received_at'],c.get('corrected_at') or c['published_at'])
        if any(t is None or datetime.fromisoformat(t.replace('Z','+00:00'))>asof for t in times):raise ValueError('PIT_FEATURE_LEAKAGE')
    if bundle['feature_version']!=feature_snapshot['version']: raise ValueError('FEATURE_VERSION_MISMATCH')
    return numerical_prediction(bundle,feature_snapshot)

def numerical_prediction(bundle,feature_snapshot):
    # Arithmetic only. Callers enforce their own explicitly separate provenance boundary.
    x=design(feature_snapshot['values'],bundle['transform']);score=linear(bundle['head'],x)
    raw_probability=sigmoid(score) if bundle['kind']=='logistic' else None
    cal=bundle.get('calibrator');prob=sigmoid(cal['intercept']+cal['slope']*score) if cal else None
    expected=score if bundle['kind']=='ridge' else ((raw_probability*bundle['positive_mean'])+((1-raw_probability)*bundle['negative_mean']))
    adverse={side:max(0,linear(bundle['adverse_heads'][side],x)) for side in ('LONG','SHORT')}
    q=bundle['return_residual_q90'];ood=max([abs(v) for v in x[:len(bundle['transform']['names'])]] or [0])>8
    p={'model_version':bundle['version'],'model_hash':bundle['model_hash'],'feature_vector_hash':feature_snapshot['feature_vector_hash'],
       'decision_time_utc':feature_snapshot['decision_time_utc'],'horizon_minutes':bundle['horizon_minutes'],
       'raw_return_prediction':expected,'raw_class_probability':raw_probability,'calibrated_probability':prob,
       'calibration_version':cal['version'] if cal else None,'calibration_scope':bundle['scope'],
       'return_interval90':[expected-q,expected+q],'interval_is_marginal_not_conditional_guarantee':True,
       'adverse_fraction':adverse,'out_of_distribution':ood,'scope':bundle['scope'],'release_status':'RESEARCH',
       'data_hash':bundle['data_hash'],'execution_permitted':False}
    return {**p,'prediction_hash':digest(p)}
