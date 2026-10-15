"""Execute real PG CodeNode with B+ portable selector/sizing, offline only."""
import asyncio,json,tempfile,sys,importlib.metadata
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from services.trading.bplus.policy import portable_decide
from services.trading.bplus.qa import fixture_registry

def fixtures():
    risk={'equity':100000.,'initial_equity':100000.,'session_start_equity':100000.,'session_pnl':0.,'commission_side':1.,
          'slippage_ticks_side':1,'margin_per_contract':2000.,'free_margin':100000.,'open_risk':0.,'pending_risk':0.,
          'portfolio_risk_fraction':.01,'risk_fraction':.001,'gap_stress_multiplier':1.5,'soft_buffer_usd':50.,'max_contracts':20,
          'account_state':'NORMAL','orders_known':True,'reconciled':True,'mode':'FAKE_PAPER'}
    candidate={**fixture_registry()[0],'signal_valid':True,'side':'LONG','stop_points':10.,'target_points':20.}
    base={'candidates':[candidate],'fixture':True,'regime':'TREND','weekly_urgent':True,'risk':risk,'data_blockers':[]}
    cases={'valid_multi_contract':base,'no_strategy':{**base,'candidates':[]},'stage1_blocked':{**base,'data_blockers':['STAGE1_BLOCKED']},
           'conflicting_short':{**base,'candidates':[candidate,{**candidate,'strategy_id':'QA_SHORT','side':'SHORT','net_lcb_r':.8}]},
           'negative_edge':{**base,'candidates':[{**candidate,'net_lcb_r':-.1}]},
           'unapproved':{**base,'candidates':[{**candidate,'release_status':'RESEARCH'}]}}
    for name,delta in {'unknown_order':{'orders_known':False},'soft_pause':{'account_state':'SOFT_PAUSE'},'hard_lock':{'account_state':'HARD_LOCKOUT'},'margin_zero':{'free_margin':0.},'expanded_unapproved':{'risk_fraction':.005},'zero_risk':{'risk_fraction':0.}}.items():
        cases[name]={**base,'risk':{**risk,**delta}}
    return cases

def workflow(data):
    code=(ROOT/'services/trading/bplus/policy.py').read_text()+"\ndef execute(data,params,context):\n    return portable_decide(data)\n"
    return {'id':'bplus-policy-v2-offline','version':'2.0.0','name':'BPlus v2 offline selector and sizing',
            'nodes':[{'id':'start','type':'StartNode'},{'id':'policy','type':'CodeNode','code':code,'data':data}],
            'edges':[{'from':'start','to':'policy'}],'credentials':[]}

async def main():
    from programgarden import WorkflowExecutor
    executor=WorkflowExecutor(allow_code_node=True);results=[]
    for name,data in fixtures().items():
        spec=workflow(data);valid=executor.validate(spec)
        if not valid.is_valid:raise RuntimeError(valid.model_dump_json())
        with tempfile.TemporaryDirectory(prefix='bplus-native-pg-') as folder:
            job=await executor.execute(spec,context_params={'dry_run':True,'max_cycles':1},storage_dir=folder)
            await asyncio.wait_for(job._task,timeout=30)
            node=job.get_state()['nodes']['policy'];actual=node['outputs'].get('result');expected=portable_decide(data)
            assert node['state']=='completed' and actual==expected,(name,node,expected)
            assert actual['execution_permitted'] is False
            results.append({'case':name,'passed':True,'quantity':actual['quantity'],'side':actual['side']})
    report={'scope':'SYNTHETIC_PG_NATIVE_POLICY_PARITY_NOT_HOSTED_EXECUTION','passed':True,'cases':results,
            'library_versions':{n:importlib.metadata.version(n) for n in ('programgarden','programgarden-core','programgarden-finance')},
            'hosted_import_verified':False,'full_ml_model_ported':False,'broker_nodes':0,'external_mutations':0,
            'requires_independent_fenced_python_fake_coordinator':True,'execution_permitted':False}
    folder=ROOT/'docs/competition2026/bplus_programgarden';folder.mkdir(exist_ok=True)
    (folder/'parity_report.json').write_text(json.dumps(report,indent=2)+'\n')
    (folder/'workflow.json').write_text(json.dumps(workflow(fixtures()['stage1_blocked']),indent=2)+'\n')
    print(json.dumps(report,indent=2))
if __name__=='__main__':asyncio.run(main())
