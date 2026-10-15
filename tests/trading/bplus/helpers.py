"""All numbers, prices, approvals and events here are SYNTHETIC QA fixtures."""
from dataclasses import replace
from datetime import datetime,timedelta,timezone
from services.trading.core import Bar
from services.trading.bplus.market import Frame,Layer,PriceBridge,FRAMES
from services.trading.bplus.broker import BPlusFakeBroker
T=datetime(2026,10,16,0,0,tzinfo=timezone.utc)
H='a'*64

def registry(family='BREAKOUT',side='LONG'):
    return {'strategy_id':'fixture-'+family,'version':'qa-v2','family':family,'release_status':'APPROVED','operating_status':'NORMAL',
            'approval_scope':'SYNTHETIC_QA_ONLY','release_evidence_hash':H,'gates':{f'G{i}':'PASS' for i in range(6)},
            'approved_regimes':['TREND'],'side':side,'signal_valid':True,'metric_unit':'R_NET_OF_COSTS','horizon_minutes':15,
            'net_lcb_r':1.,'cvar_loss_r':.5,'mdd_fraction':.01,'uncertainty_r':.1,'correlation_penalty_r':.1,'churn_penalty_r':.1,
            'confirmation_policy':{'version':'RESEARCH_1','required_bars':1,'tick_buffer':1,'atr_fraction':.1,'max_wait_minutes':15}}

def inputs(now=T):
    steps={'1w':10080,'1d':1440,'1h':60,'15m':15,'10m':10,'5m':5,'1m':1}
    frames={}
    for name in FRAMES:
        n=210;bars=[]
        for i in range(n):
            end=now-timedelta(minutes=steps[name]*(n-1-i));close=29000+i*3
            bars.append(Bar(end,close-1,close+2,close-2,close,10+i))
        frames[name]=Frame(name,tuple(bars),now.isoformat(),'SYNTHETIC_QA_ONLY',H,True,True)
    layers={n:Layer(n,'SYNTHETIC_QA_V1',now.isoformat(),now.isoformat(),now.isoformat(),now.isoformat(),H,True) for n in ('macro','tactical','news')}
    bridge=PriceBridge('MNQZ26','NQZ26',now.isoformat(),29627,29628,29628,'SYNCHRONIZED_ADDITIVE_OFFSET',H,True)
    return frames,layers,bridge

def broker(tmp_path):return BPlusFakeBroker(tmp_path/'bplus.sqlite3',now=T,lease_seconds=3600)

def order(**overrides):
    return {'contract':'MNQZ26','strategy_id':'fixture-test','version':'qa-v2','side':'LONG','setup_id':'setup-A','signal_id':'signal-A',
            'entry_reference':30000.,'stop_points':10.,'target_points':20.,**overrides}

def risk(**changes):
    return {'equity':100000.,'initial_equity':100000.,'session_start_equity':100000.,'session_pnl':0.,'stop_points':10.,'target_points':20.,
            'commission_side':1.,'slippage_ticks_side':1,'margin_per_contract':2000.,'free_margin':100000.,'open_risk':0.,'pending_risk':0.,
            'portfolio_risk_fraction':.01,'risk_fraction':.001,'gap_stress_multiplier':1.5,'soft_buffer_usd':50.,'max_contracts':20,
            'account_state':'NORMAL','orders_known':True,'reconciled':True,'mode':'FAKE_PAPER','expanded_validation_passed':False,**changes}
