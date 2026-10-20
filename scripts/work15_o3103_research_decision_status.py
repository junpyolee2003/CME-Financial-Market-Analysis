"""Non-executable multimodal research decision readiness; never manufacture signals."""
def summarize(models,macro):
 ready=[m for m in models if m.get('model_inference_executed') is True]
 times={m.get('decision_at_utc') for m in ready}
 if not ready:
  status='WAITING_FOR_FROZEN_MODEL_INFERENCE';reason='NO_ACTUAL_MODEL_OUTPUT'
 elif len(times)!=1:
  status='BLOCKED';reason='MODEL_DECISION_TIMESTAMPS_DIFFER'
 else:
  status='FROZEN_P_PN_PREDICTIONS_AVAILABLE';reason='RESEARCH_PREDICTIONS_NOT_AN_EXECUTION_SIGNAL'
 return {'status':status,'reason':reason,
  'decision_at_utc':next(iter(times)) if len(times)==1 else None,
  'model_predictions_ready':len(ready),'model_predictions_total':len(models),
  'macro_series_available':macro.get('series_available',0),
  'pm_pmn_ready':False,'decision':'NO_ORDER',
  'execution_permitted':False,'order_intent_created':False}
