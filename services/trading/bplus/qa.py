"""Deterministic synthetic engineering QA. Never a real-data performance report."""
from dataclasses import replace
from datetime import datetime,timedelta,timezone
from pathlib import Path
import argparse,tempfile,json,hashlib
from .market import Frame,Layer,PriceBridge,FRAMES
from .broker import BPlusFakeBroker
from .engine import BPlusEngine
from .validation import content_hash,gates,performance
from .study import research_plan
from ..core import Bar

T=datetime(2026,10,16,0,0,tzinfo=timezone.utc)

def fixture_inputs(now=T):
    frames={};hash_value=content_hash({'fixture':'SYNTHETIC_BPLUS_V2'})
    for key,minutes in {'1w':10080,'1d':1440,'1h':60,'15m':15,'10m':10,'5m':5,'1m':1}.items():
        bars=tuple(Bar(now-timedelta(minutes=minutes*(209-i)),29000+i*3-1,29000+i*3+2,29000+i*3-2,29000+i*3,10+i) for i in range(210))
        frames[key]=Frame(key,bars,now.isoformat(),'SYNTHETIC_QA_ONLY',hash_value,True,True)
    layers={n:Layer(n,'SYNTHETIC_QA_V1',now.isoformat(),now.isoformat(),now.isoformat(),now.isoformat(),hash_value,True) for n in ('macro','tactical','news')}
    bridge=PriceBridge('MNQZ26','NQZ26',now.isoformat(),29627.,29628.,29628.,'SYNCHRONIZED_ADDITIVE_OFFSET',hash_value,True)
    return frames,layers,bridge

def fixture_registry():
    return [{'strategy_id':'SYNTHETIC_BREAKOUT','version':'QA_2','family':'BREAKOUT','release_status':'APPROVED',
             'operating_status':'NORMAL','approval_scope':'SYNTHETIC_QA_ONLY','release_evidence_hash':'a'*64,
             'gates':{f'G{i}':'PASS' for i in range(6)},'approved_regimes':['TREND'],'metric_unit':'R_NET_OF_COSTS',
             'horizon_minutes':15,'net_lcb_r':1.,'cvar_loss_r':.5,'mdd_fraction':.01,'uncertainty_r':.1,
             'correlation_penalty_r':.1,'churn_penalty_r':.1,
             'confirmation_policy':{'version':'UNAPPROVED_RESEARCH_1','required_bars':1,'tick_buffer':1,'atr_fraction':.1,'max_wait_minutes':15}}]

def run_qa():
    with tempfile.TemporaryDirectory(prefix='bplus-offline-') as folder:
        broker=BPlusFakeBroker(Path(folder)/'bplus.sqlite3',now=T,lease_seconds=3600)
        engine=BPlusEngine(broker,fixture_registry(),fixture=True,risk_fraction=.001)
        frames,layers,bridge=fixture_inputs()
        decision=engine.cycle(T,frames,layers,bridge,regime='TREND')
        quantity=decision['quantity'];assert quantity>1
        broker.on_bar(Bar(T+timedelta(minutes=5),bridge.mnq_price,bridge.mnq_price+2,bridge.mnq_price-1,bridge.mnq_price+1),fill_limit=1)
        partial=broker.snapshot();assert partial['position']['quantity']==1
        # Shock/reversion analysis alone has no exit effect.
        held=engine.cycle(T+timedelta(minutes=5),*fixture_inputs(T+timedelta(minutes=5)),regime='TREND',event_reaction='REVERSION')
        assert broker.snapshot()['position'] is not None
        broker.on_tick(bridge.mnq_price-100,T+timedelta(minutes=6))
        final=broker.snapshot();assert final['position'] is None and final['cplus_required_after']
        fresh=engine.cycle(T+timedelta(minutes=10),*fixture_inputs(T+timedelta(minutes=10)),regime='TREND')
        assert broker.snapshot()['position'] is None
        no_strategy=BPlusEngine.__name__
        transcript={'initial':decision,'partial_quantity':partial['position']['quantity'],'held_side':held['side'],
                    'closed':[{k:e.get(k) for k in ('kind','quantity','reason','net_pnl_usd')} for e in final['events'] if e['kind']=='POSITION_CLOSED'],
                    'cplus_components':fresh['cplus']['evaluated_components'],'fresh_decision':fresh['side']}
    return {'scope':'SYNTHETIC_ENGINEERING_QA_NOT_PROFITABILITY','schema_version':'2.0.0','passed':True,
            'transcript_hash':content_hash(transcript),'transcript':transcript,
            'research_gate_with_actual_stage1_block':gates({}),'real_approved_strategy_count':0,
            'external_broker_mutations':0,'execution_permitted':False,
            'preregistered_study_contract':research_plan(3000,dataset_hash='a'*64,parameters={'scope':'UNAPPROVED_RESEARCH'})}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True);args=parser.parse_args()
    a,b=run_qa(),run_qa();assert a==b
    result={**a,'two_run_reproducibility':'PASS','output_sha256_without_self':content_hash(a)}
    p=Path(args.output);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k not in ('transcript','preregistered_study_contract')},indent=2))

if __name__=='__main__':main()
