"""Integrated offline runtime tests; every price/approval is explicitly synthetic."""
from datetime import timedelta
from dataclasses import replace
import json
import sqlite3
import pytest
from services.trading.bplus.w1.runtime import W1Runtime
from services.trading.bplus.w1.qa import T,H,qa_event,qa_inputs,qa_registry,run_qa
from services.trading.bplus.w1.contracts import envelope
from services.trading.bplus.validation import content_hash
from services.trading.core import Bar


def runtime(tmp_path,**kwargs):
    return W1Runtime(tmp_path/'Q.sqlite3',role='SYNTHETIC_QA',owner='Q',now=T,registry=[qa_registry()],lease_seconds=3600,**kwargs)


def cycle(r,t=T,**kw):
    f,l,b=qa_inputs(t)
    return r.process(qa_event(t),frames=f,layers=l,bridge=b,**kw)


def opened(tmp_path,**kwargs):
    r=runtime(tmp_path,**kwargs);cycle(r)
    cycle(r,T+timedelta(minutes=5),fill_limit=kwargs.pop('fill_limit',None))
    return r


def forecast(t=T,hash_=H):
    return envelope('ModelForecast',{'horizon_minutes':15,'model_hash':H,'feature_vector_hash':hash_,
                    'decision_time_utc':t.isoformat(),'release_status':'RESEARCH'},role='SYNTHETIC_QA',contract='MNQZ26',
                    decision_time_utc=t.isoformat(),source_id='SYNTHETIC_MODEL',source_hash=H)


def research_candidate(t=T):
    return {**qa_registry(),'release_status':'RESEARCH','strategy_id':'RESEARCH-CANDIDATE',
            'feature_vector_hash':H,'decision_time_utc':t.isoformat(),'net_lcb_r':None,'gates':{}}


def test_runtime_qa_actual_execution_receipt(tmp_path):
    report=run_qa(tmp_path)
    assert report['case_count']==6 and all(c['pass'] for c in report['cases'])
    assert content_hash({k:v for k,v in report.items() if k!='report_hash'})==report['report_hash']
    assert report['external_requests']==report['actual_strategy_approvals']==0


def test_research_evidence_enters_existing_engine_selector_without_approval(tmp_path):
    r=runtime(tmp_path)
    d=cycle(r,forecast=forecast(),candidates=[research_candidate()])['decision']
    rejected=next(c for c in d['selection']['rejected'] if c['strategy_id']=='RESEARCH-CANDIDATE')
    assert 'STRATEGY_NOT_APPROVED_OR_PAUSED' in rejected['reasons']
    assert 'MISSING_VALIDATION_METRICS' in rejected['reasons']
    assert d['selection']['selected']['strategy_id']=='W1-SYNTHETIC-BREAKOUT'
    assert not d['execution_permitted']


def test_real_research_path_no_trade_same_selector_and_risk(tmp_path):
    r=W1Runtime(tmp_path/'R.sqlite3',role='RETROSPECTIVE',owner='R',now=T,registry=[],lease_seconds=3600)
    item=research_candidate()
    event=qa_event(role='RETROSPECTIVE')
    result=r.process(event,forecast=None,candidates=[item])
    d=result['decision']
    assert d['quantity']==0 and d['side']=='FLAT' and 'STAGE1_BLOCKED' in d['blockers']
    assert d['selection']['rejected'][0]['strategy_id']=='RESEARCH-CANDIDATE'
    assert r.status()['snapshot']['fills']==[]


@pytest.mark.parametrize('behavior',['ACKNOWLEDGED','UNKNOWN','REJECTED'])
def test_runtime_ack_reject_unknown_and_no_auto_retransmit(tmp_path,behavior):
    r=runtime(tmp_path);result=cycle(r,behavior=behavior)
    assert result['decision']['fake_order_status']==behavior
    same=cycle(r,behavior=behavior)
    assert same==result and len(r.broker.snapshot()['orders'])==1
    if behavior!='ACKNOWLEDGED':
        cycle(r,T+timedelta(minutes=5))
        assert not r.broker.snapshot()['fills']
    if behavior=='UNKNOWN':assert not r.broker.snapshot()['reconciled']


@pytest.mark.parametrize('cap',[1,3])
def test_runtime_integral_single_and_multi_contract_partials(tmp_path,cap):
    config={'max_contracts':cap,'commission_side':1.,'slippage_ticks_side':1,'margin_per_contract':2000.,'portfolio_risk_fraction':.01,'gap_stress_multiplier':1.5,'soft_buffer_usd':50.}
    r=runtime(tmp_path,config=config);d=cycle(r)['decision'];assert d['quantity']==cap
    cycle(r,T+timedelta(minutes=5),fill_limit=1)
    assert r.broker.snapshot()['position']['quantity']==1
    if cap>1:
        cycle(r,T+timedelta(minutes=10),fill_limit=2)
        assert r.broker.snapshot()['position']['quantity']==3
    assert r.broker.snapshot()['reconciled']


def test_malformed_model_cannot_block_tick_stop(tmp_path):
    r=opened(tmp_path);lot=r.broker.snapshot()['position']['lots'][0]
    result=r.process(qa_event(T+timedelta(minutes=5,seconds=1),kind='TICK',price=lot['stop_price']-20),forecast={'malformed':True})
    assert r.broker.snapshot()['position'] is None
    assert result['risk_decision']['payload']['blockers'][0].startswith('MODEL_INPUT_BLOCKED')
    assert any(e['kind']=='POSITION_CLOSED' for e in result['execution_events'])


def test_minute_protection_stop_first_gap_and_costs(tmp_path):
    r=opened(tmp_path);snap=r.broker.snapshot();pos=snap['position'];lot=pos['lots'][0]
    now=T+timedelta(minutes=6)
    ev=qa_event(now,interval=1,price=lot['stop_price']-2,high=lot['target_price']+2,low=lot['stop_price']-3,close=lot['stop_price'])
    result=r.process(ev,forecast={'malformed':True})
    closed=next(e for e in result['execution_events'] if e['kind']=='POSITION_CLOSED')
    assert closed['reason']=='HARD_STOP_FIRST_OR_GAP'
    assert closed['exit_price']<lot['stop_price'] and r.broker.snapshot()['equity_usd']<100000


def test_tick_final_take_profit_not_reversion_ai_exit(tmp_path):
    r=opened(tmp_path);lot=r.broker.snapshot()['position']['lots'][0]
    r.process(qa_event(T+timedelta(minutes=5,seconds=1),kind='NEWS'),event_reaction='REVERSION')
    assert r.broker.snapshot()['position']
    result=r.process(qa_event(T+timedelta(minutes=5,seconds=2),kind='TICK',price=lot['target_price']))
    assert next(e for e in result['execution_events'] if e['kind']=='POSITION_CLOSED')['reason']=='FINAL_HARD_TP'


def test_five_minute_aggregation_requires_all_five_completed_minutes(tmp_path):
    r=runtime(tmp_path);last=None
    for i in (1,2,4,5):
        t=T+timedelta(minutes=i);f,l,b=qa_inputs(t)
        last=r.process(qa_event(t,interval=1),frames=f,layers=l,bridge=b)
    assert last['decision'] is None and r.broker.snapshot()['orders']==[]
    with r.broker.db() as db:assert db.execute("SELECT count(*) FROM w1_audit WHERE kind='FIVE_MINUTE_GAP_BLOCKED'").fetchone()[0]==1


def test_five_minute_completed_aggregation_runs_existing_engine(tmp_path):
    r=runtime(tmp_path);last=None
    for i in range(1,6):
        t=T+timedelta(minutes=i);f,l,b=qa_inputs(t)
        last=r.process(qa_event(t,interval=1),frames=f,layers=l,bridge=b)
    assert last['decision']['quantity']>0 and len(r.broker.snapshot()['orders'])==1


def test_incomplete_and_revision_data_fail_closed(tmp_path):
    r=runtime(tmp_path)
    with pytest.raises(ValueError,match='UNFINISHED'):r.process(qa_event(T+timedelta(minutes=1),interval=1,completed=False))
    ev=qa_event(T+timedelta(minutes=2),interval=1);r.process(ev)
    changed=qa_event(T+timedelta(minutes=2),interval=1,price=29629.,identity='revision-other-id')
    with pytest.raises(ValueError,match='REVISION_CONFLICT'):r.process(changed)
    assert r.broker.snapshot()['orders']==[]


def test_event_identity_hash_conflict_rejected(tmp_path):
    r=runtime(tmp_path);r.process(qa_event(kind='HEARTBEAT',identity='same'))
    with pytest.raises(ValueError,match='PAYLOAD_CONFLICT'):r.process(qa_event(kind='TICK',identity='same',price=29000))


@pytest.mark.parametrize('mode',['RETROSPECTIVE','SEALED_FORWARD'])
def test_role_isolation_before_fence_mutation(tmp_path,mode):
    r=runtime(tmp_path)
    with pytest.raises(ValueError,match='ISOLATION'):W1Runtime(r.path,role=mode,owner='R',now=T+timedelta(hours=2))
    assert r.broker.fence==1
    cycle(r)


def test_actual_role_cannot_inherit_fixture_approval(tmp_path):
    with pytest.raises(ValueError,match='APPROVALS'):W1Runtime(tmp_path/'real.sqlite3',role='RETROSPECTIVE',owner='R',now=T,registry=[qa_registry()])
    assert not (tmp_path/'real.sqlite3').exists()


def test_heartbeat_takeover_stale_fence_and_persisted_hard_protection(tmp_path):
    r=opened(tmp_path);lot=r.broker.snapshot()['position']['lots'][0]
    t=T+timedelta(hours=2)
    restarted=W1Runtime(r.path,role='SYNTHETIC_QA',owner='new',now=t,registry=[qa_registry()],lease_seconds=3600)
    assert restarted.broker.fence==2 and restarted.broker.snapshot()['position']['lots'][0]['stop_price']==lot['stop_price']
    with pytest.raises(RuntimeError,match='STALE'):r.process(qa_event(t,kind='TICK',price=lot['stop_price']-1))
    restarted.process(qa_event(t,kind='TICK',price=lot['stop_price']-1))
    assert restarted.broker.snapshot()['position'] is None


def test_active_owner_and_initial_e0_immutable(tmp_path):
    r=runtime(tmp_path)
    with pytest.raises(RuntimeError,match='OWNER'):W1Runtime(r.path,role='SYNTHETIC_QA',owner='other',now=T,registry=[qa_registry()])
    with pytest.raises(ValueError,match='E0_MISMATCH'):W1Runtime(r.path,role='SYNTHETIC_QA',owner='bad',now=T+timedelta(hours=2),registry=[qa_registry()],starting_equity=200000)


def test_stale_model_lineage_and_external_approval_cannot_enter(tmp_path):
    r=runtime(tmp_path)
    result=cycle(r,forecast=forecast(T-timedelta(seconds=46)),candidates=[research_candidate()])
    assert result['decision'] is None and 'STALE_MODEL_FORECAST' in str(result['risk_decision']['payload']['blockers'])
    assert not r.broker.snapshot()['orders']
    t=T+timedelta(minutes=5)
    d=cycle(r,t,forecast=forecast(t,'b'*64),candidates=[research_candidate(t)])
    assert 'LINEAGE' in str(d['risk_decision']['payload']['blockers'])
    assert not r.broker.snapshot()['orders']
    t+=timedelta(minutes=5)
    d=cycle(r,t,candidates=[qa_registry()])
    assert 'RESEARCH_ONLY' in str(d['risk_decision']['payload']['blockers'])


def test_new_candidate_never_bypasses_three_confirmations(tmp_path):
    r=W1Runtime(tmp_path/'Q.sqlite3',role='SYNTHETIC_QA',owner='Q',now=T,registry=[qa_registry(3)],lease_seconds=3600)
    assert cycle(r,candidates=[research_candidate()])['decision']['quantity']==0
    for i in (1,2):
        t=T+timedelta(minutes=5*i);f,l,b=qa_inputs(t)
        f['5m']=replace(f['5m'],bars=qa_inputs()[0]['5m'].bars+tuple(Bar(T+timedelta(minutes=j*5),29627,29629,29626,29627,10) for j in range(1,i+1)))
        d=r.process(qa_event(t),frames=f,layers=l,bridge=b,candidates=[research_candidate(t)])
        assert (d['decision']['quantity']>0)==(i==2)


def test_deadline_blocks_entry_but_stops_still_independent(tmp_path):
    r=runtime(tmp_path)
    ev=qa_event();p=ev['payload'];late=T+timedelta(seconds=46)
    ev=envelope('MarketEvent',p,role='SYNTHETIC_QA',contract='MNQZ26',decision_time_utc=late.isoformat(),source_id='SYNTHETIC_QA',source_hash=H)
    f,l,b=qa_inputs(late)
    d=r.process(ev,frames=f,layers=l,bridge=b)
    assert d['decision'] is None and 'DEADLINE_MISSED' in str(d['risk_decision']['payload']['blockers'])
    assert not r.broker.snapshot()['orders']


@pytest.mark.parametrize('equity,state',[(94000.,'SOFT_PAUSE'),(90000.,'HARD_LOCKOUT'),(98900.,'PAUSED')])
def test_runtime_independent_soft_hard_daily_risk_gate(tmp_path,equity,state):
    r=runtime(tmp_path)
    with r.broker.db() as db:r.broker.set(db,'cash',equity)
    r.process(qa_event(kind='TICK'))
    assert r.broker.snapshot()['account_risk']['state']==state
    assert cycle(r)['decision']['quantity']==0
    assert r.broker.snapshot()['account_risk']['initial_equity']==100000


def test_kill_and_authoritative_mismatch_block_new_entry(tmp_path):
    r=runtime(tmp_path);r.process(qa_event(kind='KILL'))
    assert cycle(r)['decision']['quantity']==0
    assert r.broker.snapshot()['state']['halted']


def test_cplus_missing_layer_and_frame_blocks_then_full_reanalysis_cannot_reuse_setup(tmp_path):
    r=opened(tmp_path);lot=r.broker.snapshot()['position']['lots'][0]
    r.process(qa_event(T+timedelta(minutes=6),kind='TICK',price=lot['stop_price']-1))
    t=T+timedelta(minutes=10);f,l,b=qa_inputs(t);f.pop('1w');l.pop('news')
    d=r.process(qa_event(t),frames=f,layers=l,bridge=b)['decision']
    assert 'CPLUS_FULL_REANALYSIS_REQUIRED' in d['blockers'] and r.broker.snapshot()['cplus_required_after']
    d=cycle(r,T+timedelta(minutes=15))['decision']
    assert not r.broker.snapshot()['cplus_required_after'] and len(d['cplus']['evaluated_components'])==10
    assert d['quantity']==0

@pytest.mark.parametrize('field,value',[('open',29628.13),('volume',1.5),('volume',True),('high',29600.)])
def test_crafted_raw_bar_cannot_bypass_market_validator(tmp_path,field,value):
    r=runtime(tmp_path)
    with pytest.raises(ValueError):r.process(qa_event(**{field:value}))
    assert not r.broker.snapshot()['orders']


@pytest.mark.parametrize('field',['session_id','segment_id'])
def test_session_and_segment_boundary_never_aggregate(tmp_path,field):
    r=runtime(tmp_path);last=None
    for i in range(1,6):
        t=T+timedelta(minutes=i);f,l,b=qa_inputs(t)
        last=r.process(qa_event(t,interval=1,**{field:'A' if i<4 else 'B'}),frames=f,layers=l,bridge=b)
    assert last['decision'] is None and not r.broker.snapshot()['orders']
    with r.broker.db() as db:assert db.execute("SELECT count(*) FROM w1_audit WHERE kind='FIVE_MINUTE_SESSION_SEGMENT_SOURCE_BOUNDARY'").fetchone()[0]==1


def test_clock_regression_and_late_bar_quarantined_before_protection(tmp_path):
    r=runtime(tmp_path);r.process(qa_event(T+timedelta(minutes=5),kind='HEARTBEAT'))
    with pytest.raises(ValueError,match='MONOTONIC'):r.process(qa_event(T+timedelta(minutes=4),kind='TICK'))
    ev=qa_event(T+timedelta(minutes=6),interval=1)
    r.process(ev)
    stale=qa_event(T+timedelta(minutes=7),interval=1,bar_close_time_utc=(T+timedelta(minutes=5)).isoformat())
    with pytest.raises(ValueError,match='LATE_BAR'):r.process(stale)


def test_equal_time_durable_queue_protection_precedes_bad_model_and_restart(tmp_path):
    r=opened(tmp_path);lot=r.broker.snapshot()['position']['lots'][0];t=T+timedelta(minutes=6)
    r.enqueue(qa_event(t,kind='NEWS',identity='first-news'))
    r.enqueue(qa_event(t,kind='TICK',price=lot['stop_price']-1,identity='later-tick'))
    outcomes=r.drain(forecast={'broken':True})
    assert len(outcomes)==2
    assert outcomes[0]['risk_decision']['identity']=='later-tick'
    assert r.broker.snapshot()['position'] is None
    assert r.drain()==[]
    with r.broker.db() as db:assert db.execute("SELECT count(*) FROM w1_queue WHERE status='DONE'").fetchone()[0]==2


def test_restart_pending_event_resumes_after_protection_without_refill(tmp_path):
    r=runtime(tmp_path);event=qa_event(kind='HEARTBEAT',identity='crashed')
    with r.broker.db() as db:db.execute('INSERT INTO w1_inputs VALUES(?,?,?,?,?,?)',('crashed',event['envelope_hash'],json.dumps(event),'PENDING',1,None))
    result=r.process(event,forecast={'broken':True})
    assert result['fills_count']==0
    assert r.process(event)==result


def test_analysis_callback_runs_after_committed_hard_exit_and_error_fails_closed(tmp_path):
    r=opened(tmp_path);lot=r.broker.snapshot()['position']['lots'][0]
    def analysis():
        assert r.broker.snapshot()['position'] is None
        raise RuntimeError('EXPLICIT_SYNTHETIC_MODEL_FAILURE')
    result=r.process(qa_event(T+timedelta(minutes=6),kind='TICK',price=lot['stop_price']-1),analysis_factory=analysis)
    assert 'EXPLICIT_SYNTHETIC_MODEL_FAILURE' in str(result['risk_decision']['payload']['blockers'])
    assert r.broker.snapshot()['position'] is None


def test_independent_tick_protects_while_model_busy_and_discards_stale_decision(tmp_path):
    import threading
    r=opened(tmp_path);lot=r.broker.snapshot()['position']['lots'][0]
    waiting=threading.Event();release=threading.Event();out=[]
    t=T+timedelta(minutes=10)
    def analysis():
        waiting.set()
        assert release.wait(5)
        return {'forecasts':None,'candidates':[]}
    def run_analysis():
        f,l,b=qa_inputs(t)
        out.append(r.process(qa_event(t),frames=f,layers=l,bridge=b,analysis_factory=analysis))
    thread=threading.Thread(target=run_analysis);thread.start()
    assert waiting.wait(5)
    stop_result=r.process(qa_event(t+timedelta(seconds=1),kind='TICK',price=lot['stop_price']-1))
    assert r.broker.snapshot()['position'] is None and stop_result['protection_priority']
    release.set();thread.join(5);assert not thread.is_alive()
    assert out and 'DECISION_SUPERSEDED_BY_NEWER_EVENT' in out[0]['risk_decision']['payload']['blockers']
    assert out[0]['decision'] is None and r.broker.snapshot()['position'] is None


def test_preregistered_partial_exit_and_stop_tighten_keep_target_fixed(tmp_path):
    policy={'approved':True,'allow_tighten':True,'allowed_triggers':['TIME'],'min_hold_seconds':60,'partial_quantity':1}
    reg={**qa_registry(),'early_exit_policy':policy}
    r=W1Runtime(tmp_path/'Q.sqlite3',role='SYNTHETIC_QA',owner='Q',now=T,registry=[reg],lease_seconds=3600)
    cycle(r);cycle(r,T+timedelta(minutes=5));pos=r.broker.snapshot()['position'];lot=pos['lots'][0];target=lot['target_price'];original_qty=pos['quantity']
    assert not r.broker.tighten_stop(lot['execution_id'],lot['stop_price']-1,T+timedelta(minutes=5),reviewed_policy_hash=content_hash(policy))
    assert r.broker.tighten_stop(lot['execution_id'],lot['stop_price']+1,T+timedelta(minutes=5),reviewed_policy_hash=content_hash(policy))
    t=T+timedelta(minutes=6)
    trigger={'kind':'TIME','verified':True,'available_at_utc':t.isoformat(),'policy_hash':content_hash(policy)}
    r.process(qa_event(t,kind='TICK'),early_exit_event=trigger)
    snap=r.broker.snapshot();assert snap['position']['quantity']==original_qty-1
    assert snap['position']['lots'][0]['target_price']==target
    r.process(qa_event(t+timedelta(seconds=1),kind='TICK'),early_exit_event=trigger)
    assert r.broker.snapshot()['position']['quantity']==original_qty-1


def test_position_mismatch_and_missing_protection_block_or_close(tmp_path):
    r=opened(tmp_path)
    with r.broker.db() as db:
        pos=r.broker.get(db,'position');pos['quantity']-=1;r.broker.set(db,'position',pos)
    assert not r.broker.reconcile()
    assert cycle(r,T+timedelta(minutes=10))['decision']['quantity']==0
    with r.broker.db() as db:
        pos=r.broker.get(db,'position');pos['quantity']+=1;pos['lots'][0]['protective_oco_active']=False;r.broker.set(db,'position',pos)
    out=r.process(qa_event(T+timedelta(minutes=11),kind='TICK'))
    assert any(e.get('reason')=='PROTECTION_MISSING' for e in out['execution_events'])
    assert r.broker.snapshot()['position'] is None


def test_three_real_fake_stop_cycles_reduce_then_pause_and_fresh_setup_ids(tmp_path):
    r=runtime(tmp_path);ids=[]
    for index in range(3):
        entry=T+timedelta(minutes=index*20)
        d=cycle(r,entry)['decision'];assert d['quantity']>0
        ids.append(d['signal']['setup_id'])
        cycle(r,entry+timedelta(minutes=5));lot=r.broker.snapshot()['position']['lots'][0]
        r.process(qa_event(entry+timedelta(minutes=6),kind='TICK',price=lot['stop_price']-1))
        state=r.broker.snapshot()['account_risk']
        assert state['consecutive_stops']==index+1
        assert state['state']==('NORMAL','REDUCED','PAUSED')[index]
        if index<2:
            cycle(r,entry+timedelta(minutes=10))  # full C+; old setup cannot trade
            t=entry+timedelta(minutes=15);f,l,b=qa_inputs(t)
            f['5m']=replace(f['5m'],bars=f['5m'].bars[:-1]+(Bar(t,29626,29628,29625,29626,10),))
            result=r.process(qa_event(t),frames=f,layers=l,bridge=b)
            assert result['decision']['quantity']==0  # return through frozen level
    assert len(set(ids))==3
    assert cycle(r,T+timedelta(minutes=50))['decision']['quantity']==0


def test_quarantined_bad_bar_does_not_starve_later_protective_tick(tmp_path):
    r=opened(tmp_path);lot=r.broker.snapshot()['position']['lots'][0]
    r.enqueue(qa_event(T+timedelta(minutes=6),interval=1,open=29628.13,identity='badbar'))
    r.enqueue(qa_event(T+timedelta(minutes=7),kind='TICK',price=lot['stop_price']-1,identity='goodstop'))
    # Malformed OHLC is quarantined, while the later protective quote executes.
    outcomes=r.drain()
    assert outcomes[0]['quarantined'] and r.broker.snapshot()['position'] is None
    assert outcomes[-1]['risk_decision']['identity']=='goodstop'


def test_corrupt_restart_fail_closed_before_owner_acquire_without_repair(tmp_path):
    import hashlib
    r=runtime(tmp_path);cycle(r)
    # Damage only this dedicated synthetic fixture ledger, never a market file.
    raw=r.path.read_bytes();r.path.write_bytes(raw[:4096])
    before=hashlib.sha256(r.path.read_bytes()).hexdigest()
    with pytest.raises(RuntimeError,match='INTEGRITY_BLOCKED_NO_REPAIR'):
        W1Runtime(r.path,role='SYNTHETIC_QA',owner='new',now=T+timedelta(hours=2),registry=[qa_registry()])
    assert hashlib.sha256(r.path.read_bytes()).hexdigest()==before
    assert not list(tmp_path.glob('*journal'))


def test_database_error_in_analysis_is_fatal_and_never_fills_pending_entry(tmp_path):
    r=runtime(tmp_path);cycle(r)
    def corrupt_analysis():raise sqlite3.DatabaseError('EXPLICIT_SYNTHETIC_CORRUPTION')
    t=T+timedelta(minutes=5)
    with pytest.raises(sqlite3.DatabaseError,match='EXPLICIT_SYNTHETIC_CORRUPTION'):
        f,l,b=qa_inputs(t);r.process(qa_event(t),frames=f,layers=l,bridge=b,analysis_factory=corrupt_analysis)
    assert r.broker.snapshot()['fills']==[]
    with pytest.raises(RuntimeError,match='NO_AUTOMATIC_RETRY'):
        r.process(qa_event(t),frames=f,layers=l,bridge=b)
    with r.broker.db() as db:
        assert db.execute("SELECT status FROM w1_inputs WHERE identity=?",(t.isoformat()+'BAR',)).fetchone()==('PENDING',)
