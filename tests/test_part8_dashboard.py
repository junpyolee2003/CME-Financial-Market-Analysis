import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import httpx
import pytest
from services.api.app import app
from services.integration import frozen
from services.integration.futures_options import validate_identity, black76, implied_volatility
from services.calendar.service import normalize_event, calendar_payload, CATEGORIES
ROOT=Path(__file__).resolve().parents[1]


def get(path):
    async def request():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
            response=await c.get('/api/v1/'+path)
            assert response.status_code==200
            return response.json()
    return asyncio.run(request())


def test_title_and_runtime_provenance():
    assert app.title=='CME 모의투자 대회용 대시보드'
    models=get('models')
    assert not models['2026_outcomes_used'] and not models['model_fitting_performed']
    assert models['contract_hashes']==frozen.verify_contracts()


@pytest.mark.parametrize('asset',['NQ','GC','SI','CL','NG'])
def test_forecast_and_strategy_contracts(asset):
    f=get(f'assets/{asset}/forecast');s=get(f'assets/{asset}/strategy')
    assert len(f['selected_component_by_target'])==7
    assert f['provenance']['realtime_claim'] is False
    assert set(f['selected_component_by_target'])=={'5D','10D','20D','ME0','ME1','ME2','ME3'}
    for horizon,c in f['selected_component_by_target'].items():
        assert c['expected_price'] is None and c['reference_price'] is None
        assert c['target_session'] is None
        assert 0<=c['probability_return_gt_0']<=1
        if not c['predictive']: assert s['horizon_evidence'][horizon]['strategy_signal'] not in ('LONG','SHORT')
    assert f['selected_component_by_target']['20D']['horizon_label']=='MONTHLY_APPROXIMATION_HORIZON'
    assert s['research_bias']!=s['execution_status']
    assert {'DATA_STALE','REFERENCE_PRICE_PROVIDER_REQUIRED','CONTRACT_SPEC_REQUIRED','ACCOUNT_EQUITY_REQUIRED'}<=set(s['blocker_reasons'])
    assert all(s[k] is None for k in ['trade_action','entry_price','stop_price','base_target_price','extended_target_price','contract_quantity'])
    if asset=='CL': assert s['predictive_horizon_count']==0
    assert get(f'assets/{asset}/risk')['execution_status']==s['execution_status']


def test_freshness_clock_is_current_not_frozen():
    p=frozen.provenance('2026-09-18T00:00:00+00:00','test',datetime(2026,10,4,tzinfo=timezone.utc))
    assert p['calendar_age_days']==16 and p['freshness_status']=='STALE'
    p=frozen.provenance('2026-09-18T00:00:00+00:00','test',datetime(2026,9,19,tzinfo=timezone.utc))
    assert p['freshness_status']=='FRESH'


def test_portfolio_caps_are_governance_and_no_open_risk_invention():
    p=get('portfolio/risk')
    assert [p[k] for k in ['per_trade_risk_budget_fraction','portfolio_total_open_risk_cap_fraction','cluster_open_risk_cap_fraction']]==[.005,.02,.01]
    assert p['executable_open_risk_fraction'] is None


def test_event_dates_unknown_times_dst_and_political_neutrality():
    assert len(CATEGORIES)==8
    unknown=normalize_event({'event_type':'POLITICAL_FISCAL_POLICY','scheduled_date':'2026-11-03','scheduled_at':None})
    assert unknown['scheduled_at'] is None and unknown['scheduled_time_kst'] is None
    assert unknown['display_date']=='2026-11-03' and unknown['political_direction_mapping'] is None
    summer=normalize_event({'scheduled_at':'2026-07-01T08:30:00-04:00','source_timezone':'America/New_York'})
    winter=normalize_event({'scheduled_at':'2026-12-01T08:30:00-05:00','source_timezone':'America/New_York'})
    assert '21:30' in summer['scheduled_time_kst'] and '22:30' in winter['scheduled_time_kst']
    naive=normalize_event({'scheduled_at':'2026-11-03T08:30:00'})
    assert naive['scheduled_at'] is None
    c=calendar_payload()
    assert c['future_schedule_status']=='AUTO_REFRESH_WITH_EXPLICIT_COVERAGE_STATUS'
    assert all(e['consensus'] is None and e['surprise'] is None for e in c['events'])


@pytest.mark.parametrize('asset,valid,invalid',[('NQ','NQZ26','QQQ'),('GC','GCZ26','GLD'),('SI','SILZ26','SLV'),('CL','CLZ26','USO'),('NG','MNGZ26','UNG')])
def test_actual_futures_option_identity_only(asset,valid,invalid):
    validate_identity(asset,valid)
    for substitute in [invalid,'SPY','NDX','UNKNOWN','GC' if asset!='GC' else 'NQ']:
        with pytest.raises(ValueError): validate_identity(asset,substitute)


def test_black76_parity_iv_roundtrip_and_no_observed_claim():
    from math import exp
    c=black76(100,95,.25,.04,.3,'C');p=black76(100,95,.25,.04,.3,'P')
    assert c['price']-p['price']==pytest.approx(exp(-.04*.25)*5)
    assert implied_volatility(c['price'],100,95,.25,.04,'C')==pytest.approx(.3)
    assert c['classification']=='DERIVED' and c['dealer_gamma_sign'] is None
    assert implied_volatility(-1,100,95,.25,.04,'C') is None


def test_topbar_does_not_promote_auxiliary_quotes_to_live():
    p=get('dashboard/topbar')
    assert len(p['quotes'])==5
    assert all(not q['realtime_claim'] and not q['actual_contract'] for q in p['quotes'].values())
    assert all(
        q['value'] is None or q['source_role']=='AUXILIARY_CONTINUOUS_MARKET_CONTEXT'
        for q in p['quotes'].values()
    )
    assert p['regime']['refit_performed'] is False
    assert p['regime']['source_mode']=='OPERATIONAL_HEURISTIC_OVERLAY_NOT_FROZEN_MODEL'
    assert p['frozen_regime_reference']['effective_date'].startswith('2026-09-23')


def test_all_frozen_artifacts_and_runners_unchanged():
    starting='f84de286cdd2208b5f273eabe446ac22ff0ee6c0'
    paths=['analysis/modeling','analysis/strategy/part7','src/part6a','src/part6b','src/part6c','src/part7','scripts/run_part6a.py','scripts/run_part6b.py','scripts/run_part6c.py','scripts/run_part7.py','.gitattributes']
    assert subprocess.run(['git','diff','--quiet',starting,'--',*paths],cwd=ROOT).returncode==0
    assert frozen.verify_contracts()


def test_actual_tick_bars_preserve_gaps_and_reject_unentitled_ticks():
    from dataclasses import replace
    from services.runtime.live_feed import BarBuilder,FuturesTick
    b=BarBuilder();base=datetime(2026,10,2,12,tzinfo=timezone.utc)
    t=FuturesTick('NQ','NQZ26',base,base,100,2,'test_adapter','ENTITLED',600)
    assert b.accept(t) is None
    closed=b.accept(replace(t,event_time=base.replace(minute=5),received_at=base.replace(minute=5),price=102))
    assert closed['open']==closed['close']==100 and closed['volume']==2
    assert len(b.current)==1 and not closed['realtime_claim']
    with pytest.raises(ValueError): BarBuilder().accept(replace(t,entitlement_status='NONE'))
    with pytest.raises(ValueError): BarBuilder().accept(replace(t,contract='QQQ'))
