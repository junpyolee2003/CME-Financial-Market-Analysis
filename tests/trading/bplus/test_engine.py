from dataclasses import replace,asdict
from datetime import timedelta
import json,sqlite3
from pathlib import Path
import pytest
from services.trading.core import Bar,RiskPolicy,Signal
from services.trading.bplus.policy import select_candidate,size_contracts,portable_decide,RISK_FRACTIONS
from services.trading.bplus.market import Layer,data_blockers
from services.trading.bplus.signals import observe,ConfirmationPolicy
from services.trading.bplus.events import EventScenario,classify_reaction
from services.trading.bplus.weekly import WeeklyRule,governor
from services.trading.bplus.risk import AccountRisk
from services.trading.bplus.validation import gates,Release,HoldoutLedger,performance,content_hash
from services.trading.bplus.engine import BPlusEngine
from services.trading.bplus.broker import BPlusFakeBroker
from services.trading.bplus.technical import features
from services.trading.bplus.schema import validate,migration_summary
from services.trading.portable import validate_decision
from .helpers import T,H,inputs,broker,order,registry,risk

@pytest.mark.parametrize('n',(1,2,3))
def test_frozen_1_2_3_confirmation(n):
    state=None;p=ConfirmationPolicy('research',n)
    for i in range(n):
        t=T+timedelta(minutes=i*5);bar=Bar(t,101,103,100,102)
        state=observe(state,bar,100,'LONG',2,p,'setup',available_at_utc=t.isoformat(),decision_time_utc=t)
    assert state['status']=='CONFIRMED' and state['count']==n
    assert observe(state,bar,100,'LONG',2,p,'setup',available_at_utc=t.isoformat(),decision_time_utc=t)==state
    with pytest.raises(ValueError,match='FROZEN'):observe(state,bar,100,'LONG',2,ConfirmationPolicy('changed',1),'setup',available_at_utc=t.isoformat(),decision_time_utc=t)


def test_touch_then_cross_and_invalidation_and_gap():
    p=ConfirmationPolicy('research',3);bar=Bar(T,100,101,99,100)
    watch=observe(None,bar,100,'LONG',2,p,'setup',available_at_utc=T.isoformat(),decision_time_utc=T)
    assert watch['status']=='WATCH'
    t=T+timedelta(minutes=5);cross=Bar(t,101,103,100,102)
    s=observe(watch,cross,100,'LONG',2,p,'setup',available_at_utc=t.isoformat(),decision_time_utc=t)
    assert s['count']==1
    t+=timedelta(minutes=5)
    invalid=observe(s,replace(bar,close_time=t),100,'LONG',2,p,'setup',available_at_utc=t.isoformat(),decision_time_utc=t)
    assert invalid['status']=='INVALIDATED'
    t+=timedelta(minutes=5)
    assert observe(s,replace(cross,close_time=t),100,'LONG',2,p,'setup',available_at_utc=t.isoformat(),decision_time_utc=t)['reason']=='GAP_OR_TIMEOUT'


def test_market_pit_bridge_contract_source():
    f,l,b=inputs();assert not data_blockers(f,l,b,T,False,True)
    assert 'STAGE1_BLOCKED' in data_blockers(f,l,b,T,False,False)
    assert replace(b,nq_active_contract='NQH27').blockers(T)==['CONTRACT_MONTH_MISMATCH']
    assert replace(b,verified=False).blockers(T)==['PRICE_BRIDGE_UNVERIFIED']
    assert b.to_mnq(100,T)==101
    assert replace(b,mnq_price=None).blockers(T)==['PRICE_BRIDGE_NONFINITE']
    assert replace(b,mnq_price=30000.13).blockers(T)==['ACTUAL_CONTRACT_OFF_TICK']
    future=replace(l['news'],received_at_utc=(T+timedelta(seconds=1)).isoformat())
    assert future.blockers(T,600)
    with pytest.raises(ValueError):replace(b,verified=False).to_mnq(100,T)


def test_daily200_and_causal_pivots():
    f,_,_=inputs();a=features(f['1d'].bars)
    assert a['ma200_available'] and a['score_is_probability'] is False
    assert features(f['1d'].bars[:50])['ma']['200'] is None
    for trend in a['causal_trendlines'].values():assert trend['confirmed_at_utc']<=a['as_of']


def test_conflict_does_not_force_no_trade_or_duplicate_risk():
    a=registry();b={**registry('MEAN_REVERSION','SHORT'),'net_lcb_r':.8}
    result=select_candidate([a,b], 'TREND',fixture=True,urgent=True)
    assert result['selected']['side']=='LONG' and result['conflict_present']
    assert result['eligible_count']==2 and result['weekly_evaluation_priority']=='ELEVATED'
    assert not select_candidate([a,b],'TREND')['selected']
    assert not select_candidate([{**a,'net_lcb_r':-1}],'TREND',fixture=True)['selected']
    assert not select_candidate([{**a,'operating_status':'PAUSED'}],'TREND',fixture=True)['selected']

@pytest.mark.parametrize('fraction',RISK_FRACTIONS)
def test_research_fractions_integer_risk(fraction):
    result=size_contracts(risk(risk_fraction=fraction,expanded_validation_passed=fraction>.0025))
    assert type(result['quantity']) is int
    assert result['total_stressed_loss_usd']<=100000*fraction
    assert result['execution_permitted'] is False
    if fraction==0:assert result['quantity']==0

@pytest.mark.parametrize('changes',[{'orders_known':False},{'reconciled':False},{'mode':'COMPETITION_DEMO'},
 {'risk_fraction':.005},{'equity':90000.},{'account_state':'HARD_LOCKOUT'},{'free_margin':0.},{'pending_risk':1000.},{'stop_points':float('nan')}])
def test_sizing_cannot_bypass_hard_conditions(changes):assert size_contracts(risk(**changes))['quantity']==0


def test_cost_margin_soft_headroom_and_v1_unchanged():
    a=size_contracts(risk());b=size_contracts(risk(commission_side=10))
    assert b['quantity']<a['quantity'];assert size_contracts(risk(free_margin=4000))['quantity']==2
    assert size_contracts(risk(account_state='REDUCED'))['risk_fraction_applied']==.0005
    with pytest.raises(ValueError):RiskPolicy(max_contracts=2)


def test_e0_soft_hard_hysteresis_and_no_reset():
    r=AccountRisk(100000);assert r.mark(94000)=='SOFT_PAUSE'
    assert r.mark(97000)=='SOFT_PAUSE'
    assert not r.conditional_resume({'scope':'FAKE_PAPER'})
    proof={k:True for k in ('policy_reviewed','reconciled','cooldown_elapsed','full_cplus_after_pause','independent_new_signal','limited_budget')}
    proof.update(scope='FAKE_PAPER',pause_generation=r.pause_generation,evidence_hash=H)
    assert r.conditional_resume(proof) and r.state=='REDUCED'
    assert r.mark(90000)=='HARD_LOCKOUT'
    r.mark(120000);assert not r.conditional_resume(proof) and r.state=='HARD_LOCKOUT'
    with pytest.raises(AttributeError):r.initial_equity=120000


def test_consecutive_stops_reduce_then_pause():
    r=AccountRisk(100000)
    r.closed('STOP');assert r.mark(99900)=='NORMAL'
    r.closed('STOP');assert r.mark(99800)=='REDUCED'
    r.closed('STOP');assert r.mark(99700)=='PAUSED'


def test_event_actual_future_correction_and_reversion_not_exit():
    event=EventScenario('CPI','v1','CPI',(T-timedelta(days=1)).isoformat(),T.isoformat(),'https://example.test',H,
                        published_at_utc=T.isoformat(),received_at_utc=(T+timedelta(seconds=2)).isoformat(),actual_value=123.)
    assert event.snapshot(T)['actual_value'] is None
    assert event.snapshot(T+timedelta(seconds=3))['actual_value']==123
    assert classify_reaction(10,2,1,False)=='REVERSION'
    assert classify_reaction(10,8,2,True)=='CONFIRMED_SHIFT'
    assert event.snapshot(T)['future_scenario_is_backtest'] is False


def test_weekly_unknown_orders_not_counted_and_partial_dedup():
    fills=[{'execution_id':'f1','order_id':'o1','trade_id':'t1','kind':'ENTRY','at_utc':T.isoformat(),'quantity':1,'confirmed':True},
           {'execution_id':'f2','order_id':'o1','trade_id':'t1','kind':'ENTRY','at_utc':T.isoformat(),'quantity':2,'confirmed':True}]
    a=governor(fills+[fills[0]],T)
    assert a['weekly_qualified_trade_count'] is None and a['rule_status']=='RULE_UNVERIFIED' and a['observed_entry_orders']==1
    rule=WeeklyRule('QA_ONLY',True,'https://example.test',H,'America/Chicago',0,17,'ENTRY_ORDER_FIRST_FILL','SYNTHETIC_QA_ONLY')
    assert governor(fills,T,rule)['weekly_qualified_trade_count']==1
    assert governor([{**f,'confirmed':False} for f in fills],T,rule)['weekly_qualified_trade_count']==0
    assert governor(fills,T+timedelta(days=7),rule)['weekly_qualified_trade_count']==0
    with pytest.raises(ValueError):governor(fills+[{**fills[0],'quantity':999}],T,rule)


def test_registry_no_automatic_promotion_and_lifecycle(tmp_path):
    assert gates({})['gates']['G0']=='BLOCKED'
    r=Release('a','v1','TREND')
    with pytest.raises(ValueError):r.reviewed({},reviewer_attestation=H)
    r=replace(r,release_status='APPROVED')
    assert r.degraded(metric_breach=True).operating_status=='REDUCED'
    r=r.degraded(metric_breach=True).degraded(metric_breach=True).degraded(metric_breach=True)
    assert r.operating_status=='RETIRED'
    with pytest.raises(ValueError):r.recover(H)
    assert replace(r,operating_status='NORMAL').degraded(structural_failure=True).operating_status=='RETIRED'
    h=HoldoutLedger(tmp_path/'holdout.sqlite3')
    with pytest.raises(ValueError,match='REGISTER'):h.consume(H,'b'*64,'c'*64)
    h.register(H,'b'*64);h.consume(H,'b'*64,'c'*64)
    with pytest.raises(ValueError,match='ALREADY_CONSUMED'):h.consume(H,'d'*64,'e'*64)
    assert performance([.01,-.01])['fees_already_included']


def test_broker_multicontract_partial_stop_priority_and_restart(tmp_path):
    b=broker(tmp_path)
    with pytest.raises(ValueError,match='OFF_TICK'):b.submit_bplus(order(entry_reference=30000.13),3,T,.001)
    assert b.submit_bplus(order(),3,T,.001)=='ACKNOWLEDGED'
    assert b.submit_bplus(order(),3,T,.001)=='ACKNOWLEDGED'
    with pytest.raises(ValueError):b.submit_bplus(order(stop_points=11),3,T,.001)
    b.on_bar(Bar(T+timedelta(minutes=5),30000,30002,29999,30001),fill_limit=1)
    assert b.snapshot()['position']['quantity']==1 and b.snapshot()['orders'][0]['status']=='PARTIAL'
    b.on_bar(Bar(T+timedelta(minutes=10),30000,30003,29999,30001),fill_limit=2)
    snap=b.snapshot();assert snap['position']['quantity']==3 and snap['reconciled']
    b.on_tick(29980,T+timedelta(minutes=10,seconds=1))
    snap=b.snapshot();assert snap['position'] is None and snap['cplus_required_after']
    assert len([f for f in snap['fills'] if f['kind']=='ENTRY'])==2
    assert b.submit_bplus(order(setup_id='B',signal_id='B'),1,T+timedelta(minutes=11),.001)=='BLOCKED'
    b2=BPlusFakeBroker(b.path,now=T+timedelta(hours=2),owner='restarted',lease_seconds=3600)
    assert b2.snapshot()['account_risk']['initial_equity']==100000 and b2.snapshot()['cplus_required_after']
    with pytest.raises(RuntimeError,match='STALE'):b.on_tick(30000,T+timedelta(hours=2))


def test_unknown_mismatch_and_duplicate_owner(tmp_path):
    b=broker(tmp_path)
    with pytest.raises(RuntimeError,match='OWNER'):BPlusFakeBroker(b.path,now=T,owner='PG')
    assert b.submit_bplus(order(),2,T,.001,behavior='UNKNOWN')=='UNKNOWN'
    assert not b.reconcile()
    assert b.submit_bplus(order(setup_id='new',signal_id='new'),1,T,.001)=='BLOCKED'
    b.disconnect(T);assert not b.reconcile()


def test_protection_final_tp_cannot_be_widened_by_ai(tmp_path):
    b=broker(tmp_path);policy={'approved':True,'allow_tighten':True,'allowed_triggers':['THESIS']}
    b.submit_bplus(order(early_exit_policy=policy),2,T,.001)
    b.on_bar(Bar(T+timedelta(minutes=5),30000,30002,29999,30001))
    lot=b.snapshot()['position']['lots'][0];original=lot['target_price']
    assert not b.tighten_stop(lot['execution_id'],lot['stop_price']-1,T+timedelta(minutes=5),reviewed_policy_hash=content_hash(policy))
    assert b.tighten_stop(lot['execution_id'],lot['stop_price']+1,T+timedelta(minutes=5),reviewed_policy_hash=content_hash(policy))
    assert b.snapshot()['position']['lots'][0]['target_price']==original
    trigger={'kind':'THESIS','verified':True,'available_at_utc':(T+timedelta(minutes=6)).isoformat(),'policy_hash':content_hash(policy)}
    b.approved_early_exit(trigger,original+1,T+timedelta(minutes=6))
    event=next(e for e in b.snapshot()['events'] if e['kind']=='POSITION_CLOSED')
    assert event['reason']=='FINAL_HARD_TP'


def test_full_engine_fixture_and_stage1_stays_blocked(tmp_path):
    b=broker(tmp_path);f,l,bridge=inputs();e=BPlusEngine(b,[registry()],fixture=True)
    d=e.cycle(T,f,l,bridge,regime='TREND')
    assert d['quantity']>1 and d['fake_order_status']=='ACKNOWLEDGED' and not d['execution_permitted']
    validate_decision(d)
    with pytest.raises(Exception):validate({**d,'execution_permitted':True})
    with pytest.raises(ValueError):BPlusEngine(b,[],stage1_approved=True)
    d2=e.cycle(T,f,l,bridge,regime='TREND');assert d2['side']=='FLAT'
    # Independently isolated real-data engine never inherits fixture permissions.
    other=BPlusFakeBroker(tmp_path/'other.sqlite3',now=T,lease_seconds=3600)
    real=BPlusEngine(other,[registry()],fixture=False)
    d=real.cycle(T,f,l,bridge,regime='TREND');assert 'STAGE1_BLOCKED' in d['blockers'] and d['quantity']==0


def test_v1_schema_and_locked_transport_unchanged():
    from services.trading.controls import LockedCompetitionBroker
    root=Path(__file__).resolve().parents[3]
    v1=json.loads((root/'docs/competition2026/decision.example.NO_TRADE.json').read_text())
    assert migration_summary(v1)['v1_one_contract_cap_preserved']
    v1['signal'].update(side='LONG',quantity=2)
    with pytest.raises(Exception):validate_decision(v1)
    for method in ('submit','cancel','modify','flatten'):
        with pytest.raises(PermissionError):getattr(LockedCompetitionBroker(),method)()


def test_cplus_requires_all_components_and_consumed_ids_survive(tmp_path):
    b=broker(tmp_path);e=BPlusEngine(b,[registry()],fixture=True);f,l,bridge=inputs()
    first=e.cycle(T,f,l,bridge,regime='TREND')
    b.on_bar(Bar(T+timedelta(minutes=5),bridge.mnq_price,bridge.mnq_price+2,bridge.mnq_price-1,bridge.mnq_price+1))
    b.on_tick(bridge.mnq_price-100,T+timedelta(minutes=6))
    t=T+timedelta(minutes=10);f,l,bridge=inputs(t)
    bad={k:v for k,v in f.items() if k!='1w'}
    d=e.cycle(t,bad,l,bridge,regime='TREND')
    assert 'CPLUS_FULL_REANALYSIS_REQUIRED' in d['blockers'] and b.snapshot()['cplus_required_after']
    t+=timedelta(minutes=5);f,l,bridge=inputs(t)
    d=e.cycle(t,f,l,bridge,regime='TREND')
    assert b.snapshot()['cplus_required_after'] is None and len(d['cplus']['evaluated_components'])==10
    assert d['quantity']==0  # same never-rearmed setup, even with a later snapshot
    with b.db() as db:
        assert db.execute('SELECT count(*) FROM bplus_consumed').fetchone()[0]==2
    candidate=order(setup_id=first['signal']['setup_id'],signal_id='fresh-id')
    assert b.submit_bplus(candidate,1,t,.001)=='CONSUMED_SIGNAL'


def test_force_stop_before_new_signal_and_event_reversion_holds(tmp_path):
    b=broker(tmp_path);e=BPlusEngine(b,[registry()],fixture=True);f,l,bridge=inputs()
    e.cycle(T,f,l,bridge,regime='TREND')
    b.on_bar(Bar(T+timedelta(minutes=5),bridge.mnq_price,bridge.mnq_price+2,bridge.mnq_price-1,bridge.mnq_price+1),fill_limit=1)
    d=e.cycle(T+timedelta(minutes=5),*inputs(T+timedelta(minutes=5)),regime='TREND',event_reaction='REVERSION')
    assert b.snapshot()['position'] and d['quantity']==0
    b.on_tick(bridge.mnq_price-100,T+timedelta(minutes=6))
    assert b.snapshot()['position'] is None
    assert next(x for x in b.snapshot()['events'] if x['kind']=='POSITION_CLOSED')['reason']=='HARD_STOP_FIRST_OR_GAP'


def test_gap_can_exceed_hard_limit_but_lock_never_clears(tmp_path):
    b=broker(tmp_path);b.submit_bplus(order(stop_points=10,target_points=200),1,T,.0025)
    b.on_bar(Bar(T+timedelta(minutes=5),30000,30001,29999,30000))
    b.on_tick(20000,T+timedelta(minutes=6))
    snap=b.snapshot();assert snap['equity_usd']<90000 and snap['account_risk']['state']=='HARD_LOCKOUT'
    assert snap['position'] is None
    # A recovery mark never changes immutable E0 or clears the hard latch.
    b.on_tick(40000,T+timedelta(minutes=7));assert b.snapshot()['account_risk']['state']=='HARD_LOCKOUT'


def test_v2_stop_first_costs_and_partial_count_one_trade(tmp_path):
    b=broker(tmp_path);b.submit_bplus(order(),2,T,.001)
    b.on_bar(Bar(T+timedelta(minutes=5),30000,30030,29980,30000))
    snap=b.snapshot();assert snap['equity_usd']==99955
    assert snap['account_risk']['consecutive_stops']==1 and snap['reconciled']


def test_missing_and_future_inputs_emit_no_trade_without_future_features(tmp_path):
    b=broker(tmp_path);e=BPlusEngine(b,[registry()],fixture=True);f,l,bridge=inputs()
    l['news']=replace(l['news'],available_at_utc=(T+timedelta(minutes=1)).isoformat())
    f['1d']=replace(f['1d'],available_at_utc=(T+timedelta(minutes=1)).isoformat())
    d=e.cycle(T,f,l,bridge,regime='TREND')
    assert not d['fake_entry_eligible'] and d['quantity']==0
    assert '1d' not in d['technical'] and d['layers']['news']['available_at_utc'] is None


def test_strategy_auto_degrades_on_new_closed_trades_only(tmp_path):
    b=broker(tmp_path);e=BPlusEngine(b,[registry()],fixture=True)
    with b.db() as db:
        for i in range(2):b.event(db,'POSITION_CLOSED',{'strategy_id':registry()['strategy_id'],'trade_fully_closed':True,'reason':'HARD_STOP','net_pnl_usd':-10},T)
    assert e._health_registry(T)[0]['operating_status']=='REDUCED'
    assert e._health_registry(T)[0]['operating_status']=='REDUCED'
    with b.db() as db:b.event(db,'POSITION_CLOSED',{'strategy_id':registry()['strategy_id'],'trade_fully_closed':True,'reason':'HARD_STOP','net_pnl_usd':-10},T)
    assert e._health_registry(T)[0]['operating_status']=='PAUSED'


def test_purged_embargo_plan_and_unqualified_old_report():
    from services.trading.bplus.study import research_plan,qualify_existing_research
    plan=research_plan(3000,dataset_hash=H,parameters={})
    assert all(f['train_end_exclusive']+6<=f['validation_start'] for f in plan['folds'])
    assert plan['folds'][-1]['validation_end_exclusive']<=plan['holdout_start']
    old=qualify_existing_research({'data_audit':{'actual_mnq':True},'candidates':[{'validation_trade_count':10000}]},{'approved_for_unqualified_research':False})
    assert old['gates']['G0']=='BLOCKED' and old['gates']['G2']!='PASS' and not old['auto_release_promotion']


def test_readonly_api_cannot_initialize_or_activate(tmp_path,monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from services.api.trading import router
    monkeypatch.setenv('MNQ_BPLUS_STATE_DIR',str(tmp_path/'not-created'))
    app=FastAPI();app.include_router(router);client=TestClient(app)
    data=client.get('/api/v1/trading/bplus').json()
    assert data['stage1']=='BLOCKED' and data['weekly']['weekly_qualified_trade_count'] is None
    assert data['approved_real_strategies']==0 and not data['execution_permitted']
    assert not (tmp_path/'not-created').exists()
    assert client.post('/api/v1/trading/bplus/activate').status_code in (404,405)


def test_engine_counts_hold_confirmation_without_requiring_another_breakout(tmp_path):
    b=broker(tmp_path);r=registry();r['confirmation_policy']['required_bars']=3
    e=BPlusEngine(b,[r],fixture=True);f,l,bridge=inputs()
    assert e.cycle(T,f,l,bridge,regime='TREND')['quantity']==0
    # Next closes HOLD the original level but do not exceed previous highs.
    for i in (1,2):
        t=T+timedelta(minutes=i*5);f,l,bridge=inputs(t)
        base=inputs()[0]['5m'].bars
        extra=tuple(Bar(T+timedelta(minutes=j*5),29627,29629,29626,29627,10) for j in range(1,i+1))
        f['5m']=replace(f['5m'],bars=base+extra)
        d=e.cycle(t,f,l,bridge,regime='TREND')
    assert d['quantity']>0 and d['fake_entry_eligible']


def test_inherited_v1_submission_cannot_bypass_v2_fencing(tmp_path):
    b=broker(tmp_path)
    with pytest.raises(PermissionError):b.submit('v1','MNQZ26',Signal('LONG',T,'test',1,10,20),30000)
    b.submit_bplus(order(),1,T,.001)
    later=T+timedelta(hours=2)
    other=BPlusFakeBroker(b.path,now=later,owner='PG',lease_seconds=3600)
    with pytest.raises(RuntimeError,match='STALE'):b.cancel('signal-A',now=later)


def test_registered_time_partial_exit_once_preserves_hard_targets(tmp_path):
    b=broker(tmp_path);policy={'approved':True,'allowed_triggers':['TIME'],'min_hold_seconds':60,'partial_quantity':1}
    b.submit_bplus(order(early_exit_policy=policy),3,T,.001)
    b.on_bar(Bar(T+timedelta(minutes=5),30000,30002,29999,30001))
    original=b.snapshot()['position']['lots'][0]['target_price']
    trigger={'kind':'TIME','verified':True,'available_at_utc':(T+timedelta(minutes=6)).isoformat(),'policy_hash':content_hash(policy)}
    assert b.approved_early_exit(trigger,30001,T+timedelta(minutes=6))
    snap=b.snapshot();assert snap['position']['quantity']==2 and snap['reconciled']
    assert not b.approved_early_exit(trigger,30001,T+timedelta(minutes=7))
    assert snap['position']['lots'][0]['target_price']==original
    b.on_tick(original,T+timedelta(minutes=8));assert b.snapshot()['position'] is None and b.reconcile()


def test_daily_loss_limit_is_independent_of_e0_soft_pause(tmp_path):
    b=broker(tmp_path)
    with b.db() as db:b.set(db,'cash',98900.)
    b.on_tick(30000,T)
    snap=b.snapshot();assert snap['account_risk']['state']=='PAUSED'
    assert snap['account_risk']['soft_latched'] is False and snap['account_risk']['initial_equity']==100000


def test_axis1_adapter_reuses_three_contexts_without_pit_promotion(tmp_path):
    from services.trading.bplus.context import context_snapshot
    snapshot=context_snapshot(T,tmp_path/'missing')
    assert set(snapshot)>={'macro','tactical','news'} and not snapshot['trade_eligible']
    assert not snapshot['macro']['historical_pit_verified']
    assert snapshot['tactical']['forecast_probability'] is None
    assert not snapshot['news']['live_subscription_verified']
    assert not (tmp_path/'missing').exists()


def test_broker_authoritative_quantity_mismatch_blocks_entries(tmp_path):
    b=broker(tmp_path);b.submit_bplus(order(),2,T,.001)
    b.on_bar(Bar(T+timedelta(minutes=5),30000,30002,29999,30001))
    with b.db() as db:
        position=b.get(db,'position');position['quantity']=1;b.set(db,'position',position)
    assert not b.reconcile()
    assert b.submit_bplus(order(setup_id='new',signal_id='new'),1,T+timedelta(minutes=6),.001)=='BLOCKED'


def test_short_higher_timeframe_history_is_not_full_cplus(tmp_path):
    b=broker(tmp_path);e=BPlusEngine(b,[registry()],fixture=True);f,l,bridge=inputs()
    f['1w']=replace(f['1w'],bars=f['1w'].bars[-5:])
    d=e.cycle(T,f,l,bridge,regime='TREND')
    assert 'TECHNICAL_HISTORY_INSUFFICIENT:1w' in d['blockers'] and d['quantity']==0


def test_authenticated_existing_halt_stops_v2_pending_order(tmp_path,monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from services.api.trading import router
    b=broker(tmp_path);b.submit_bplus(order(),2,T,.001)
    monkeypatch.setenv('MNQ_BPLUS_STATE_DIR',str(tmp_path))
    monkeypatch.setenv('MNQ_PAPER_STATE_DIR',str(tmp_path/'legacy-empty'))
    monkeypatch.setenv('MNQ_CONTROL_TOKEN','SYNTHETIC_TEST_CONTROL_TOKEN_1234567890')
    app=FastAPI();app.include_router(router);c=TestClient(app)
    assert c.post('/api/v1/trading/control/halt').status_code==403
    result=c.post('/api/v1/trading/control/halt',headers={'Authorization':'Bearer SYNTHETIC_TEST_CONTROL_TOKEN_1234567890'})
    assert result.json()['bplus']['halted'] and b.snapshot()['state']['halted']
    assert b.snapshot()['orders'][0]['status']=='CANCELED'
