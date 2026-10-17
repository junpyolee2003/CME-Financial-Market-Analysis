"""Synthetic protocol fixtures test actual existing FakeBroker and Gold code."""
import json
from tests.trading.bplus.test_work3_market import bundle
from tests.trading.bplus.test_gold_news_export import synthetic_event
from scripts.run_work3_fake_engine import run as fake_run
from scripts.run_work3_news import run as news_run


def test_finite_existing_engine_abstains_and_preserves_w3_snapshot_e0(tmp_path):
    source,expected=bundle(tmp_path);audit=tmp_path/'audit.json';audit.write_text(json.dumps(expected))
    r=fake_run(source,audit,tmp_path/'isolated-engine')
    assert r['cycles']==r['no_trade']==24 and r['orders']==r['fills']==0
    assert r['E0']==100000 and r['snapshot_state_equal'] and not r['audit_chain']['unclosed_transactions']
    assert r['approved_models']==0 and r['G_INT3']=='BLOCKED' and not r['execution_permitted']


def test_missing_news_and_synthetic_text_are_distinct_from_actual_news(tmp_path):
    source,expected=bundle(tmp_path);audit=tmp_path/'audit.json';audit.write_text(json.dumps(expected))
    blocked=news_run(source,audit,tmp_path/'missing',asof='2026-10-17T15:00:00Z')
    assert blocked['reaction_audit']['actual_news_rows']==0 and blocked['status'].startswith('BLOCKED')
    event=synthetic_event();event['items'][0]['headline']='SYNTHETIC CPI actual 3.2% expected 3.1%';event['items'][0]['body']=event['items'][0]['headline']
    path=tmp_path/'authorized_fixture.json';path.write_text(json.dumps([event]));original=path.read_bytes()
    r=news_run(source,audit,tmp_path/'synthetic-news',asof='2026-10-17T15:00:00Z',events_json=path,source_class='SYNTHETIC_QA_ONLY')
    assert len(r['numeric_extractions'])==1 and r['numeric_extractions'][0]['surprise'] is not None
    assert r['reaction_audit']['actual_news_rows']==0 and r['reaction_audit']['nonmissing_outcomes']==0
    assert not r['news_model_approved'] and not r['execution_permitted'] and path.read_bytes()==original
    assert event['items'][0]['body'] not in (tmp_path/'synthetic-news/receipt.json').read_text()
