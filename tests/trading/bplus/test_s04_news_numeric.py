import hashlib
from datetime import datetime,timedelta,timezone
import pytest
from services.trading.bplus.news_bridge.numeric import extract,reaction_labels


def numeric(head='CPI YoY actual 3.2% vs expected 3.1%',body=None,**patch):
    body=body or head
    args=dict(published_at='2026-10-15T12:00:00Z',received_at='2026-10-15T12:00:01Z',asof='2026-10-15T12:05:00Z',source_hash=hashlib.sha256(body.encode()).hexdigest(),origin='SYNTHETIC_QA_ONLY')|patch
    return extract(head,body,**args)


def test_explicit_surprise_and_numeric_spans_not_probability():
    r=numeric();assert r['surprise']==pytest.approx(.1) and r['categories']==['INFLATION']
    assert r['direction_probability'] is None and r['decision']=='NO_TRADE' and len(r['evidence'])==4
    assert r==numeric()


@pytest.mark.parametrize('head,body',[
 ('CPI actual 3.2% vs expected 3.1%','CPI actual 3.3% vs expected 3.1%'),
 ('Company raises guidance','Company denies raises guidance'),
 ('CPI actual 3.2% vs expected 3.1%','CPI actual 3.2bps vs expected 3.1bps')])
def test_context_conflict_abstains(head,body):
    r=numeric(head,body);assert r['context_conflict'] and r['surprise'] is None and r['decision']=='NO_TRADE'


def test_missing_ambiguous_and_delayed_news_not_neutral_or_future():
    for head in ('CPI 3.2% expected 3.1%','CPI actual 3.2% and actual 4.1% expected 3.1%','EPS actual 1.2 expected 1.1'):
        assert numeric(head)['surprise'] is None
    for patch in ({'received_at':None},{'received_at':'2026-10-15T13:00:00Z'},{'corrected_at':'2026-10-15T13:00:00Z'}):
        r=numeric(**patch);assert r['missing'] and r['actual'] is None and r['reason']=='NEWS_UNAVAILABLE'


def bars():
    t=datetime(2026,10,15,12,tzinfo=timezone.utc)
    return [dict(decision_time_utc=(t+timedelta(minutes=i)).isoformat(),contract='MNQZ26',segment_id=0,close=100+i) for i in range(61)]


def event():return dict(event_id='SYNTHETIC_EVENT',published_at='2026-10-15T12:00:00Z',available_at='2026-10-15T12:00:00Z',source_hash='a'*64,clock_basis='SYNTHETIC_QA_ONLY')


def test_label_maturity_gaps_contract_and_duplicate_event_protection():
    b=bars();r=reaction_labels(b,[event(),event()],asof='2026-10-15T12:15:00Z')
    assert len(r)==5 and r[2]['return']==pytest.approx(.15) and r[3]['missing']
    b[3]['segment_id']=1
    assert reaction_labels(b,[event()],asof='2026-10-15T13:00:00Z')[1]['missing']
    with pytest.raises(ValueError,match='SORTED_UNIQUE'):reaction_labels(b[::-1],[event()],asof='2026-10-15T13:00:00Z')
    with pytest.raises(ValueError,match='CONFLICTING'):reaction_labels(b,[event(),event()|{'available_at':'2026-10-15T12:01:00Z'}],asof='2026-10-15T13:00:00Z')


def test_original_gold_export_text_to_numeric_contract_respects_store_and_hash():
    from scripts.export_gold_news_to_bridge import convert_events
    from tests.trading.bplus.test_gold_news_export import synthetic_event
    from services.trading.bplus.news_bridge.numeric import extract_gold_item
    e=synthetic_event();item=e['items'][0];item['headline']='CPI actual 3.2% vs expected 3.1%';item['body']=item['headline']
    row=convert_events([e],exported_at_utc='2026-10-17T00:00:00Z')[0]
    before=extract_gold_item(item,row,asof='2026-10-15T12:00:02Z')
    after=extract_gold_item(item,row,asof='2026-10-15T12:00:03Z')
    assert before['actual'] is None and after['surprise']==pytest.approx(.1)
    assert after['available_at'].endswith('12:00:03+00:00') and 'body' not in after
    with pytest.raises(ValueError,match='IDENTITY'):extract_gold_item(item|{'body':'changed'},row,asof='2026-10-17T00:00:00Z')
