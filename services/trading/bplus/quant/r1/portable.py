"""Pure research ensembles. Different target returns are never averaged."""
import math
from ..core_ml.portable import core_digest

def combine(members,rule,plan_hash):
    if not members or any(p.get('release_status')!='RESEARCH' or p.get('execution_permitted') is not False for p in members):raise ValueError('RESEARCH_FORECASTS_REQUIRED')
    if len({p['decision_time_utc'] for p in members})!=1 or len({p['feature_vector_hash'] for p in members})!=1:raise ValueError('COMMON_DECISION_SNAPSHOT_REQUIRED')
    if any(type(p.get('raw_return_prediction')) not in (int,float) or not math.isfinite(p['raw_return_prediction']) for p in members):raise ValueError('FINITE_RETURN_REQUIRED')
    if rule=='SAME_TARGET_EQUAL_MEAN':
        if len({p['horizon_minutes'] for p in members})!=1:raise ValueError('DIFFERENT_TARGET_RETURNS_MUST_NOT_BE_POOLED')
        result=dict(members[0]);result.update(raw_return_prediction=sum(p['raw_return_prediction'] for p in members)/len(members),
            raw_class_probability=None,calibrated_probability=None,ensemble='SAME_TARGET_EQUAL_MEAN_UNCALIBRATED',model_version='r1.fixed_equal_mean.v1')
        result['return_interval90']=[min(p['return_interval90'][0] for p in members),max(p['return_interval90'][1] for p in members)]
        result['ensemble_interval_is_unvalidated_envelope']=True
    elif rule=='15M_PAYOFF_SIGN_CONSENSUS':
        if sorted(p['horizon_minutes'] for p in members)!=[5,15,60]:raise ValueError('EXACT_5_15_60_EXPERTS_REQUIRED')
        result=dict(next(p for p in members if p['horizon_minutes']==15))
        signs={1 if p['raw_return_prediction']>0 else -1 if p['raw_return_prediction']<0 else 0 for p in members}
        result.update(policy_abstain=len(signs)!=1,model_version='r1.fixed_sign_consensus.v1',probability_scope='ORIGINAL_15M_EXPERT_NOT_CALIBRATED_GATE')
    else:raise ValueError('UNKNOWN_PREDECLARED_ENSEMBLE')
    result['adverse_fraction']={s:max(p['adverse_fraction'][s] for p in members) for s in ('LONG','SHORT')}
    result['out_of_distribution']=any(p['out_of_distribution'] for p in members)
    result['model_hash']=core_digest({'plan':plan_hash,'member_hashes':[p['model_hash'] for p in members],'rule':rule})
    result['execution_permitted']=False;result['validated_real_probability']=None
    result['prediction_hash']=core_digest({k:v for k,v in result.items() if k!='prediction_hash'})
    return result
