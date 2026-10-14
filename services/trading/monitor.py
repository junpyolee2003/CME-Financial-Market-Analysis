"""Read-only telemetry and a one-way halt. No trading activation endpoint."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
from .controls import broker_mutation_blockers

def state_dir():
    return Path(os.environ.get('MNQ_PAPER_STATE_DIR','data/runtime/competition2026'))

def status_payload():
    root=state_dir()
    now=datetime.now(timezone.utc)
    base={'mode':'DEVELOPMENT_ONLY','broker_mutations_enabled':False,'paper_runtime_connected':False,
          'status':'NOT_STARTED','blockers':list(broker_mutation_blockers(now)),
          'orders':[],'working_orders':[],'position':None,'events':[],'equity_curve':[],
          'research_status':'NOT_VALIDATED','approved_strategies':[],
          'macro_context':{'status':'RESEARCH_ONLY','regime_label':None,'event_gate_status':'UNKNOWN'},
          'programgarden_status':'OFFLINE_PORT_ONLY','active_strategy':None,'research_candidates':[]}
    report_path=root/'research'/'synthetic_qa_report.json'
    if report_path.is_file():
        try:
            report=json.loads(report_path.read_text())
            base['research_candidates']=[{k:c.get(k) for k in ('candidate','revision','validation_net_pnl_usd','validation_trade_count','validation_gate_passed','research_only','approved_release')} for c in report.get('candidates',[])[:100]]
        except (ValueError,OSError): pass
    database=root/'paper.sqlite3'
    if not database.exists(): return base
    # URI read-only mode: monitoring does not create or initialize broker state.
    try:
        with sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True) as db:
            state={k:json.loads(v) for k,v in db.execute('SELECT key,value FROM paper_state')}
            orders=[{**json.loads(p),'status':s} for p,s in db.execute('SELECT payload,status FROM paper_orders ORDER BY rowid DESC LIMIT 100')]
            curve=[json.loads(p) for p, in db.execute('SELECT payload FROM paper_equity ORDER BY at_utc DESC LIMIT 1000')][::-1]
            events=[{'seq':seq,'at_utc':at,'kind':kind,**json.loads(p)} for seq,at,kind,p in db.execute('SELECT seq,at_utc,kind,payload FROM paper_events ORDER BY seq DESC LIMIT 100')]
        try:
            heartbeat=json.loads((root/'status.json').read_text()).get('heartbeat_at_utc')
            age=(now-datetime.fromisoformat(heartbeat)).total_seconds() if heartbeat else None
            base['paper_runtime_connected']=age is not None and 0<=age<30
        except (ValueError,OSError): pass
        last=state['last_bar']
        age=(now-datetime.fromisoformat(last)).total_seconds() if last else None
        latest=curve[-1] if curve else {'equity_usd':state['cash'],'unrealized_pnl_usd':0}
        decision=state.get('last_decision')
        base.update(mode='FAKE_PAPER',status='HALTED' if state['halted'] else 'REPLAY_OR_WAITING',
                    last_bar_at_utc=last,last_bar_age_seconds=age,
                    state=state,position=state['position'],orders=orders,events=events,equity_curve=curve,
                    working_orders=[o for o in orders if o['status'] in ('ACKNOWLEDGED','UNKNOWN')],
                    equity_usd=latest['equity_usd'],unrealized_pnl_usd=latest['unrealized_pnl_usd'],
                    return_fraction=latest['equity_usd']/state['starting_equity']-1,mdd_fraction=state['mdd'],
                    decision=decision,halt_reason=state['halt_reason'])
        if decision: base['macro_context']=decision['macro_context']
    except (sqlite3.Error,ValueError,KeyError):
        base.update(status='STATE_ERROR',blockers=base['blockers']+['STATE_READ_FAILED'])
    return base

def halt_paper():
    root=state_dir()
    if not (root/'paper.sqlite3').exists():
        return {'halted':False,'reason':'PAPER_NOT_STARTED','broker_mutations_enabled':False}
    from .paper import FakeBroker
    FakeBroker(root/'paper.sqlite3').halt()
    return {'halted':True,'broker_mutations_enabled':False}
