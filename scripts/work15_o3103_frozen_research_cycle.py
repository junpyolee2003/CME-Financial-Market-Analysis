"""Scheduled read-only frozen P/PN research on LS o3103 prices.

One subprocess each; no OVC gate, no API calls, no posts, no orders.
"""
import argparse,json,subprocess,sys
def launch(module,assets,timeout):
 cmd=[sys.executable,'-m',module,'--assets',assets]
 try:
  p=subprocess.run(cmd,capture_output=True,text=True,timeout=timeout,check=False)
  try:data=json.loads(p.stdout)
  except ValueError:data={'status':'BLOCKED','reason':'INVALID_MODEL_OUTPUT_JSON'}
  return {'module':module.rsplit('.',1)[-1],'exit_code':p.returncode,
   'status':data.get('status'),'reason':data.get('reason'),
   'decision_at_utc':data.get('decision_at_utc'),
   'trailing_complete_m15':data.get('trailing_complete_m15'),
   'case_id':data.get('case_id'),
   'model_inference_executed':data.get('model_inference_executed') is True,
   'raw_model_values':data.get('raw_model_values') if data.get('model_inference_executed') else None,
   'research_signal':data.get('research_signal') if data.get('model_inference_executed') else None}
 except subprocess.TimeoutExpired:return {'module':module.rsplit('.',1)[-1],
  'status':'BLOCKED','reason':'RESEARCH_PROCESS_TIMEOUT','model_inference_executed':False}
def main():
 p=argparse.ArgumentParser()
 p.add_argument('--assets',required=True)
 p.add_argument('--timeout',type=int,default=180)
 a=p.parse_args()
 if not 10<=a.timeout<=600:raise SystemExit('INVALID_TIMEOUT')
 result=[launch(m,a.assets,a.timeout) for m in
   ('scripts.work15_o3103_frozen_p_research','scripts.work15_real_pn_frozen_research')]
 macro={'status':'BLOCKED','reason':'MACRO_RESEARCH_READ_FAILED'}
 try:
  from scripts.work15_multimodal_research_readiness import report
  m=report('data/update_cache/alfred/_work15_research_macro_snapshots.jsonl',next((v['decision_at_utc'] for v in result if v.get('decision_at_utc')),None))
  macro={'status':m['status'],'series_available':m.get('series_available',0),
    'series_with_observed_state_changes':m.get('series_with_observed_state_changes',0),
    'macro_on_no_update':m.get('macro_on_no_update'),
    'macro_change_features_known':m.get('macro_change_features_known',0),
    'model_input_eligible':False,'pm_pmn_inference_executed':False}
 except (OSError,ValueError,KeyError,TypeError):pass
 from scripts.work15_o3103_research_decision_status import summarize
 readiness=summarize(result,macro)
 print(json.dumps({'event':'WORK15_O3103_P_PN_RESEARCH_CYCLE',
  'price_source':'LS_DEMO_O3103_ONLY','ovc_agreement_required':False,
  'execution_permitted':False,'work15_entry_deploy_lock':True,
  'orders_submitted':False,'operational_journal_modified':False,'models':result,'macro_receipt_research':macro,'decision_readiness':readiness},ensure_ascii=False),flush=True)
if __name__=='__main__':main()
