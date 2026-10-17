"""Synthetic component/isolation and real existing FakeBroker integration QA."""
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
import hashlib
import json
from pathlib import Path
import pytest
from services.trading.core import Bar
from services.trading.bplus.w1.qa import T
from services.trading.bplus.w2.coordinator import ManagedRuntime
from services.trading.bplus.integration.runtime import evaluate, ExecutionSafety
from services.trading.bplus.integration.gold_feed import GoldFeed
from services.trading.bplus.integration.ls_research import normalize_ls, five_minute_bars


def bars(now=T):
    result=[]
    for i in range(60):
        close=29000+(i*i//4)*.25
        result.append(Bar(now-timedelta(minutes=5*(59-i)),close-.25,close+.5,close-.5,close,100+i))
    return result


def news_row(**kw):
    return {'id':'WalterBloomberg-301','sourceId':'WalterBloomberg','externalId':'301',
        'sourceUrl':'https://t.me/WalterBloomberg/301','bodyHash':hashlib.sha256(b'synthetic text').hexdigest(),
        'headline':'CPI actual 3.2% expected 3.0%',
        'publishedAt':(T-timedelta(seconds=15)).isoformat(),
        'receivedAt':(T-timedelta(seconds=14)).isoformat(),
        'classifiedAt':(T-timedelta(seconds=13)).isoformat(),
        'storedAt':(T-timedelta(seconds=12)).isoformat(),
        'assets':['NASDAQ'],'categories':['INFLATION'],'countries':['US'],
        'direction':[{'asset':'NASDAQ','direction':'bullish','confidence':'medium','basis':'synthetic test'}],
        'eventType':'INFLATION','duplicateGroupId':'synthetic-group','revision':0,**kw}


def snapshot():
    feed=GoldFeed(clock=lambda:T-timedelta(seconds=5));feed.ingest([news_row()])
    return feed.snapshot(T.isoformat())


@pytest.mark.parametrize('news',[None,{'state':'SOURCE_ERROR','events':[]},{'state':'UNAVAILABLE_OR_STALE','events':[]}])
def test_price_calculation_independent_of_optional_news_and_model(news):
    r=evaluate(bars(),contract='MNQZ26',asof=T.isoformat(),news=news)
    assert r['DATA_HEALTH']['price_processed']
    assert r['STRATEGY_READINESS']['PRICE_TECHNICAL']['calculation_enabled']
    assert len(r['price_candidates'])>0 and r['proposal']
    assert not r['STRATEGY_READINESS']['PRICE_NEWS_CONFIRMATION']['calculation_enabled']
    assert not r['external_order_permitted']


def test_news_normal_and_unapproved_model_are_separate_states():
    r=evaluate(bars(),contract='MNQZ26',asof=T.isoformat(),news=snapshot(),
        model={'loaded':True,'inputs_complete':True,'performance_approved':False,'version':'frozen-existing'})
    assert r['STRATEGY_READINESS']['PRICE_NEWS_CONFIRMATION']['calculation_enabled']
    assert r['MODEL_READINESS']['research_calculation_allowed']
    assert not r['MODEL_READINESS']['performance_approved']
    assert r['proposal']['news_confirmed'] and not r['execution_permitted']


@pytest.mark.parametrize('mode',['RESEARCH','BACKTEST','OFFLINE_PAPER','DEMO','LIVE'])
def test_environment_never_grants_external_transport(mode):
    r=evaluate(bars(),contract='MNQZ26',asof=T.isoformat(),mode=mode,
        safety=ExecutionSafety(True,True,True,True,True,True))
    assert r['DATA_HEALTH']['price_processed']
    assert not r['external_order_permitted'] and not r['execution_permitted']
    assert r['offline_fake_order_eligible'] is (mode=='OFFLINE_PAPER')


@pytest.mark.parametrize('field',['ledger_integrity','owner_fence','orders_known','position_reconciled','loss_limit_ok','protection_ok','duplicate_request'])
def test_safety_failures_block_only_orders_not_analysis(field):
    safe=ExecutionSafety(True,True,True,True,True,True)
    safe=replace(safe,**{field:field=='duplicate_request'})
    r=evaluate(bars(),contract='MNQZ26',asof=T.isoformat(),mode='OFFLINE_PAPER',safety=safe)
    assert r['STRATEGY_READINESS']['PRICE_TECHNICAL']['calculation_enabled']
    assert not r['offline_fake_order_eligible'] and r['EXECUTION_SAFETY']['new_order_blockers']


def test_actual_price_corruption_is_isolated_from_news():
    history=bars();history[-1]=replace(history[-1],close=history[-1].close+.1)
    r=evaluate(history,contract='MNQZ26',asof=T.isoformat(),news=snapshot())
    assert not r['DATA_HEALTH']['price_processed']
    assert r['DATA_HEALTH']['news_state']=='AVAILABLE'
    assert not r['STRATEGY_READINESS']['PRICE_TECHNICAL']['calculation_enabled']


def test_feed_measures_bridge_receipt_deduplicates_and_extracts_numeric():
    feed=GoldFeed(clock=lambda:T);row=news_row();raw=deepcopy(row)
    assert feed.ingest([row])['added']==1
    assert feed.ingest([row,dict(row,exportedAt=T.isoformat())])['added']==0
    assert row==raw
    assert feed.snapshot((T-timedelta(seconds=1)).isoformat())['state']!='AVAILABLE'
    s=feed.snapshot(T.isoformat());assert len(s['events'])==1
    assert s['numeric'][0]['analysis']['surprise']==pytest.approx(.2)
    assert s['numeric'][0]['text_scope']=='HEADLINE_ONLY'
    assert s['events'][0]['available_at']==T.isoformat()


def test_correction_is_asof_and_replaces_message_without_double_count():
    clock=[T-timedelta(seconds=5)];feed=GoldFeed(clock=lambda:clock[0]);feed.ingest([news_row()])
    clock[0]=T+timedelta(seconds=3)
    corrected=news_row(revision=1,correctedAt=(T+timedelta(seconds=2)).isoformat(),
        bodyHash='b'*64,headline='CPI actual 3.1% expected 3.0%')
    feed.ingest([corrected])
    assert feed.snapshot(T.isoformat())['numeric'][0]['analysis']['actual']==3.2
    s=feed.snapshot(clock[0].isoformat());assert len(s['numeric'])==1
    assert s['numeric'][0]['analysis']['actual']==3.1


def test_feed_error_retry_is_bounded_and_recovery_only_changes_news():
    feed=GoldFeed(clock=lambda:T)
    def broken():raise OSError('provider unavailable')
    feed.refresh(broken,attempts=2);assert feed.attempts==2 and feed.state=='SOURCE_ERROR'
    r=evaluate(bars(),contract='MNQZ26',asof=T.isoformat(),news=feed.snapshot(T.isoformat()))
    assert r['STRATEGY_READINESS']['PRICE_TECHNICAL']['calculation_enabled']
    feed.refresh(lambda:[news_row()]);assert feed.snapshot(T.isoformat())['state']=='AVAILABLE'
    assert len(feed.transitions)>=2


def test_late_future_missing_and_conflicting_news_never_create_signal():
    feed=GoldFeed(clock=lambda:T)
    feed.ingest([news_row(),news_row(bodyHash='c'*64),news_row(externalId='302',
        sourceUrl='https://t.me/WalterBloomberg/302',publishedAt=(T+timedelta(seconds=1)).isoformat())])
    s=feed.snapshot(T.isoformat());assert s['state']!='AVAILABLE' and s['conflicts']==1
    feed=GoldFeed(clock=lambda:T)
    feed.ingest([news_row(publishedAt=(T-timedelta(hours=1)).isoformat())])
    assert feed.snapshot(T.isoformat())['state']!='AVAILABLE'


def raw_rows(count=10):
    from zoneinfo import ZoneInfo
    return [{'symbol':'MNQZ26','provider_local_label':(T-timedelta(minutes=count-i)).astimezone(ZoneInfo('America/Chicago')).strftime('%Y%m%d%H%M%S'),
        'open':'29000','high':'29001','low':'28999','close':'29000','volume':'10',
        'source_received_at_utc':T.isoformat(),'quarantined':False} for i in range(count)]


def test_ls_chicago_end_policy_preserves_raw_and_actual_receipt():
    records=raw_rows();original=deepcopy(records)
    r=normalize_ls(records,contract='MNQZ26',asof=T.isoformat())
    assert len(r['rows'])==10 and not r['quarantined'] and records==original
    assert all(x['available_at_utc']==T.isoformat() and x['raw']==records[i] for i,x in enumerate(r['rows']))
    assert len(five_minute_bars(r['rows'],asof=T.isoformat()))==1
    assert five_minute_bars(r['rows'],asof=(T-timedelta(seconds=1)).isoformat())==()


@pytest.mark.parametrize('label',['20260308023000','20261101013000'])
def test_ls_dst_ambiguity_and_nonexistent_time_are_quarantined(label):
    rows=raw_rows(1);rows[0]['provider_local_label']=label
    rows[0]['source_received_at_utc']='2026-12-01T00:00:00Z'
    r=normalize_ls(rows,contract='MNQZ26',asof='2026-12-01T00:00:00Z')
    assert not r['rows'] and 'DST_' in r['quarantined'][0]['reason']


def test_opposed_news_disables_only_joint_confirmation():
    feed=GoldFeed(clock=lambda:T)
    feed.ingest([news_row(direction=[{'asset':'NASDAQ','direction':'bearish','confidence':'medium','basis':'synthetic'}])])
    r=evaluate(bars(),contract='MNQZ26',asof=T.isoformat(),news=feed.snapshot(T.isoformat()))
    assert r['STRATEGY_READINESS']['PRICE_TECHNICAL']['candidate_count']>0
    assert r['STRATEGY_READINESS']['PRICE_NEWS_CONFIRMATION']['candidate_count']==0
    assert r['proposal'] and not r['proposal']['news_confirmed']


def test_existing_frozen_model_inference_without_performance_approval():
    from services.trading.bplus.integration.models import analyze_frozen
    cases=json.loads(Path('docs/competition2026/core_ml_pg_fixture.json').read_text())['cases']
    case=next(iter(cases.values()));before=deepcopy(case['bundle'])
    model=analyze_frozen(case['bundle'],case['features'])
    r=evaluate(bars(),contract='MNQZ26',asof=T.isoformat(),model=model)
    assert r['MODEL_READINESS']['new_inference_executed']
    assert not r['MODEL_READINESS']['performance_approved'] and not r['execution_permitted']
    assert case['bundle']==before


def test_news_cannot_mutate_frozen_model_or_grant_approval():
    r=evaluate(bars(),contract='MNQZ26',asof=T.isoformat(),news=snapshot(),
        model={'loaded':False,'inputs_complete':False,'performance_approved':False})
    assert not r['STRATEGY_READINESS']['FROZEN_MODEL']['calculation_enabled']
    assert r['STRATEGY_READINESS']['PRICE_TECHNICAL']['calculation_enabled']
    assert r['approved_models']==0


def test_future_model_forecast_isolated_from_price_strategy():
    model={'loaded':True,'inputs_complete':True,'forecast':{'decision_time_utc':(T+timedelta(seconds=1)).isoformat()}}
    r=evaluate(bars(),contract='MNQZ26',asof=T.isoformat(),model=model)
    assert not r['STRATEGY_READINESS']['FROZEN_MODEL']['calculation_enabled']
    assert r['STRATEGY_READINESS']['PRICE_TECHNICAL']['calculation_enabled']


@pytest.mark.parametrize('change',['ohlc','conflict','future','reverse','missing','boolean','gap'])
def test_ls_bad_rows_or_incomplete_frames_are_quarantined(change):
    rows=raw_rows()
    if change=='ohlc':rows[4]['high']='1'
    if change=='conflict':rows.insert(5,dict(rows[4],close='29000.25'))
    if change=='future':rows[4]['source_received_at_utc']=(T+timedelta(seconds=1)).isoformat()
    if change=='reverse':rows[4],rows[5]=rows[5],rows[4]
    if change=='missing':rows[4].pop('volume')
    if change=='boolean':rows[4]['close']=True
    if change=='gap':rows.pop(4)
    r=normalize_ls(rows,contract='MNQZ26',asof=T.isoformat())
    assert len(r['rows'])<10
    assert r['quarantined'] or change=='gap'


def engine(tmp_path):
    return ManagedRuntime(tmp_path/'research.sqlite3',role='RETROSPECTIVE',owner='research',
                          now=T,initialize=True,lease_seconds=3600).engine


def test_engine_fake_order_uses_existing_sizing_and_persistent_idempotency(tmp_path):
    e=engine(tmp_path)
    first=e.research_cycle(T,bars(),mode='OFFLINE_PAPER',offline_submit=True,request_id='req-1')
    assert first['fake_order_status']=='ACKNOWLEDGED' and first['fake_order_quantity']>=1
    assert e.research_cycle(T,bars(),mode='OFFLINE_PAPER',offline_submit=True,request_id='req-1')==first
    assert len(e.broker.snapshot()['orders'])==1
    with pytest.raises(ValueError,match='PAYLOAD_CONFLICT'):
        e.research_cycle(T,bars(),mode='OFFLINE_PAPER',news=snapshot(),offline_submit=True,request_id='req-1')
    assert not first['external_order_permitted']


@pytest.mark.parametrize('case',['unknown','mismatch','loss','stale_fence','ledger_missing'])
def test_existing_broker_safety_blocks_fake_order_but_price_evaluation_survives(tmp_path,case):
    e=engine(tmp_path);b=e.broker
    if case=='unknown':
        c={'contract':'MNQZ26','side':'LONG','entry_reference':29628.,'stop_points':20.,'target_points':40.,
           'setup_id':'u','signal_id':'u','strategy_id':'QA','version':'QA'}
        b.submit_bplus(c,1,T,.001,behavior='UNKNOWN')
    if case=='mismatch':
        with b.db() as db:b.set(db,'broker_connected',False)
    if case=='loss':
        with b.db() as db:b.set(db,'cash',89999.)
        b.on_tick(29000,T)
    if case=='stale_fence':
        with b.db() as db:db.execute('UPDATE bplus_lease SET fence=fence+1')
    if case=='ledger_missing':Path(b.path).rename(tmp_path/'preserved.sqlite3')
    r=e.research_cycle(T,bars(),mode='OFFLINE_PAPER',offline_submit=True,request_id='blocked')
    assert r['STRATEGY_READINESS']['PRICE_TECHNICAL']['calculation_enabled']
    assert r['fake_order_quantity']==0 and not r['offline_fake_order_eligible']
    if case=='ledger_missing':assert not Path(b.path).exists()


def test_live_mode_cannot_reuse_offline_submit_or_create_orders(tmp_path):
    e=engine(tmp_path)
    with pytest.raises(ValueError):e.research_cycle(T,bars(),mode='LIVE',offline_submit=True,request_id='live')
    r=e.research_cycle(T,bars(),mode='LIVE')
    assert r['STRATEGY_READINESS']['PRICE_TECHNICAL']['calculation_enabled']
    assert not e.broker.snapshot()['orders'] and not r['execution_permitted']
