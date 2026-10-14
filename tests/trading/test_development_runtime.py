from dataclasses import replace
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from services.trading.core import Bar,Signal,RiskPolicy,StrategyConfig
from services.trading.controls import ActivationEvidence,LockedCompetitionBroker,broker_mutation_blockers
from services.trading.data import DatasetIdentity,MacroObservation,asof_macro,aggregate_1m,BarArchive,regular_session_open
from services.trading.ledger import OrderLedger
from services.trading.paper import FakeBroker,PaperCoordinator,ProcessOwner
from services.trading.portable import validate_decision
from services.trading.research import walk_forward_splits,select_strategy,train_predictor
from fastapi import FastAPI
from services.api.trading import router
app=FastAPI()
app.include_router(router)
UTC=timezone.utc
T=datetime(2026,10,15,0,5,tzinfo=UTC)

def fixture_bars(n=210):
    return [Bar(T+timedelta(minutes=5*i),30000+i*3-1,30000+i*3+2,30000+i*3-2,30000+i*3) for i in range(n)]

def setup_paper(tmp_path):
    broker=FakeBroker(tmp_path/'paper.sqlite3')
    ledger=OrderLedger(tmp_path/'intents.sqlite3')
    return broker,ledger,PaperCoordinator(broker,ledger)

def signal(t=T,stop=10,target=20):
    return Signal('LONG',t,'TEST_ONLY',1,stop,target)

@pytest.mark.parametrize('method',['submit','cancel','modify','flatten'])
def test_external_mutations_permanently_locked(method):
    with pytest.raises(PermissionError):getattr(LockedCompetitionBroker(),method)()

def test_date_never_self_arms():
    before=datetime(2026,10,18,14,59,tzinfo=UTC)
    after=before+timedelta(minutes=1)
    all_verified=ActivationEvidence(*([True]*8))
    assert 'PREOPEN_ORDER_EMBARGO' in broker_mutation_blockers(before,all_verified)
    assert 'PREOPEN_ORDER_EMBARGO' not in broker_mutation_blockers(after)
    assert 'EXPLICIT_USER_APPROVAL_REQUIRED' in broker_mutation_blockers(after)
    assert 'COMPETITION_ENDED' in broker_mutation_blockers(datetime(2026,11,14,tzinfo=UTC),all_verified)

@pytest.mark.parametrize('kwargs',[{'max_contracts':2},{'max_risk_per_trade_fraction':0.003},
 {'max_daily_loss_fraction':0.02},{'max_quote_age_seconds':91},{'max_contracts':True}])
def test_risk_limits_cannot_expand(kwargs):
    with pytest.raises(ValueError):RiskPolicy(**kwargs)

def test_archive_identity_dedup_and_conflict_rollback(tmp_path):
    identity=DatasetIdentity('MNQZ26','FIXTURE','SYNTHETIC_TEST_ONLY',5,T.isoformat())
    archive=BarArchive(tmp_path/'bars.sqlite3');bars=fixture_bars(3)
    archive.append(bars,identity);archive.append(bars,identity)
    assert len(archive.read(identity))==3
    with pytest.raises(ValueError):archive.append([replace(bars[-1],close=bars[-1].close+1)],identity)
    assert archive.read(identity)==bars
    proxy=replace(identity,source_role='AUXILIARY_CONTINUOUS_MARKET_CONTEXT')
    assert archive.read(proxy)==[]

def test_complete_aggregation_no_missing_interpolation():
    one=[Bar(datetime(2026,10,15,0,1,tzinfo=UTC)+timedelta(minutes=i),100,101,99,100,1) for i in range(10)]
    assert len(aggregate_1m(one))==2
    assert aggregate_1m(one)[0].volume==5
    assert len(aggregate_1m(one[:2]+one[3:]))==1

def test_macro_release_and_availability_are_pit():
    one=MacroObservation('VIX',20,T-timedelta(days=1),T,T+timedelta(minutes=5),'first-release',True)
    revised=replace(one,value=99,available_at_utc=T+timedelta(days=1),revision='revised')
    assert asof_macro([one,revised],T)=={}
    assert asof_macro([one,revised],T+timedelta(minutes=5))=={'VIX':20}
    assert asof_macro([replace(one,pit_verified=False)],T+timedelta(days=2))=={}

def test_session_dst_and_unknown_holidays_block():
    # Chicago 16:30 maintenance shifts its UTC hour when DST ends.
    assert not regular_session_open(datetime(2026,10,30,21,30,tzinfo=UTC),True)
    assert not regular_session_open(datetime(2026,11,6,22,30,tzinfo=UTC),True)
    assert regular_session_open(datetime(2026,11,6,21,30,tzinfo=UTC),True)
    assert not regular_session_open(T,False)

def test_paper_next_open_oco_stop_first_and_duplicate(tmp_path):
    broker,ledger,coordinator=setup_paper(tmp_path)
    assert coordinator.submit('test-intent-1','MNQZ26',signal(),30000)=='ACKNOWLEDGED'
    assert coordinator.submit('test-intent-1','MNQZ26',signal(),30000)=='DUPLICATE_OR_OUTSTANDING'
    broker.on_bar(Bar(T+timedelta(minutes=5),30000,30030,29980,30010))
    assert coordinator.reconcile()
    result=broker.snapshot()
    closed=next(e for e in result['events'] if e['kind']=='POSITION_CLOSED')
    assert closed['reason']=='STOP_FIRST_OR_GAP'
    assert closed['net_pnl_usd']==-22.5
    assert result['position'] is None
    assert ledger.outstanding()==[]

def test_restart_restores_position_and_protection(tmp_path):
    broker,ledger,c=setup_paper(tmp_path)
    c.submit('restart-intent','MNQZ26',signal(),30000)
    broker.on_bar(Bar(T+timedelta(minutes=5),30000,30002,29999,30001))
    restored=FakeBroker(tmp_path/'paper.sqlite3')
    assert PaperCoordinator(restored,ledger).reconcile()
    assert restored.snapshot()['position']['protective_oco_active'] is True
    assert PaperCoordinator(restored,ledger).submit('another-intent','MNQZ26',signal(T+timedelta(minutes=5)),30001)=='REJECTED'

def test_unknown_does_not_retransmit_on_restart(tmp_path):
    broker,ledger,c=setup_paper(tmp_path)
    assert c.submit('unknown-intent','MNQZ26',signal(),30000,'UNKNOWN')=='UNKNOWN'
    restarted=PaperCoordinator(FakeBroker(tmp_path/'paper.sqlite3'),ledger)
    assert not restarted.reconcile()
    assert restarted.submit('new-intent','MNQZ26',signal(),30000)=='BLOCKED'
    assert len(broker.snapshot()['orders'])==1

def test_crash_after_send_before_broker_halts(tmp_path):
    broker,ledger,c=setup_paper(tmp_path)
    ledger.prepare('crash-intent','MNQZ26','LONG',1);ledger.transition('crash-intent','SENT')
    assert not c.reconcile()
    assert ledger.outstanding()==[('crash-intent','UNKNOWN')]
    assert broker.snapshot()['state']['halted']

def test_gap_and_daily_loss_halt_new_entries(tmp_path):
    broker,ledger,c=setup_paper(tmp_path)
    c.submit('gap-intent','MNQZ26',signal(),30000)
    broker.on_bar(Bar(T+timedelta(minutes=5),30000,30002,29999,30001));c.reconcile()
    broker.on_bar(Bar(T+timedelta(minutes=10),29000,29002,28990,29001))
    assert broker.snapshot()['state']['halt_reason']=='LOSS_LIMIT_REACHED'
    assert broker.snapshot()['equity_usd']<99000

def test_kill_persists_and_single_writer(tmp_path):
    broker,ledger,c=setup_paper(tmp_path)
    c.submit('cancel-intent','MNQZ26',signal(),30000);broker.halt()
    assert c.reconcile() and ledger.outstanding()==[]
    assert FakeBroker(tmp_path/'paper.sqlite3').snapshot()['state']['halted']
    with ProcessOwner(tmp_path/'owner.lock'):
        with pytest.raises(RuntimeError):ProcessOwner(tmp_path/'owner.lock')
    with ProcessOwner(tmp_path/'owner.lock'):pass

def test_coordinator_rejects_non_fake_or_subclass(tmp_path):
    class PretendBroker(FakeBroker):pass
    with pytest.raises(TypeError):PaperCoordinator(PretendBroker(tmp_path/'other.sqlite3'),OrderLedger(tmp_path/'ledger.sqlite3'))

def test_portable_rejects_nan_bad_dates_and_future_data():
    value=json.loads(Path('docs/competition2026/decision.example.NO_TRADE.json').read_text())
    validate_decision(value)
    value['decision_at_utc']='not-a-date'
    with pytest.raises(Exception):validate_decision(value)
    value['decision_at_utc']=T.isoformat();value['market_data']['price']=float('nan')
    with pytest.raises(ValueError):validate_decision(value)
    value['market_data']['price']=30000;value['market_data']['quote_at_utc']=(T+timedelta(seconds=1)).isoformat()
    with pytest.raises(ValueError):validate_decision(value)

def test_no_candidate_is_a_release_and_holdout_is_purged():
    splits,holdout=walk_forward_splits(2000)
    assert all(train<start<end<=holdout for train,start,end in splits)
    assert select_strategy([{'approved_release':False}], 'trend','PASS',True)['side']=='FLAT'
    with pytest.raises(ValueError):walk_forward_splits(180)

def test_model_fit_ignores_future_labels():
    original=fixture_bars(1100)
    changed=original[:900]+[replace(b,open=b.open+100,high=b.high+100,low=b.low+100,close=b.close+100) for b in original[900:]]
    fn1=train_predictor(original,850,'ridge');fn2=train_predictor(changed,850,'ridge')
    assert fn1(original[100:900],StrategyConfig())==fn2(original[100:900],StrategyConfig())

def test_monitor_auth_no_activation_no_broker_secrets(tmp_path,monkeypatch):
    monkeypatch.setenv('MNQ_PAPER_STATE_DIR',str(tmp_path));monkeypatch.setenv('LS_DEMO_APP_SECRET','SHOULD_NEVER_LEAK')
    client=TestClient(app)
    value=client.get('/api/v1/trading/status')
    assert value.status_code==200 and value.json()['broker_mutations_enabled'] is False
    assert 'SHOULD_NEVER_LEAK' not in value.text
    assert client.post('/api/v1/trading/control/halt').status_code==403
    assert client.post('/api/v1/trading/control/activate').status_code==404
    FakeBroker(tmp_path/'paper.sqlite3')
    token='test-control-'+'x'*40;monkeypatch.setenv('MNQ_CONTROL_TOKEN',token)
    assert client.post('/api/v1/trading/control/halt',headers={'Authorization':'Bearer '+token}).json()['halted']
    assert client.get('/api/v1/trading/status').json()['status']=='HALTED'

def test_live_tick_contract_entitlement_dedup_and_missing_minutes():
    from services.trading.feed import Tick,MinuteBuilder
    builder=MinuteBuilder('MNQZ26')
    first=Tick('MNQZ26',T,T,30000,1,'tick-1','FAKE_VERIFICATION',
               'ACTUAL_CME_CONTRACT_REALTIME',True,True)
    assert builder.accept(first) is None
    assert builder.accept(first) is None
    assert builder.accept(replace(first,event_id='tick-2',event_at_utc=T+timedelta(minutes=3),
                                  received_at_utc=T+timedelta(minutes=3))).volume==1
    with pytest.raises(ValueError):builder.accept(replace(first,event_id='tick-3',source_role='REALTIME_TRADFI_PROXY_NOT_CME'))
    with pytest.raises(ValueError):builder.accept(replace(first,event_id='tick-4',timestamp_verified=False))

def test_pagination_consistent_identity_and_overlap_archive(tmp_path):
    import asyncio
    from services.trading.feed import archive_history
    identity=DatasetIdentity('MNQZ26','FIXTURE','SYNTHETIC_TEST_ONLY',5,T.isoformat())
    candles=fixture_bars(3)
    async def fetch(cursor):
        return {'identity':identity,'bars':candles[:2] if cursor is None else candles[1:],
                'next_cursor':'page-2' if cursor is None else None}
    archive=BarArchive(tmp_path/'archive.sqlite3')
    result=asyncio.run(archive_history(fetch,identity,archive,min_interval_seconds=0))
    assert result['pages']==2 and result['received_rows']==4 and result['retained_rows']==3

def test_contract_expiry_and_margin_are_independent_blocks():
    from services.trading.data import ContractLifecycle
    lifecycle=ContractLifecycle('MNQZ26',T+timedelta(days=60),T,True,'CME',margin_usd=2500)
    assert lifecycle.entry_blockers(T)==()
    assert 'EXPIRY_OR_ROLL_REVIEW_REQUIRED' in replace(lifecycle,last_trade_at_utc=T+timedelta(hours=5)).entry_blockers(T)
    assert 'MARGIN_NOT_VERIFIED' in replace(lifecycle,margin_usd=None).entry_blockers(T)

def test_orphaned_position_needs_order_reconciliation(tmp_path):
    broker,ledger,c=setup_paper(tmp_path)
    c.submit('orphan-intent','MNQZ26',signal(),30000)
    broker.on_bar(Bar(T+timedelta(minutes=5),30000,30002,29999,30001));c.reconcile()
    empty_ledger=OrderLedger(tmp_path/'empty-ledger.sqlite3')
    assert not PaperCoordinator(broker,empty_ledger).reconcile()
    assert broker.snapshot()['state']['halted']

def test_marked_mdd_includes_open_loss():
    from services.trading.backtest import run_backtest
    bars=[Bar(T+timedelta(minutes=5*i),30000,30001,29999,30000) for i in range(214)]
    bars[211]=Bar(bars[211].close_time,30000,30001,29970,29975)
    def forced(history,cfg):return Signal('LONG',history[-1].close_time,'FIXTURE',1,100,100)
    result=run_backtest(bars,signal_fn=forced)
    assert result['max_drawdown_fraction']>0.0005
    assert result['max_drawdown_fraction']>result['max_closed_equity_drawdown_fraction']

def test_shadow_selector_never_routes_a_broker_order():
    from services.trading.selection import shadow_guard
    candidate={'side':'LONG','quantity':1,'stop_distance_points':10,'target_distance_points':20}
    approved={'strategy_id':'baseline','revision':'v1','approved_release':True,'backtest_status':'PASSED_OOS',
              'source_role':'ACTUAL_CME_CONTRACT_DELAYED_HISTORY','validated_regimes':['trend'],'expected_net_edge_usd':10}
    params={'registry':[approved],'regime':'trend','event_gate':'PASS','data_ready':True,'mode':'FAKE_PAPER',
            'fake_broker_verified':True,'single_owner':True,'positions_reconciled':True,'orders_reconciled':True,
            'protection_verified':True,'halted':False,'open_positions':0,'working_orders':0,
            'equity_usd':100000,'session_start_equity_usd':100000,'realized_pnl_usd':0,'unrealized_pnl_usd':0}
    assert shadow_guard(candidate,params)['risk_allowed_for_fake_only']
    assert shadow_guard(candidate,params)['execution_permitted'] is False
    assert shadow_guard(candidate,{**params,'mode':'COMPETITION_DEMO'})['quantity']==0
    assert shadow_guard(candidate,{**params,'event_gate':'BLOCK'})['quantity']==0
    assert shadow_guard(candidate,{**params,'registry':[]})['quantity']==0
    assert shadow_guard(candidate,{**params,'realized_pnl_usd':-1000})['quantity']==0
