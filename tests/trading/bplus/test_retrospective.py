"""Synthetic fault fixtures. Actual archive fitting is reported separately."""
from datetime import datetime,timedelta,timezone
from pathlib import Path
import json,sqlite3,copy
import pandas as pd
import pytest
from services.trading.bplus.news_bridge.gold import GoldArchive,normalize
from services.trading.bplus.quant.retrospective.importer import read_sqlite,sha
from services.trading.bplus.quant.retrospective.sources import AsOfArchive
from services.trading.bplus.quant.retrospective.features import make_rows,indicator_frame
from services.trading.bplus.quant.retrospective.study import validate,ResearchConfig
from services.trading.bplus.quant.retrospective.inference import infer_retrospective
from services.trading.bplus.quant.contract import DICTIONARY
from services.trading.bplus.quant.learning import run_study,fit_bundle,StudyConfig
from services.trading.bplus.quant.portable import infer,design
from services.trading.bplus.quant.registry import ModelRegistry
from services.trading.bplus.validation import content_hash,HoldoutLedger
H='a'*64;T='2026-09-15T14:00:00+00:00'

def news(**delta):
    return {'sourceId':'WalterBloomberg','externalId':'100','sourceUrl':'https://t.me/WalterBloomberg/100','bodyHash':H,
            'headline':'US CPI yoy 3.2 vs 3.1','publishedAt':T,'receivedAt':T,'classifiedAt':T,'storedAt':T,'pushedAt':T,
            'importanceScore':90,'confidence':58,'assets':['NASDAQ','UST2Y','DXY','GOLD'],'categories':['INFLATION'],
            'countries':['US'],'direction':[{'asset':'NASDAQ','direction':'bearish','basis':'price','confidence':'medium'}],
            'eventType':'INFLATION_RELEASE','duplicateGroupId':'event100',**delta}

def test_news_uses_upstream_scores_without_probabilities_or_two_source_boost():
    first=news();other=news(sourceId='FinancialJuice',externalId='200',sourceUrl='https://t.me/FinancialJuice/200',confidence=60)
    a,_=GoldArchive([first]).at(T);b,audit=GoldArchive([first,first,other]).at(T)
    assert b['news.event_count']['value']==1 and b['news.direction_score']['value']==a['news.direction_score']['value']==-1
    assert b['retrospective.news.editorial_importance']['value']==.9 and audit['validated_probability'] is None
    assert audit['events'][0]['sources']==['FinancialJuice','WalterBloomberg']

@pytest.mark.parametrize('change',[{'api_hash':'DO_NOT_COPY'},{'sourceId':'PRIVATE_CHANNEL'},{'sourceUrl':'https://evil.test/100'},{'confidence':110},{'revision':1}])
def test_news_rejects_secrets_untrusted_channels_and_unversioned_edits(change):
    with pytest.raises(ValueError):normalize(news(**change))

def test_backfill_and_classification_delay_never_backdated():
    r=news(receivedAt='2026-09-16T14:00:00Z',classifiedAt='2026-09-16T14:00:01Z',storedAt='2026-09-16T14:00:02Z',originMode='HISTORY_BACKFILL',recoveredAt='2026-09-16T14:00:00Z')
    assert GoldArchive([r]).at(T)[0]=={}
    assert GoldArchive([r]).at('2026-09-16T14:00:01Z')[0]=={}
    assert GoldArchive([r]).status()['live_connected'] is False


def test_unknown_acquisition_and_revision_not_granted_pit():
    a=GoldArchive([news()]);s=a.status();assert s['unknown_acquisition_rows']==1 and s['unknown_revision_rows']==1
    for r in a.at(T)[0].values():assert r['role']=='RETROSPECTIVE_NOT_PIT_VERIFIED'


def test_future_edit_does_not_change_previous_snapshot_and_conflicts_quarantine_asof():
    base=news();later=news(bodyHash='b'*64,headline='US CPI yoy 3.4 vs 3.1',receivedAt='2026-09-15T15:00:00Z',classifiedAt='2026-09-15T15:00:00Z',storedAt='2026-09-15T15:00:00Z')
    a,_=GoldArchive([base]).at(T);b,_=GoldArchive([base,later]).at(T);assert a==b
    assert GoldArchive([base,later]).at('2026-09-15T15:00:00Z')[0]=={}


def test_known_correction_and_disagreement_not_summed_as_independent_good_news():
    revised=news(revision=1,bodyHash='b'*64,headline='US CPI yoy 2.9 vs 3.1',correctedAt='2026-09-15T15:00:00Z',receivedAt='2026-09-15T15:00:00Z',classifiedAt='2026-09-15T15:00:00Z',storedAt='2026-09-15T15:00:00Z',direction=[{'asset':'NASDAQ','direction':'bullish'}])
    a=GoldArchive([news(),revised]);assert a.at(T)[0]['news.direction_score']['value']==-1
    assert a.at('2026-09-15T15:00:00Z')[0]['news.direction_score']['value']==1
    conflicting=news(sourceId='FinancialJuice',externalId='200',sourceUrl='https://t.me/FinancialJuice/200',headline='US CPI yoy 3.3 vs 3.1')
    values,audit=GoldArchive([news(),conflicting]).at(T)
    assert values['news.event_count']['value']==1 and values['news.direction_score']['value'] is None and audit['events'][0]['conflict']


def test_no_live_channel_stale_provider_outage_is_not_neutral_news():
    assert GoldArchive([]).at(T)[0]=={}
    assert GoldArchive([news(receivedAt=None)]).at(T)[0]=={}
    assert GoldArchive([news()]).at('2026-09-17T14:00:00Z')[0]=={}
    energy=news(assets=['WTI','NATGAS'],direction=[]);v,a=GoldArchive([energy]).at(T)
    assert v['news.relevance']['value'] is None and v['news.direction_score']['value'] is None
    assert a['events'][0]['assets']==['CL','NG']


def fixture_db(path,n=2000,with_faults=True):
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE raw_bars(contract,interval_minutes,local_date,local_time,o,h,l,c,volume,received_utc)')
        db.execute('CREATE TABLE bar_revisions(contract,interval_minutes,local_date,local_time,variant_hash)')
        start=datetime(2026,9,15,0,1)
        rows=[]
        for i in range(n):
            t=start+timedelta(minutes=i);p=20000+(i%15)*.25+(i//15)%7
            receipt='2026-10-16T00:00:00+00:00' if not with_faults or i!=4 else '2026-09-01T00:00:00Z'
            rows.append(('MNQZ26',1,t.strftime('%Y%m%d'),t.strftime('%H%M%S'),str(p),str(p+1),str(p-1),str(p+.25),'10',receipt))
        db.executemany('INSERT INTO raw_bars VALUES(?,?,?,?,?,?,?,?,?,?)',rows)
        if with_faults:db.execute("INSERT INTO bar_revisions VALUES('MNQZ26',1,'20260915','001000','conflict')")
    return path


def test_original_read_only_quarantine_and_full_history_not_clean_only(tmp_path):
    p=fixture_db(tmp_path/'synthetic.sqlite3');before=sha(p);minute,frames,_,q,info=read_sqlite(p)
    assert before==sha(p) and info['raw_rows']==2000 and info['accepted_1m']==1998
    assert info['conflicting_timestamps']==1 and len(q)==2 and len(minute)>info['clean21_1m']
    assert not info['continuous_nq_created'] and not info['execution_permitted']
    assert set(minute.contract)=={'MNQZ26'}


def test_bitemporal_publication_old_period_and_unknown_receipt_preserved():
    base={'name':'vix','value':20.,'observation_time':T,'available_at':T,'published_at':T,'received_at':None,'revision':'1'}
    later={**base,'value':21.,'observation_time':'2026-09-16T14:00:00+00:00','available_at':'2026-09-16T14:00:00+00:00','published_at':'2026-09-16T14:00:00+00:00'}
    old={**base,'value':999.,'available_at':'2026-09-17T14:00:00+00:00','revision':'2'}
    c=AsOfArchive([base,later,old],DICTIONARY)
    assert c.at('2026-09-14T00:00:00Z')=={}
    assert c.at('2026-09-17T15:00:00Z')['vix']['value']==21 and c.at('2026-09-17T15:00:00Z')['vix']['received_at'] is None

@pytest.fixture(scope='module')
def research_data(tmp_path_factory):
    p=fixture_db(tmp_path_factory.mktemp('retro')/'synthetic.sqlite3',n=6500,with_faults=False)
    _,frames,_,_,quality=read_sqlite(p);rows,cov=make_rows(frames[5],frames[15],[],DICTIONARY)
    return rows,quality,cov


def test_future_price_mutation_segment_labels_and_missing_optional_data(research_data):
    rows,manifest,_=research_data;assert rows
    validate(rows,manifest,DICTIONARY)
    assert all(r['features']['values']['vix'] is None for r in rows)
    assert all(r['labels']['60']['contract']=='MNQZ26' and r['labels']['60']['segment']==r['segment_id'] for r in rows)
    bad=copy.deepcopy(rows[:1]);bad[0]['labels']['60']['segment']+=1
    with pytest.raises(ValueError,match='TARGET_CONTRACT'):validate(bad,manifest,DICTIONARY)


def test_research_path_opt_in_and_strict_production_scope_remains_closed(tmp_path,research_data):
    rows,manifest,_=research_data
    with pytest.raises(ValueError,match='EXPLICIT_EXPLORATORY'):run_study(rows,scope='EXPLORATORY_RETROSPECTIVE',stage1_manifest={},ledger=HoldoutLedger(tmp_path/'a.sqlite3'))
    with pytest.raises(ValueError,match='STAGE1_REAL_TRAINING_BLOCKED'):run_study(rows,scope='REAL_PIT_REVIEWED',stage1_manifest=manifest,ledger=HoldoutLedger(tmp_path/'b.sqlite3'))


def test_train_only_robust_fit_research_model_never_core_inference_or_registry(tmp_path,research_data):
    rows,manifest,_=research_data;names=[n for n in DICTIONARY if n.startswith('5m.')]
    b=fit_bundle(rows[:350],names,'ridge',15,ResearchConfig(min_train=300,calibration_size=60),scope='EXPLORATORY_RETROSPECTIVE',data_hash=H)
    assert 'lower' in b['transform'] and b['transform']['winsor_quantile']==.01
    assert infer_retrospective(b,rows[-1]['features'])['pit_certified'] is False
    with pytest.raises(ValueError,match='RETROSPECTIVE_MODEL_REQUIRES'):infer(b,rows[-1]['features'])
    registry=ModelRegistry(tmp_path/'registry.sqlite3');report={'scope':'EXPLORATORY_RETROSPECTIVE'};report['report_hash']=content_hash(report)
    with pytest.raises(ValueError,match='REAL_PIT'):registry.register_validated(b,report,{},reviewer_attestation=H)
    assert registry.list_validated()==[]

def test_isolated_research_study_executes_without_news_and_cannot_self_approve(tmp_path,research_data):
    rows,manifest,_=research_data
    report,models=run_study(rows,scope='EXPLORATORY_RETROSPECTIVE',stage1_manifest={**manifest,'data_origin':'SYNTHETIC_QA_FIXTURE'},ledger=HoldoutLedger(tmp_path/'held.sqlite3'),config=StudyConfig())
    assert len(models)==6 and report['ablation_status']['TECH_NEWS'].startswith('UNAVAILABLE')
    assert report['status']=='INSUFFICIENT_EVIDENCE' and report['real_model_adoptions']==0 and not report['execution_permitted']
    assert len({c['holdout']['metrics']['evaluated_rows'] for c in report['comparisons']})==1


def test_indicator_future_mutation_and_warmup_do_not_change_past():
    stamps=pd.date_range('2026-09-15T12:00:00Z',periods=100,freq='5min')
    frame=pd.DataFrame({'segment_id':0,'decision_time_utc':[t.isoformat() for t in stamps],'close':[20000+i*.25 for i in range(100)],
                        'high':[20001+i*.25 for i in range(100)],'low':[19999+i*.25 for i in range(100)],'volume':100})
    a=indicator_frame(frame,'5m');changed=frame.copy();changed.loc[90:,'close']+=100;changed.loc[90:,'high']+=100
    b=indicator_frame(changed,'5m');pd.testing.assert_frame_equal(a.iloc[:90],b.iloc[:90])


def test_ohlc_next_open_stop_first_two_confirmations_and_no_same_bar_reentry(monkeypatch):
    from services.trading.bplus.quant.retrospective import shadow
    monkeypatch.setattr(shadow,'infer_retrospective',lambda *_:{'raw_return_prediction':.1,'out_of_distribution':False})
    start=datetime(2026,9,15,12,tzinfo=timezone.utc);values=[(100,100.25,99.75,100),(100.5,102.5,100,102),(102,103,101,102.5),(102.5,110,90,104)]
    bars=pd.DataFrame([{'decision_time_utc':(start+timedelta(minutes=5*i)).isoformat(),'open':o,'high':h,'low':l,'close':c,'volume':100,'segment_id':0,'session_date':'2026-09-15'} for i,(o,h,l,c) in enumerate(values)])
    rows=[{'decision_time_utc':r['decision_time_utc'],'features':{'values':{'5m.atr14':1}}} for r in bars.to_dict('records')][1:]
    r=shadow.ohlc_replay({'horizon_minutes':15,'model_hash':H},rows,bars,bars.iloc[0].decision_time_utc,StudyConfig())
    assert r['trade_count']==1 and r['trades'][0]['entry_at']==bars.iloc[3].decision_time_utc
    assert r['trades'][0]['reason']=='ENTRY_BAR_HARD_STOP' and r['trades'][0]['quantity']>0
    assert r['trades'][0]['net_pnl_usd']<0 and r['execution_permitted'] is False and not r['full_cplus_and_multilayer_data_verified']

def test_fred_dot_missing_values_are_not_zero_and_date_lag_is_explicit(tmp_path):
    from services.trading.bplus.quant.retrospective.sources import load_sources
    root=tmp_path;file=root/'data/raw/fred/DGS2.csv';file.parent.mkdir(parents=True);file.write_text('date,value\n2026-09-01,.\n2026-09-02,4.1\n')
    release=root/'release';release.mkdir()
    records,_,_,_=load_sources(root,release)
    rates=[r for r in records if r['name']=='treasury2y'];assert len(rates)==1 and rates[0]['value']==4.1
    assert rates[0]['available_at'].startswith('2026-09-03') and rates[0]['received_at'] is None
    assert 'HYPOTHESIS' in rates[0]['availability_basis']
