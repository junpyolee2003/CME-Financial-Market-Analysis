"""Single read-only research snapshot of P, PN, PM and PMN frozen models.

Never creates an order, trading intent, ProgramGarden post, or broker action.
Experimental outputs remain segregated from validated model predictions.
"""
import argparse,json,subprocess,sys
from scripts.work15_o3103_frozen_research_cycle import launch

def pm_pmn(assets,timeout):
 cmd=[sys.executable,'-m','scripts.work15_o3103_pm_pmn_proxy_experiment',
      '--assets',assets,'--early-native-missing-research']
 try:
  proc=subprocess.run(cmd,capture_output=True,text=True,timeout=timeout,check=False)
  data=json.loads(proc.stdout)
  out={}
  for family in ('P','PN','PM','PMN'):
   v=data.get('family_results',{}).get(family,{})
   executed=v.get('model_inference_executed') is True
   out[family]={
    'status':v.get('status','BLOCKED'),
    'case_id':v.get('case_id'),
    'decision_at_utc':data.get('decision_at_utc') if executed else None,
    'model_inference_executed':executed,
    'experimental':True,
    'raw_model_values':v.get('raw_model_values') if executed else None,
    'unobserved_technical_features':v.get('unobserved_technical_features',[]),
    'reason':v.get('reason'),'examples':v.get('examples',[])[:1],
    'input_macros_trained_semantics_matched':False,
    'eligible_for_order':False}
  return out,{'status':data.get('status'),
    'extra_macro_finite_columns':data.get('extra_macro_research',{}).get('finite_columns'),
    'trailing_complete_m15':data.get('trailing_complete_m15'),
    'exit_code':proc.returncode,
    'model_input_eligible_for_operation':False}
 except (ValueError,KeyError,TypeError,subprocess.TimeoutExpired) as e:
  return {k:{'status':'BLOCKED','reason':type(e).__name__,
   'model_inference_executed':False,'experimental':True,'eligible_for_order':False}
   for k in ('P','PN','PM','PMN')},{'status':'BLOCKED','reason':type(e).__name__}

def run(assets,timeout):
 p=launch('scripts.work15_o3103_frozen_p_research',assets,timeout)
 pn=launch('scripts.work15_real_pn_frozen_research',assets,timeout)
 macro,details=pm_pmn(assets,timeout)
 results={}
 for family,item in [('P',p),('PN',pn)]:
  results[family]={
   'status':item.get('status'),'reason':item.get('reason'),
   'case_id':item.get('case_id'),'decision_at_utc':item.get('decision_at_utc'),
   'model_inference_executed':item.get('model_inference_executed') is True,
   'raw_model_values':item.get('raw_model_values'),
   'research_signal':item.get('research_signal'),
   'experimental':False,'eligible_for_order':False}
 # Keep strict P/PN outputs authoritative; early research predictions are
 # separately displayed and never replace blocked operational candidates.
 early_research={'P':macro['P'],'PN':macro['PN']}
 results.update({k:macro[k] for k in ('PM','PMN')})
 observed={v['decision_at_utc'] for v in results.values() if v.get('model_inference_executed')}
 all_same=len(observed)<=1
 return {
  'event':'WORK15_FOUR_FAMILY_READ_ONLY_RESEARCH',
  'price_source':'LS_DEMO_O3103_ONLY',
  'families':results,'family_count':4,
  'early_price_research_only':early_research,
  'early_executed_families':[k for k,v in early_research.items() if v.get('model_inference_executed')],
  'executed_families':[k for k,v in results.items() if v.get('model_inference_executed')],
  'blocked_families':[k for k,v in results.items() if not v.get('model_inference_executed')],
  'aligned_executed_decision_times':all_same,
  'experimental_macro_details':details,
  'decision':'NO_ORDER',
  'execution_permitted':False,'work15_entry_deploy_lock':True,
  'order_intent_created':False,'orders_submitted':False,
  'operational_journal_modified':False,
  'research_only':True}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--assets',required=True)
 p.add_argument('--timeout',type=int,default=180);a=p.parse_args()
 if not 10<=a.timeout<=600:raise SystemExit('INVALID_TIMEOUT')
 print(json.dumps(run(a.assets,a.timeout),ensure_ascii=False,indent=2))
