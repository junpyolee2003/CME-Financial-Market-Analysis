"""Reuse frozen JSON model inference for research; never fit or approve."""
from ..quant.core_ml.portable import research_predict


def analyze_frozen(bundle, features):
    forecast=research_predict(bundle,features)
    if forecast.get('execution_permitted') is not False:
        raise ValueError('RESEARCH_MODEL_MUST_REMAIN_UNAPPROVED')
    return {'loaded':True,'inputs_complete':True,'version':bundle['model_hash'],
        'performance_approved':False,'inference_executed':True,'forecast':forecast}
