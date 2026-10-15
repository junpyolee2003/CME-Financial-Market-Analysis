import asyncio
from datetime import datetime, timedelta, timezone
from hashlib import sha1
import json
from pathlib import Path
import httpx
import pandas as pd
import pytest
from services.runtime.store import RuntimeStateStore
from services.runtime.providers import FREDAdapter
from services.axis1.news import ingest, state, parse_public_page
from services.axis1.operational import analyze
from services.axis1.validation import released_feature
from services.api.app import app

NOW=datetime(2026,10,15,2,tzinfo=timezone.utc)


def test_corrupt_state_isolated_and_nonfinite_rejected(tmp_path):
    s=RuntimeStateStore(tmp_path)
    p=s.path('fred','BROKEN');p.parent.mkdir();p.write_text('{broken')
    s.write('fred','GOOD',{'value':1})
    assert s.read('fred','BROKEN') is None
    assert s.list_provider('fred')==[{'value':1}]
    with pytest.raises(ValueError):s.write('fred','GOOD',{'value':float('nan')})
    assert s.read('fred','GOOD')=={'value':1}


def test_future_release_excluded_but_query_vintage_not_release():
    from services.runtime.clocks import available
    assert not available({'released_at':'2026-10-16T00:00:00Z'},NOW)
    assert not available({'available_at':'2026-10-16T00:00:00Z'},NOW)
    # FRED realtime_start for final values is the requested real-time period.
    assert available({'realtime_start':'2026-10-15'},NOW)
    assert not available({'realtime_start':'2026-10-15','vintage_is_release_day':True},NOW)
    row=FREDAdapter.normalize('X',{'observations':[{'date':'2026-10-14','value':'1'},{'date':'2026-10-15','value':'NaN'},{'date':'garbage','value':'2'}]})
    assert len(row['observations'])==1
    assert row['released_at'] is None


def test_original_release_date_delays_monthly_value_without_looking_ahead():
    frame=pd.DataFrame({'date':['2025-01-01','2026-01-01','2026-02-01'],
                        'value':[100,110,900], 'realtime_start':['2025-02-15','2026-02-15','2026-03-15']})
    r=released_feature(frame,yoy=True)
    assert r.iloc[1]['available_at']==pd.Timestamp('2026-02-16')
    assert r.iloc[1]['value']==pytest.approx(.1)
    assert pd.isna(r.iloc[2]['value'])  # missing exact Feb prior-year base


def test_news_unifies_case_duplicates_but_preserves_distinct_prints(tmp_path):
    s=RuntimeStateStore(tmp_path)
    def e(source,text):return {'channel':source,'text':text,'published_at':NOW.isoformat()}
    result=ingest([e('FinancialJuice','US CPI actual 3.2%'), e('financialjuice','US CPI actual 3.2%'),
                   e('WalterBloomberg','US CPI actual 3.2%'), e('marketfeed','US CPI expected 3.2%'),
                   e('marketfeed','US CPI actual 3.1%'),e('marketfeed','US CPI not 3.2%')],s,NOW)
    assert result['accepted']==4
    rows=state(s,NOW)['events'];assert len(rows)==4
    assert len(next(x for x in rows if x['text']=='US CPI actual 3.2%')['source_links'])==2
    assert state(s,NOW)['status']=='UNKNOWN_COVERAGE'
    assert not state(s,NOW)['send_enabled']


def test_news_rejects_future_and_no_timestamp(tmp_path):
    s=RuntimeStateStore(tmp_path)
    r=ingest([{'source':'marketfeed','text':'CPI'}, {'source':'marketfeed','text':'CPI','timestamp':(NOW+timedelta(days=1)).isoformat()}],s,NOW)
    assert r=={'accepted':0,'rejected':2}


def test_public_feed_parser_binds_each_text_to_its_own_time():
    page='<div class="tgme_widget_message_wrap"><div class="tgme_widget_message_text js-message_text">CPI &amp; rates</div><time datetime="2026-10-15T01:00:00Z"></time></div>'
    assert parse_public_page(page,'financialjuice')[0]['text']=='CPI & rates'
    with pytest.raises(ValueError):parse_public_page('<html>sign in</html>','financialjuice')


def test_empty_runtime_does_not_use_frozen_forecast_as_latest(tmp_path,monkeypatch):
    monkeypatch.setenv('DASHBOARD_PROVIDER_STATE_DIR',str(tmp_path))
    p=analyze(RuntimeStateStore(tmp_path),NOW)
    assert p['status']=='INSUFFICIENT_CORE_INPUTS'
    assert p['forecast_probability'] is None and p['forecast_return'] is None
    assert p['market_conclusion'] is None and p['confidence'] is None
    assert p['validation']['adopted'] is False
    assert all(x['momentum_20_sessions'] is None for x in p['markets'])
    assert p['news']['status']=='UNKNOWN_COVERAGE'


def test_today_incomplete_bar_and_old_repoll_not_promoted(tmp_path,monkeypatch):
    monkeypatch.setenv('DASHBOARD_PROVIDER_STATE_DIR',str(tmp_path))
    s=RuntimeStateStore(tmp_path)
    bars=[{'event_time':(NOW-timedelta(days=25-i)).isoformat(),'close':100+i} for i in range(26)]
    s.write('market','NQ_AUTO_AUX',{'source_role':'AUXILIARY_CONTINUOUS_MARKET_CONTEXT','source_timestamp':NOW.isoformat(),'last_successful_update':NOW.isoformat(),'bars':bars})
    r=analyze(s,NOW)['markets'][0]
    assert r['observed_at'][:10]=='2026-10-14'
    assert r['momentum_20_sessions']==pytest.approx(124/104-1)
    old=s.read('market','NQ_AUTO_AUX');old['bars']=[{**b,'event_time':(datetime.fromisoformat(b['event_time'])-timedelta(days=30)).isoformat()} for b in bars];s.write('market','NQ_AUTO_AUX',old)
    assert analyze(s,NOW)['markets'][0]['status']=='UNAVAILABLE_OR_STALE'


def test_read_only_axis1_api_and_evidence(tmp_path,monkeypatch):
    monkeypatch.setenv('DASHBOARD_PROVIDER_STATE_DIR',str(tmp_path))
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
            for endpoint in ('nq','news','evidence?asset=GC'):
                r=await c.get('/api/v1/axis1/'+endpoint)
                assert r.status_code==200 and r.json()['execution_permitted'] is False
            r=await c.post('/api/v1/axis1/news',json={})
            assert r.status_code==405
            assert (await c.get('/api/v1/axis1/evidence/../../etc/passwd')).status_code==404
    asyncio.run(run())


def test_regime_missing_record_time_not_fabricated(monkeypatch):
    from services.runtime.regime import normalize_operational_summary
    monkeypatch.setattr('services.runtime.regime.operational_input_blockers',lambda:{})
    assert normalize_operational_summary({'latest':{}},refresh_status='SUCCESS')['recorded_at'] is None


def test_current_regime_requires_verified_frozen_sample(tmp_path,monkeypatch):
    from services.integration.live_analysis import operational_regime_overlay
    now=datetime.now(timezone.utc)
    monkeypatch.setenv('DASHBOARD_PROVIDER_STATE_DIR',str(tmp_path))
    monkeypatch.setattr('services.runtime.regime.operational_input_blockers',lambda:{})
    s=RuntimeStateStore(tmp_path)
    row={'final_regime':'Reflation_Recovery','refresh_status':'SUCCESS','freshness_status':'CURRENT_SCHEDULED','effective_date':now.date().isoformat(),'recorded_at':now.isoformat(),'baseline_verified':False,'calibration_sample_unchanged':True}
    s.write('regime','CURRENT_OPERATIONAL_REGIME',row)
    assert operational_regime_overlay()['freshness_status']=='STALE'
    row['baseline_verified']=True;s.write('regime','CURRENT_OPERATIONAL_REGIME',row)
    assert operational_regime_overlay()['freshness_status']=='CURRENT_SCHEDULED'
    row['effective_date']='2025-01-01';s.write('regime','CURRENT_OPERATIONAL_REGIME',row)
    assert operational_regime_overlay()['freshness_status']=='STALE'


def test_pinned_evidence_digest_and_bounded_csv():
    from services.axis1.evidence import catalog,detail
    rows=catalog('GC')['files']
    r=next(x for x in rows if x['original_path'].endswith('regime_summary.csv'))
    result=detail(r['blob_sha'],limit=10000)
    assert result['status']=='VERIFIED_PINNED_BLOB'
    assert len(result['content']['rows'])<=100
    with pytest.raises(KeyError):detail('../../etc/passwd')


def test_real_data_study_reproduces_holdout_errors_and_purges_labels():
    from services.axis1.validation import evaluate, ROOT
    saved=json.loads((ROOT/'analysis/operational/nq_v1/validation.json').read_text())
    actual=evaluate()
    assert actual['holdout']['candidate']['mse']==pytest.approx(saved['holdout']['candidate']['mse'], rel=1e-7)
    assert actual['input_sha256']==saved['input_sha256']
    assert not actual['adopted'] and not actual['baseline_improvement_gate']
    assert actual['holdout']['candidate']['n']>100
    for row in actual['walk_forward']:
        assert row['train_last_label']<row['test_first']


def test_malformed_provider_payload_retains_last_good(tmp_path):
    from services.runtime.update_manager import UpdateManager
    s=RuntimeStateStore(tmp_path)
    s.write('fred','X',{'value':7,'last_successful_update':datetime.now(timezone.utc).isoformat()})
    result=UpdateManager(s)._persist('fred','X',lambda:{'value':999})
    assert result['status']=='FAILED'
    assert s.read('fred','X')['value']==7
    assert s.read('health','fred_X')['last_successful_update'] is not None


def test_public_fred_export_is_current_context_with_unknown_release_clock(monkeypatch):
    import io
    import services.runtime.providers as providers
    class Response(io.BytesIO):
        def __enter__(self):return self
        def __exit__(self,*args):self.close()
    monkeypatch.delenv('FRED_API_KEY',raising=False)
    monkeypatch.setattr(providers.urllib.request,'urlopen',lambda *a,**k:Response(b'observation_date,DFII10\n2026-10-13,2.88\n2026-10-14,.\n'))
    result=FREDAdapter().fetch('DFII10')
    assert result['observations']==[{'observation_date':'2026-10-13','value':2.88,'realtime_start':None,'realtime_end':None}]
    assert result['collection_mode']=='FRED_OFFICIAL_PUBLIC_CURRENT_EXPORT'
    assert not result['vintage_available'] and result['released_at'] is None


def test_quarter_start_label_is_not_mistaken_for_release_age(tmp_path):
    from services.runtime.reduced_macro import _vote
    s=RuntimeStateStore(tmp_path)
    s.write('fred','GDPC1',{'source_role':'CURRENT_OPERATIONAL_OFFICIAL','last_successful_update':NOW.isoformat(),
        'observations':[{'observation_date':'2026-01-01','value':100},{'observation_date':'2026-04-01','value':101}]})
    result=_vote(s,'GDPC1',max_age_days=140,lag=1,sense=1,method='QUARTERLY_LEVEL_CHANGE',now=NOW)
    assert result['usable'] and result['observed_at']=='2026-04-01'
    assert result['observed_period_end']=='2026-06-30'
    assert result['clocks']['released_at'] is None


def test_cftc_report_families_never_relabel_legacy_as_managed_money():
    from services.runtime.providers import CFTCAdapter
    legacy={'report_date_as_yyyy_mm_dd':'2026-10-06','noncomm_positions_long_all':'100','noncomm_positions_short_all':'70','open_interest_all':'1000'}
    assert CFTCAdapter.normalize('GC',[legacy])['records'][0]['category']=='LEGACY_NONCOMMERCIAL'
    tff={**legacy,'lev_money_positions_long':'50','lev_money_positions_short':'60','lev_money_positions_spread':'10'}
    nq=CFTCAdapter.normalize('NQ',[tff])
    assert nq['definition']=='TFF_LEVERAGED_FUNDS' and nq['records'][0]['net']==-10
    assert nq['records'][0]['release_date'] is None and not nq['pit_eligible']


def test_monthly_period_label_is_not_publication_age(tmp_path):
    from services.runtime.reduced_macro import _vote
    s=RuntimeStateStore(tmp_path)
    s.write('fred','UNRATE',{'source_role':'CURRENT_OPERATIONAL_OFFICIAL','last_successful_update':NOW.isoformat(),
        'observations':[{'observation_date':'2026-07-01','value':4.0},{'observation_date':'2026-08-01','value':4.1}]})
    r=_vote(s,'UNRATE',max_age_days=65,lag=1,sense=-1,method='MONTHLY_LEVEL_CHANGE',now=NOW)
    assert r['usable'] and r['observed_period_end']=='2026-08-31' and r['observation_age_days']==45


def test_yahoo_stale_max_history_gets_real_recent_bars_without_relabeling(monkeypatch):
    from services.runtime import market
    def payload(stamp,price):
        return {'chart':{'result':[{'timestamp':[stamp],'meta':{},'indicators':{'quote':[{'open':[price],'high':[price+1],'low':[price-1],'close':[price],'volume':[10]}]}}]}}
    old=int((datetime.now(timezone.utc)-timedelta(days=30)).timestamp())
    recent=int((datetime.now(timezone.utc)-timedelta(days=1)).timestamp())
    maximum=payload(old,100)
    r=maximum['chart']['result'][0];r['timestamp'].append(int(datetime.now(timezone.utc).timestamp()))
    for k in ('open','high','low','close','volume'):r['indicators']['quote'][0][k].append(999)
    monkeypatch.setattr(market,'fetch',lambda url,params:json.dumps(maximum if params['range']=='max' else payload(recent,101)))
    r=market.YahooMarketContextAdapter().fetch('NQ')
    assert len(r['bars'])==3 and r['bars'][0]['close']==100 and r['bars'][1]['close']==101
    assert r['recent_window_status']=='OBSERVED_RECENT_BARS_MERGED'
    assert not r['actual_contract'] and not r['realtime_claim']
