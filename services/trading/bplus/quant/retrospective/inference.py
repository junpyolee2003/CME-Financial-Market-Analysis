"""Retrospective arithmetic replay: explicitly forbidden in ordinary inference."""
from ..portable import numerical_prediction,digest
from ..contract import timestamp
from . import SCOPE,VERSION

def infer_retrospective(bundle,features):
    if bundle.get('scope')!=SCOPE or features.get('scope')!=SCOPE:raise ValueError('ISOLATED_RETROSPECTIVE_SCOPE_REQUIRED')
    if digest({k:v for k,v in bundle.items() if k!='model_hash'})!=bundle.get('model_hash'):raise ValueError('MODEL_HASH_MISMATCH')
    if digest({k:v for k,v in features.items() if k!='feature_vector_hash'})!=features.get('feature_vector_hash'):raise ValueError('FEATURE_HASH_MISMATCH')
    if bundle['feature_version']!=features['version'] or features['version']!=VERSION:raise ValueError('RESEARCH_FEATURE_VERSION_MISMATCH')
    now=timestamp(features['decision_time_utc'])
    if now<=timestamp(bundle['calibration_label_end_utc']):raise ValueError('MODEL_NOT_YET_AVAILABLE')
    for p in features['provenance'].values():
        if timestamp(p['available_at'])>now or (p.get('published_at') and timestamp(p['published_at'])>now):raise ValueError('KNOWN_FUTURE_PUBLICATION_OR_ASSUMED_AVAILABILITY')
        if p['role']!='RETROSPECTIVE_NOT_PIT_VERIFIED':raise ValueError('RETROSPECTIVE_ROLE_REQUIRED')
    prediction=numerical_prediction(bundle,features)
    prediction.update(pit_certified=False,scope=SCOPE,validated_real_probability=None,
                      interpretation='RETROSPECTIVE_HYPOTHESIS_NOT_HISTORICALLY_AVAILABLE_SIGNAL')
    prediction.pop('prediction_hash',None);prediction['prediction_hash']=digest(prediction)
    return prediction
