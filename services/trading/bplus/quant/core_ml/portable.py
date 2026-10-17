"""Pure standard-library tree arithmetic, shared verbatim with offline CodeNode.

No pickle, imports of learners, approvals, broker clients or order interfaces.
"""
import math,json,hashlib
from datetime import datetime

def core_digest(v):
    return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def float32(v):
    # IEEE round-to-nearest-even without struct/numpy (CodeNode allowlist).
    if v==0:return v
    mantissa,exponent=math.frexp(v)
    if exponent < -125:return math.ldexp(round(math.ldexp(v,149)),-149)
    if exponent > 128:raise ValueError('FLOAT32_OVERFLOW')
    return math.ldexp(round(math.ldexp(mantissa,24)),exponent-24)

def tree_value(node,x,precision):
    while 'leaf' not in node:
        value=x[node['feature']]
        if precision=='float32':value=float32(value)
        left=value<node['threshold'] if node['comparison']=='<' else value<=node['threshold']
        node=node['left'] if left else node['right']
    return node['leaf']

def forest_value(head,x):
    return (head['base']+sum(tree_value(t,x,head['precision']) for t in head['trees']))*head.get('output_scale',1.)

def core_predict(bundle,features,*,retrospective_backfill=False):
    if bundle.get('scope')!='EXPLORATORY_RETROSPECTIVE' or bundle.get('release_status')!='RESEARCH' or bundle.get('execution_permitted') is not False:
        raise ValueError('ISOLATED_RESEARCH_ONLY')
    if core_digest({k:v for k,v in bundle.items() if k!='model_hash'})!=bundle.get('model_hash'):raise ValueError('MODEL_HASH_MISMATCH')
    if core_digest({k:v for k,v in features.items() if k!='feature_vector_hash'})!=features.get('feature_vector_hash'):raise ValueError('FEATURE_HASH_MISMATCH')
    now=datetime.fromisoformat(features['decision_time_utc'].replace('Z','+00:00'))
    if now.tzinfo is None or now<=datetime.fromisoformat(bundle['calibration_label_end_utc']):raise ValueError('MODEL_NOT_YET_AVAILABLE')
    if features.get('scope')!=bundle['scope'] or features['version']!=bundle['feature_version']:raise ValueError('FEATURE_SCOPE_VERSION_MISMATCH')
    for p in features.get('provenance',{}).values():
        if p['role']!='RETROSPECTIVE_NOT_PIT_VERIFIED':raise ValueError('RESEARCH_PROVENANCE_REQUIRED')
        # Explicit research replay only: retain the *actual* later backfill
        # receipt, never relabel it as historical first receipt. Strict/default
        # inference and the B+ shadow adapter continue to reject it.
        backfill=(retrospective_backfill is True and
            p.get('status')=='RETROSPECTIVE_NOT_PIT_VERIFIED' and
            p.get('availability_basis') in (
                'BACKFILL_CLOSE_TIME_HYPOTHESIS_NOT_HISTORICAL_RECEIPT',
                'ALFRED_TRUE_FIRST_RELEASE_DATE_PLUS_1D_NOT_EXACT_RELEASE_OR_RECEIPT',
                'OFFICIAL_PUBLICATION_PLUS_60S_NOT_MEASURED_RECEIPT',
                'OBSERVATION_DATE_PLUS_1D_HYPOTHESIS_UNKNOWN_PUBLICATION_AND_RECEIPT',
                'CFTC_RULE_RELEASE_PLUS_3D_NOT_VERIFIED_HOLIDAY_TIME'))
        observed_times={}
        for k in ('available_at','observation_time','published_at','received_at'):
            if p.get(k):
                stamp=datetime.fromisoformat(p[k].replace('Z','+00:00'))
                if stamp.tzinfo is None:raise ValueError('FEATURE_UTC_CLOCK_REQUIRED')
                stamp=stamp.astimezone(now.tzinfo)
                if stamp>now and not (k=='received_at' and backfill):raise ValueError('FUTURE_FEATURE')
                observed_times[k]=stamp
        if (not backfill and 'received_at' in observed_times and 'available_at' in observed_times
                and observed_times['available_at']<observed_times['received_at']):
            raise ValueError('FEATURE_RECEIPT_AVAILABILITY_INVERSION')
    tr=bundle['transform'];values=features['values'];x=[]
    for name in tr['names']:
        if features.get('missing_mask',{}).get(name)!=(values.get(name) is None):raise ValueError('MISSING_MASK_MISMATCH')
        if values.get(name) is not None and name not in features.get('provenance',{}):raise ValueError('PER_FEATURE_PROVENANCE_REQUIRED')
    for i,n in enumerate(tr['names']):
        v=values.get(n)
        if v is not None and (type(v) not in (int,float) or not math.isfinite(v)):raise ValueError('FINITE_FEATURE_REQUIRED')
        v=tr['median'][i] if v is None else v
        v=max(tr['lower'][i],min(tr['upper'][i],v))
        x.append((v-tr['mean'][i])/tr['scale'][i])
    x += [float(values.get(n) is None) for n in tr['names']]
    def linear(h):return h['intercept']+sum(a*b for a,b in zip(h['coef'],x))
    def sigmoid(v):return 1/(1+math.exp(-max(-700,min(700,v))))
    def value(h):return forest_value(h,x) if 'trees' in h else linear(h)
    score=value(bundle['class_head']);praw=sigmoid(score)
    rh=bundle['return_head'];raw=praw*rh['positive_mean']+(1-praw)*rh['negative_mean'] if rh.get('classifier_return') else value(rh)
    cal=bundle.get('calibrator');prob=sigmoid(cal['slope']*score+cal['intercept']) if cal else None
    adverse={s:max(0,linear(bundle['adverse_heads'][s])) for s in ('LONG','SHORT')}
    q=bundle['return_residual_q90']
    result={'model_version':bundle['version'],'model_hash':bundle['model_hash'],'feature_vector_hash':features['feature_vector_hash'],
            'decision_time_utc':features['decision_time_utc'],'horizon_minutes':bundle['horizon_minutes'],
            'raw_return_prediction':raw,'raw_class_probability':praw,'calibrated_probability':prob,
            'return_interval90':[raw-q,raw+q],'adverse_fraction':adverse,'out_of_distribution':max(map(abs,x))>8,
            'scope':bundle['scope'],'release_status':'RESEARCH','pit_certified':False,'validated_real_probability':None,
            'execution_permitted':False}
    return {**result,'prediction_hash':core_digest(result)}

def research_predict(bundle,features):
    """Exposed retrospective experiment only; outputs remain RESEARCH/non-PIT."""
    return core_predict(bundle,features,retrospective_backfill=True)

