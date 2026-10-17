"""Work8 synthetic integration; never masquerades as real news or OOS profit."""
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
import json
import sqlite3
import pytest
from services.trading.bplus.integration.local_news import NewsInbox, read_local
from services.trading.bplus.integration.price_forward import PriceForward, _simulate
from services.trading.bplus.integration.paper_session import PaperSession, paper_view
from services.trading.bplus.integration.runtime import evaluate, bars_payload
from services.trading.bplus.w2.storage import StorageBlocked
from .test_work7_integration import bars, news_row
from services.trading.bplus.w1.qa import T
from services.trading.bplus.quant.contract import timestamp


def news_inbox(tmp_path, clock):
    return NewsInbox(tmp_path/'news.sqlite3',create=True,clock=lambda:clock[0])


def test_durable_gold_receipt_restart_and_news_fault_isolation(tmp_path):
    clock = [T]; inbox = news_inbox(tmp_path,clock)
    assert inbox.capture(lambda:([news_row()],{}),events=False)['received_rows']==1
    clock[0] += timedelta(seconds=4)
    resumed = NewsInbox(inbox.path,clock=lambda:clock[0])
    assert resumed.feed.snapshot((T-timedelta(seconds=1)).isoformat())['state']!='AVAILABLE'
    assert resumed.feed.snapshot(T.isoformat())['events'][0]['available_at']==T.isoformat()
    def failed(): raise OSError('synthetic outage')
    assert resumed.capture(failed)['status']=='SOURCE_ERROR'
    result = evaluate(bars(),contract='MNQZ26',asof=clock[0].isoformat(),news=resumed.feed.snapshot(clock[0].isoformat()))
    assert result['proposal'] and result['DATA_HEALTH']['news_state']=='SOURCE_ERROR'
    resumed.capture(lambda:([news_row()],{}),events=False)
    assert len(resumed.feed.snapshot(clock[0].isoformat())['events'])==1


def test_local_reader_calls_only_existing_readonly_routes_and_rejects_mock():
    class Response:
        def __init__(self,data): self.data=data
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def read(self,n): return json.dumps(self.data).encode()
    class Opener:
        def __init__(self,mock=False): self.calls=[];self.mock=mock
        def open(self,request,timeout):
            self.calls.append((request.full_url,request.method))
            return Response({'reason':'NEWS_SOURCE=mock' if self.mock else 'Connected via MTProto', 'connected':True}
                if request.full_url.endswith('/telegram') else {'events':[]})
    opener=Opener(); events,health=read_local('http://127.0.0.1:3002',opener=opener)
    assert events=={'events':[]} and health['connected']
    assert len(opener.calls)==2 and all(method=='GET' for _,method in opener.calls)
    with pytest.raises(ValueError,match='MOCK'): read_local('http://localhost:3002',opener=Opener(True))


@pytest.mark.parametrize('url',['https://example.org','http://localhost.evil:3002','http://user:secret@localhost:3002','http://127.0.0.1:3002/ingest','http://localhost:3002?token=x'])
def test_gold_reader_origin_is_bounded(url):
    with pytest.raises(ValueError): read_local(url)


def test_news_inbox_tamper_is_blocked(tmp_path):
    inbox=news_inbox(tmp_path,[T]);inbox.capture(lambda:([news_row()],{}),events=False)
    with sqlite3.connect(inbox.path) as db:
        with pytest.raises(sqlite3.IntegrityError): db.execute("UPDATE batches SET digest='x'")
        db.execute('DROP TRIGGER immutable_UPDATE');db.execute("UPDATE batches SET digest='x'")
    with pytest.raises(ValueError,match='CORRUPT'): NewsInbox(inbox.path)


def forward(tmp_path):
    clock=[T+timedelta(seconds=1)]
    exposure={'through_utc':T.isoformat(),'sources':['old WFO','published final','Work7 LS replay']}
    ledger=PriceForward.freeze(tmp_path/'forward.sqlite3',context=bars_payload(bars()),contract='MNQZ26',
        source_commit='5d6c3ad4e5c03f6c891255e6a7843f1773249a61',exposure=exposure,clock=lambda:clock[0])
    return ledger,clock


def observe(ledger,clock,i):
    clock[0]=T+timedelta(minutes=5*(i+2))
    b=replace(bars()[-1],close_time=clock[0],open=29500+i*.25,high=29501+i*.25,low=29499+i*.25,close=29500+i*.25)
    return ledger.observe(bars_payload([b])[0])


def test_forward_freezes_and_records_before_outcomes_and_resumes(tmp_path):
    ledger,clock=forward(tmp_path)
    assert ledger.report()['observations']==0
    for i in range(40): observe(ledger,clock,i)
    report=PriceForward(ledger.path,clock=lambda:clock[0]).report()
    assert report['observations']==40 and len(report['experiments'])==12
    assert report['status']=='INSUFFICIENT_FORWARD_OBSERVATIONS'
    assert not report['independent_oos_accepted'] and not report['execution_permitted']
    assert all(x['strategy']!='news' or x['trade_count']==0 for x in report['experiments'])
    assert any(x['trade_count'] for x in report['experiments'] if x['strategy']=='sma20')
    assert report['leakage_checks']['training_or_selection_on_forward'] is False


@pytest.mark.parametrize('case',['exposed','future','stale','duplicate','changed_code'])
def test_forward_rejects_backfill_future_duplicate_and_code_change(tmp_path,monkeypatch,case):
    ledger,clock=forward(tmp_path); first=observe(ledger,clock,0)
    row=deepcopy(first['bar'])
    if case=='exposed': row=bars_payload(bars())[-1]
    if case=='future': row['close_time']=(clock[0]+timedelta(minutes=5)).isoformat()
    if case=='stale': clock[0]+=timedelta(seconds=61)
    if case=='changed_code':
        from services.trading.bplus.integration import price_forward
        monkeypatch.setattr(price_forward,'code_pins',lambda:{})
    with pytest.raises(ValueError): ledger.observe(row)


def test_metrics_exact_signed_pnl_cost_and_stop_first():
    def r(i,o,h,l,c,signal=None):
        return {'received_at':(T+timedelta(minutes=5*i)).isoformat(), 'bar':{'close_time':(T+timedelta(minutes=5*i)).isoformat(),'open':o,'high':h,'low':l,'close':c},
            'price':signal,'regime':'RANGE'}
    rows=[r(0,100,101,99,100,{'side':'SHORT','stop_points':2,'target_points':4}),r(1,100,106,94,100)]
    for cost in (1,2,4):
        result=_simulate(rows,'price',cost)
        assert result['trades'][0]['reason']=='STOP_FIRST'
        assert result['net_pnl_usd']==pytest.approx(-4-2*.25*cost-2*cost)
        assert result['win_rate']==0 and result['cvar95_loss_usd']>0


def test_paper_order_fill_position_pnl_and_restart_idempotency(tmp_path):
    path=tmp_path/'paper.sqlite3'; session=PaperSession(path,now=T,initialize=True)
    history=bars(); first=session.step(history,now=T,request_id='first',submit=True)
    assert first['view']['fake_order_status']=='ACKNOWLEDGED'
    assert session.step(history,now=T,request_id='first',submit=True)==first
    # Next bar fills prior order with existing protected FakeBroker.
    at=T+timedelta(minutes=5);price=history[-1].close
    nxt=replace(history[-1],close_time=at,open=price,high=price+.5,low=price-.5,close=price+.25)
    history.append(nxt); second=session.step(history,now=at,request_id='second')
    assert second['view']['position_quantity']>0 and second['view']['fills']>0
    assert not second['view']['execution_permitted']
    # Wait out the last owner lease; never steal an active owner.
    restart=PaperSession(path,now=at+timedelta(seconds=601),owner='resumed')
    assert restart.step(history,now=at+timedelta(seconds=601),request_id='second')==second


@pytest.mark.parametrize('news',[None,{'state':'SOURCE_ERROR','events':[]},{'state':'UNAVAILABLE_OR_STALE','events':[]}])
def test_paper_protection_precedes_news_independent_research(tmp_path,news):
    session=PaperSession(tmp_path/'paper.sqlite3',now=T,initialize=True);history=bars()
    session.step(history,now=T,request_id='order',submit=True,news=news)
    at=T+timedelta(minutes=5);last=history[-1]
    # Broad OHLC hits both stop and target: existing broker must stop first.
    history.append(replace(last,close_time=at,high=last.close+500,low=last.close-500))
    result=session.step(history,now=at,request_id='fill-stop',news=news)
    assert result['snapshot']['position'] is None
    assert len(result['snapshot']['fills'])>=2
    assert result['research']['STRATEGY_READINESS']['PRICE_TECHNICAL']['calculation_enabled']
    assert result['view']['pnl_usd']<0


@pytest.mark.parametrize('case',['unknown','loss','protection','position','unfinished','corruption'])
def test_paper_unsafe_state_or_unfinished_restart_never_resubmits(tmp_path,case):
    session=PaperSession(tmp_path/'paper.sqlite3',now=T,initialize=True);b=session.runtime.broker
    session.step(bars(),now=T,request_id='first',submit=True)
    with b.db() as db:
        if case=='unknown': db.execute("UPDATE paper_orders SET status='UNKNOWN'")
        if case=='loss': b.set(db,'cash',100)
        if case=='position': b.set(db,'broker_connected',False)
        if case=='protection': b.set(db,'halted',True)
        if case=='corruption': db.execute("UPDATE work8_paper_seal SET digest='x'")
        if case=='unfinished': db.execute("INSERT INTO work8_paper_steps VALUES('uncertain','x','STARTED',NULL)")
    with pytest.raises(StorageBlocked): session.step(bars(),now=T,request_id='new',submit=True)


def test_projection_refuses_external_result():
    with pytest.raises(ValueError): paper_view({'version':'work8.paper.result.v1','execution_permitted':True})


def test_received_signal_cannot_fill_before_its_real_receipt(tmp_path):
    at=T+timedelta(seconds=1);history=bars();session=PaperSession(tmp_path/'paper.sqlite3',now=at,initialize=True)
    first=session.step(history,now=at,request_id='late-signal',submit=True)
    assert first['view']['fake_order_status']=='ACKNOWLEDGED'
    price=history[-1].close
    history.append(replace(history[-1],close_time=T+timedelta(minutes=5),open=price,close=price))
    result=session.step(history,now=T+timedelta(minutes=5),request_id='past-open')
    assert result['view']['fills']==0 and result['view']['working_orders']==1
    history.append(replace(history[-1],close_time=T+timedelta(minutes=10)))
    result=session.step(history,now=T+timedelta(minutes=10),request_id='eligible-open')
    assert result['view']['fills']>0
    assert timestamp(result['snapshot']['fills'][0]['at_utc'])>=at


def test_unknown_acknowledgement_blocks_only_new_paper_orders(tmp_path,monkeypatch):
    session=PaperSession(tmp_path/'paper.sqlite3',now=T,initialize=True);b=session.runtime.broker
    submit=b.submit_bplus
    monkeypatch.setattr(b,'submit_bplus',lambda *args,**kw:submit(*args,**kw,behavior='UNKNOWN'))
    result=session.step(bars(),now=T,request_id='unknown',submit=True)
    assert result['view']['fake_order_status']=='UNKNOWN'
    history=bars();history.append(replace(history[-1],close_time=T+timedelta(minutes=5)))
    result=session.step(history,now=T+timedelta(minutes=5),request_id='blocked',submit=True)
    assert result['research']['STRATEGY_READINESS']['PRICE_TECHNICAL']['calculation_enabled']
    assert result['view']['fake_order_status'] is None and result['view']['working_orders']==1


def test_forward_execution_waits_for_an_open_after_signal_receipt():
    rows=[]
    for i in range(3):
        at=T+timedelta(minutes=5*i)
        rows.append({'received_at':(at+timedelta(seconds=1)).isoformat(),
            'bar':{'close_time':at.isoformat(),'open':100,'high':101,'low':99,'close':100},
            'price':{'side':'LONG','stop_points':5,'target_points':10} if i==0 else None,'regime':'RANGE'})
    assert _simulate(rows[:2],'price',1)['open_position'] is None
    result=_simulate(rows,'price',1)
    assert timestamp(result['open_position']['entry_at'])>timestamp(rows[0]['received_at'])


def test_corrupt_optional_news_inbox_cannot_stop_forward_price(tmp_path):
    from services.trading.bplus.integration.local_news import open_news_feed
    ledger,clock=forward(tmp_path);clock[0]=T+timedelta(minutes=10)
    bad=tmp_path/'broken-news.sqlite3';bad.write_text('corrupt synthetic fixture')
    row=bars_payload([replace(bars()[-1],close_time=clock[0])])[0]
    result=ledger.observe(row,news_feed=open_news_feed(bad))
    assert result['news_state']=='SOURCE_ERROR' and ledger.report()['observations']==1


def test_existing_gold_event_conversion_to_durable_numeric_research(tmp_path):
    clock=[T];inbox=news_inbox(tmp_path,clock)
    item={**news_row(),'body':'CPI actual 3.2% expected 3.0%'}
    item['duplicateGroupId']='synthetic-event'
    receipt=inbox.capture(lambda:({'events':[{'id':'synthetic-event','items':[item]}]}, {'connected':True}))
    assert receipt['status']=='OK' and receipt['received_rows']==1
    snapshot=inbox.feed.snapshot(T.isoformat())
    assert snapshot['numeric'][0]['analysis']['surprise']==pytest.approx(.2)
    assert evaluate(bars(),contract='MNQZ26',asof=T.isoformat(),news=snapshot)['proposal']['news_confirmed']
    assert not receipt['live_first_receipt_verified']
