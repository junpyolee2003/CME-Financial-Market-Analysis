"""Work15 research-to-ProgramGarden *non-executable* adapter.

Reads a four-family research snapshot and emits a HOLD-only consumer payload.
This is not a deployment tool, broker command, or order candidate.
"""
import argparse,json,sys
from services.trading.bplus.work15.signal_contract import hold_signal

FAMILIES=('P','PN','PM','PMN')

def handoff(snapshot,contract='MNQZ26'):
 if snapshot.get('event')!='WORK15_FOUR_FAMILY_READ_ONLY_RESEARCH':
  raise ValueError('RESEARCH_EVENT_REQUIRED')
 if snapshot.get('price_source')!='LS_DEMO_O3103_ONLY':
  raise ValueError('OFFICIAL_O3103_PRICE_REQUIRED')
 if snapshot.get('execution_permitted') is not False or snapshot.get('work15_entry_deploy_lock') is not True:
  raise ValueError('RESEARCH_EXECUTION_LOCK_REQUIRED')
 compared=snapshot.get('four_family_experimental_comparison',{})
 aligned=snapshot.get('four_family_experimental_comparison_aligned') is True
 ready=aligned and all(compared.get(f,{}).get('status')=='EXPERIMENTAL_OUTPUT' for f in FAMILIES)
 return {'event':'WORK15_PROGRAMGARDEN_RESEARCH_HANDOFF',
  'interface':'work15.pg.research-hold.v1','contract':contract,
  'price_source':'LS_DEMO_O3103_ONLY',
  'analysis_complete':ready,
  'research_consensus_direction':snapshot.get('four_family_research_consensus','HOLD'),
  'strategy_direction':snapshot.get('four_family_research_consensus','HOLD'),
  'strategy_side':{'LONG':'BUY','SHORT':'SELL','HOLD':'HOLD'}[
      snapshot.get('four_family_research_consensus','HOLD')],
  'strategy_input_source':'FOUR_FAMILY_MAJORITY',
  'strategy_input_executable':False,
  'comparison':{f:{'case_id':compared.get(f,{}).get('case_id'),
     'research_long_minus_short_R':compared.get(f,{}).get('raw_long_minus_short_R'),
     'research_direction':compared.get(f,{}).get('research_direction','HOLD'),
     'unobserved_technical_features':compared.get(f,{}).get('unobserved_technical_features',[])}
     for f in FAMILIES},
  'analysis_timestamp_utc':next(iter({v.get('decision_at_utc') for v in compared.values()}),None) if ready else None,
  'source_provenance':'EARLY_IMPUTED_RESEARCH_AND_NON_PIT_MACRO_PROXIES',
  'pg_signal':hold_signal(contract),
  'operational_admission_status':'DENIED_EXPERIMENTAL_INPUTS',
  'broker_command_id':None,'order_intent_created':False,
  'execution_permitted':False,'orders_submitted':False,
  'deploy_lock_required':True}

if __name__=='__main__':
 p=argparse.ArgumentParser()
 p.add_argument('--snapshot',help='Four-family research JSON file; default stdin')
 p.add_argument('--contract',default='MNQZ26')
 a=p.parse_args()
 with open(a.snapshot,encoding='utf-8') if a.snapshot else sys.stdin as f:
  snapshot=json.load(f)
 print(json.dumps(handoff(snapshot,a.contract),indent=2,ensure_ascii=False))
