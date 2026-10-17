"""Explicitly synthetic integrated runtime fixtures, isolated from real studies."""
from datetime import datetime,timedelta,timezone
from pathlib import Path
import json
from dataclasses import replace
from .contracts import envelope
from .runtime import W1Runtime
from ..market import Frame,Layer,PriceBridge,FRAMES
from ..validation import content_hash
from ...core import Bar

T=datetime(2026,10,17,0,0,tzinfo=timezone.utc)
H='a'*64

def qa_registry(required_bars=1):
    """Not a promotion API: returned evidence is visibly fictitious QA ONLY."""
    return {'strategy_id':'W1-SYNTHETIC-BREAKOUT','version':'SYNTHETIC-QA-v1','family':'BREAKOUT',
        'release_status':'APPROVED','operating_status':'NORMAL','approval_scope':'SYNTHETIC_QA_ONLY',
        'release_evidence_hash':H,'gates':{f'G{i}':'PASS' for i in range(6)},'approved_regimes':['TREND'],
        'side':'LONG','signal_valid':True,'metric_unit':'R_NET_OF_COSTS','horizon_minutes':15,
        'net_lcb_r':1.,'cvar_loss_r':.5,'mdd_fraction':.01,'uncertainty_r':.1,'correlation_penalty_r':.1,'churn_penalty_r':.1,
        'confirmation_policy':{'version':'SYNTHETIC_QA','required_bars':required_bars,'tick_buffer':1,'atr_fraction':.1,'max_wait_minutes':15}}

def qa_inputs(now=T):
    steps={'1w':10080,'1d':1440,'1h':60,'15m':15,'10m':10,'5m':5,'1m':1};frames={}
    for name in FRAMES:
        bars=tuple(Bar(now-timedelta(minutes=steps[name]*(209-i)),29000+i*3-1,29000+i*3+2,29000+i*3-2,29000+i*3,10+i) for i in range(210))
        frames[name]=Frame(name,bars,now.isoformat(),'SYNTHETIC_QA_ONLY',H,True,True)
    layers={n:Layer(n,'SYNTHETIC_QA',now.isoformat(),now.isoformat(),now.isoformat(),now.isoformat(),H,True) for n in ('macro','tactical','news')}
    bridge=PriceBridge('MNQZ26','NQZ26',now.isoformat(),29627,29628,29628,'SYNCHRONIZED_ADDITIVE_OFFSET',H,True)
    return frames,layers,bridge

def qa_event(now=T,*,kind='BAR',interval=5,price=29628.,identity=None,role='SYNTHETIC_QA',**kw):
    p={'kind':kind}
    if kind=='BAR':p.update(interval_minutes=interval,bar_close_time_utc=now.isoformat(),completed=True,
                           open=price,high=price+2,low=price-1,close=price+1,volume=10)
    elif kind=='TICK':p['price']=price
    p.update(kw)
    return envelope('MarketEvent',p,role=role,contract='MNQZ26',decision_time_utc=now.isoformat(),source_id='EXPLICIT_SYNTHETIC_QA',source_hash=H,
                    available_at_utc=now.isoformat(),received_at_utc=now.isoformat(),identity=identity or now.isoformat()+kind)

def run_qa(out):
    """Execute actual B+ coordinator and FakeBroker in a dedicated QA DB."""
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    path=out/'SYNTHETIC_QA.sqlite3'
    if path.exists():raise ValueError('QA_NEW_OUTPUT_DIRECTORY_REQUIRED')
    r=W1Runtime(path,role='SYNTHETIC_QA',owner='W1-QA',now=T,registry=[qa_registry()],lease_seconds=3600)
    frames,layers,bridge=qa_inputs();records=[]
    first=r.process(qa_event(),frames=frames,layers=layers,bridge=bridge)
    assert first['decision']['quantity']>1 and first['decision']['fake_order_status']=='ACKNOWLEDGED'
    records.append({'case':'confirmed_breakout_integer_multicontract','pass':True,'quantity':first['decision']['quantity']})
    t=T+timedelta(minutes=5)
    r.process(qa_event(t),frames=qa_inputs(t)[0],layers=qa_inputs(t)[1],bridge=qa_inputs(t)[2],fill_limit=1)
    snap=r.broker.snapshot();assert snap['position']['quantity']==1
    records.append({'case':'next_five_minute_partial_fill','pass':True,'quantity':1})
    stop=snap['position']['lots'][0]['stop_price']
    # A malformed model is intentionally supplied while the hard exit is hit.
    result=r.process(qa_event(t+timedelta(seconds=1),kind='TICK',price=stop-2),forecast={'broken':'synthetic'})
    assert r.broker.snapshot()['position'] is None and result['risk_decision']['payload']['blockers']
    records.append({'case':'malformed_model_cannot_delay_hard_stop','pass':True})
    assert r.broker.snapshot()['cplus_required_after']
    records.append({'case':'all_exits_require_persisted_cplus','pass':True})
    duplicate=r.process(qa_event(t+timedelta(seconds=1),kind='TICK',price=stop-2),forecast={'broken':'synthetic'})
    assert duplicate==result
    records.append({'case':'duplicate_event_exact_persisted_result_no_retry','pass':True})
    snap=r.broker.snapshot()
    assert snap['account_risk']['initial_equity']==100000 and snap['reconciled']
    records.append({'case':'immutable_e0_fill_reconciliation_after_exit','pass':True})
    report={'scope':'SYNTHETIC_QA_ONLY','schema_version':'w1.runtime.qa.v1','cases':records,'case_count':len(records),
            'actual_market_observations':0,'actual_strategy_approvals':0,'external_requests':0,'execution_permitted':False,
            'fills':snap['fills'],'event_count':len(snap['events']),'lease_scope':'SHARED_SQLITE_ONLY_NOT_DISTRIBUTED'}
    report['report_hash']=content_hash(report)
    (out/'runtime_qa.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    return report
