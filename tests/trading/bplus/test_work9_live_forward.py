"""Synthetic LS frames/REST only. Never claims live market or account access."""
import asyncio
from copy import deepcopy
from datetime import datetime,timezone,timedelta
import json
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo
import pytest
from services.trading.bplus.integration.live_bars import LiveBars,decode_trade,confirm_chart
from services.trading.bplus.integration.live_forward import RunJournal,ForwardSink,optional_news,writer_lock
from services.trading.bplus.integration.price_forward import PriceForward
from services.trading.bplus.integration.runtime import bars_payload
from services.trading.bplus.integration.local_news import NewsInbox
from .test_work7_integration import bars,news_row

START=datetime(2026,10,20,12,tzinfo=timezone.utc)
END=START+timedelta(minutes=5)


def frame(at,*,total=1001,price='29000',size='1',session='20261020',contract='MNQZ26'):
    local=at.astimezone(ZoneInfo('Asia/Seoul'))
    return {'header':{'tr_cd':'OVC'},'body':{'symbol':contract,'curpr':price,
        'kordate':local.strftime('%Y%m%d'),'kortm':local.strftime('%H%M%S'),
        'ovsdate':session,'trdq':size,'totq':str(total)}}


def window(*,missing_volume=False,skip=None,start=START):
    book=LiveBars('MNQZ26');book.connect(start-timedelta(seconds=2));frames=[]
    for i,second in enumerate(range(-1,310,10)):
        doc=frame(start+timedelta(seconds=second),total=1001+i)
        if missing_volume:doc['body'].pop('trdq');doc['body'].pop('totq')
        frames.append((doc,start+timedelta(seconds=second)))
        if second!=skip:book.add(doc,frames[-1][1])
    return book,frames


def chart(end=END,volume=6):
    result=[]
    for i in range(4,-1,-1):
        local=(end-timedelta(minutes=i)).astimezone(ZoneInfo('America/Chicago'))
        result.append({'local_date':local.strftime('%Y%m%d'),'local_time':local.strftime('%H%M%S'),
            'open':'29000','high':'29000','low':'29000','close':'29000','volume':str(volume)})
    return result


def candidate(book=None,end=END,received=None):
    book=book or window()[0];received=received or end+timedelta(seconds=12)
    diagnostic=book.window(end,received)
    return confirm_chart(chart(end),contract='MNQZ26',end=end,received_at=received,diagnostic=diagnostic)


def sink(tmp_path,*,news=None):
    clock=[END+timedelta(seconds=12)]
    context=bars_payload(bars(now=START-timedelta(minutes=15)))
    forward=PriceForward.freeze(tmp_path/'forward.sqlite3',context=context,contract='MNQZ26',
        source_commit='6af8c59f7d4b0f38295ccf5bd89cf36def6275e7',
        exposure={'through_utc':context[-1]['close_time'],'sources':['synthetic context']},
        clock=lambda:START-timedelta(minutes=11))
    policy=forward._records()[0];digest=forward.report()['policy_hash']
    journal=RunJournal(tmp_path/'capture.sqlite3')
    writer=ForwardSink(forward.path,journal,expected_hash=digest,news_path=news,clock=lambda:clock[0])
    return writer,clock,policy


def test_real_shape_ovc_to_complete_ohlcv_and_chart_confirmation():
    book,_=window();r=candidate(book)
    assert r['bar']=={'close_time':END.isoformat(),'open':29000.,'high':29000.,'low':29000.,'close':29000.,'volume':30}
    assert r['ovc_volume_continuity_checked']
    assert r['received_at']==(END+timedelta(seconds=12)).isoformat()


def test_variable_trades_aggregate_open_high_low_close_volume():
    book=LiveBars('MNQZ26');book.connect(START-timedelta(seconds=2));minute_rows=[]
    for i,second in enumerate(range(-1,310,10)):
        doc=frame(START+timedelta(seconds=second),total=1001+i,price=str(29000+(i%4)*.25))
        book.add(doc,START+timedelta(seconds=second))
    trades=book.buckets[START]['trades']
    for minute in range(5):
        group=[t for t in trades if t.event_at.minute==minute]
        local=(START+timedelta(minutes=minute+1)).astimezone(ZoneInfo('America/Chicago'))
        minute_rows.append({'local_date':local.strftime('%Y%m%d'),'local_time':local.strftime('%H%M%S'),
            'open':str(group[0].price),'high':str(max(t.price for t in group)),'low':str(min(t.price for t in group)),
            'close':str(group[-1].price),'volume':str(len(group))})
    d=book.window(END,END+timedelta(seconds=12))
    assert [d[k] for k in ('open','high','low','close','volume')]==[29000.25,29000.75,29000,29000.5,30]
    assert confirm_chart(minute_rows,contract='MNQZ26',end=END,received_at=END+timedelta(seconds=12),diagnostic=d)['bar']['close']==29000.5


@pytest.mark.parametrize('field,value',[('curpr','29000.1'),('curpr',True),('trdq','-1'),('trdq','1.5'),('trdq',True),('totq','NaN'),('totq','0'),('symbol','NQZ26'),('kortm','bad')])
def test_invalid_contract_tick_quantity_or_clock_rejected(field,value):
    doc=frame(START);doc['body'][field]=value
    with pytest.raises(ValueError):decode_trade(doc,'MNQZ26',START)


@pytest.mark.parametrize('delta',[-1,3])
def test_future_or_delayed_event_quarantined(delta):
    with pytest.raises(ValueError):decode_trade(frame(START),'MNQZ26',START+timedelta(seconds=delta))


def test_missing_volume_is_diagnostic_only_until_chart_authority():
    book,_=window(missing_volume=True);d=book.window(END,END+timedelta(seconds=12))
    assert d['volume_complete'] is False and d['volume']==0
    r=candidate(book);assert r['bar']['volume']==30 and not r['ovc_volume_continuity_checked']
    with pytest.raises(ValueError):confirm_chart(chart()[:-1],contract='MNQZ26',end=END,received_at=END+timedelta(seconds=12),diagnostic=d)


@pytest.mark.parametrize('kind',['duplicate','conflict','reverse','gap','session'])
def test_duplicate_reverse_missing_and_session_reset(kind):
    if kind=='gap':
        book,_=window(skip=149)
        result=candidate(book)
        assert not result['ovc_volume_continuity_checked'] and result['bar']['volume']==30
        assert 'CUMULATIVE_GAP' in result['diagnostic']['stream_diagnostics']
        return
    book=LiveBars('MNQZ26');book.connect(START-timedelta(seconds=2))
    first=frame(START,total=1001);book.add(first,START)
    if kind=='duplicate':
        assert book.add(first,START)['status']=='DUPLICATE'
        assert len(book.buckets[START]['trades'])==1
    if kind=='conflict':
        assert book.add(frame(START,total=1001,price='29000.25'),START)['status']=='QUARANTINED'
    if kind=='reverse':
        book.add(frame(START+timedelta(seconds=1),total=1002),START+timedelta(seconds=1))
        assert book.add(frame(START,total=1003),START+timedelta(seconds=2))['status']=='QUARANTINED'
    if kind=='session':
        book.add(frame(START+timedelta(seconds=1),total=1,session='20261021'),START+timedelta(seconds=1))
        assert 'SESSION_COUNTER_RESET' in book.buckets[START]['faults']


@pytest.mark.parametrize('case',['disconnect','restart','silent','partial','immature','expired','no_watermark'])
def test_incomplete_coverage_never_yields_forward_bar(case):
    book,_=window();now=END+timedelta(seconds=12)
    if case=='disconnect':book.disconnect()
    if case=='restart':book.connect(END-timedelta(seconds=90))
    if case=='silent':book.last_received=END-timedelta(seconds=40)
    if case=='partial':book.epoch=START+timedelta(seconds=1)
    if case=='immature':now=END+timedelta(seconds=2)
    if case=='expired':now=END+timedelta(seconds=61)
    if case=='no_watermark':book.watermark=END-timedelta(seconds=1)
    with pytest.raises(ValueError):book.window(END,now)


@pytest.mark.parametrize('change',['volume','high','low','minute','future'])
def test_rest_mismatch_missing_and_future_never_substitute_a_bar(change):
    d=window()[0].window(END,END+timedelta(seconds=12));rows=chart();received=END+timedelta(seconds=12)
    if change=='volume':rows[-1]['volume']='7'
    if change=='high':rows[-1]['high']='29001'
    if change=='low':rows[-1]['low']='28999'
    if change=='minute':rows.pop(2)
    if change=='future':received=END-timedelta(seconds=1)
    with pytest.raises(ValueError):confirm_chart(rows,contract='MNQZ26',end=END,received_at=received,diagnostic=d)


@pytest.mark.parametrize('start',[datetime(2026,10,20,23,55,tzinfo=timezone.utc),datetime(2026,11,1,6,55,tzinfo=timezone.utc)])
def test_utc_day_boundary_and_chicago_dst_ambiguity(start):
    book,_=window(start=start);end=start+timedelta(minutes=5)
    if start.month==11:
        # Accepted Chicago convention still quarantines ambiguous local labels.
        with pytest.raises(ValueError):candidate(book,end=end)
    else:
        assert candidate(book,end=end)['bar']['close_time']==end.isoformat()


def test_existing_frozen_policy_and_duplicate_protection(tmp_path):
    writer,clock,policy=sink(tmp_path);r=writer.deliver(candidate())
    assert r['status']=='COMMITTED' and r['observation_seq']==1
    assert writer.forward._records()[0]==policy
    assert writer.deliver(candidate())['status']=='REJECTED'
    assert len(writer.forward._records()[1])==1
    with sqlite3.connect(writer.path) as db:
        with pytest.raises(sqlite3.IntegrityError):db.execute("UPDATE observations SET digest='x'")


@pytest.mark.parametrize('case',['late','future_receipt','wrong_contract','before_freeze'])
def test_invalid_delivery_leaves_observations_untouched(tmp_path,case):
    writer,clock,_=sink(tmp_path);c=candidate()
    if case=='late':clock[0]=END+timedelta(seconds=61)
    if case=='future_receipt':c['received_at']=(clock[0]+timedelta(seconds=1)).isoformat()
    if case=='wrong_contract':c['contract']='MNQH27'
    if case=='before_freeze':writer.policy['frozen_at']=START.isoformat()
    assert writer.deliver(c)['status']=='REJECTED'
    assert len(writer.forward._records()[1])==0


@pytest.mark.parametrize('news_state',['normal','absent','broken','stale'])
def test_optional_gold_readonly_and_price_forward_continues(tmp_path,news_state):
    news_path=None
    if news_state=='broken':news_path=tmp_path/'broken.sqlite3';news_path.write_text('synthetic broken inbox')
    if news_state in ('normal','stale'):
        news_path=tmp_path/'news.sqlite3';now=END+timedelta(seconds=12)
        inbox=NewsInbox(news_path,create=True,clock=lambda:now)
        item=news_row(publishedAt=(now-timedelta(seconds=15)).isoformat(),receivedAt=(now-timedelta(seconds=14)).isoformat(),
            classifiedAt=(now-timedelta(seconds=13)).isoformat(),storedAt=(now-timedelta(seconds=12)).isoformat())
        if news_state=='stale':
            item['publishedAt']=(now-timedelta(hours=1)).isoformat()
        inbox.capture(lambda:([item],{}),events=False)
    before=news_path.read_bytes() if news_path else None
    writer,clock,_=sink(tmp_path,news=news_path);result=writer.deliver(candidate())
    assert result['status']=='COMMITTED'
    assert result['news_state']=={'normal':'AVAILABLE','absent':'MISSING','broken':'SOURCE_ERROR','stale':'UNAVAILABLE_OR_STALE'}[news_state]
    if news_path:assert news_path.read_bytes()==before


def test_restart_recovers_committed_append_without_observe_replay(tmp_path,monkeypatch):
    writer,clock,policy=sink(tmp_path);c=candidate();writer.deliver(c)
    # Simulate crash after observe committed but before capture COMMITTED was durable.
    j=RunJournal(tmp_path/'crash-journal.sqlite3');j.append('PREPARED',bar=c['bar'])
    resumed=ForwardSink(writer.path,j,expected_hash=writer.policy_hash,clock=lambda:clock[0])
    assert j.records()[-1]['kind']=='COMMITTED' and len(resumed.forward._records()[1])==1
    uncommitted=RunJournal(tmp_path/'uncommitted.sqlite3');other=deepcopy(c['bar']);other['close_time']=(END+timedelta(minutes=5)).isoformat()
    uncommitted.append('PREPARED',bar=other)
    resumed=ForwardSink(writer.path,uncommitted,expected_hash=writer.policy_hash,clock=lambda:clock[0])
    assert uncommitted.records()[-1]['kind']=='ABANDONED' and len(resumed.forward._records()[1])==1


def test_wrong_policy_and_unrelated_existing_db_are_preserved(tmp_path):
    writer,_,_=sink(tmp_path)
    with pytest.raises(ValueError):ForwardSink(writer.path,writer.journal,expected_hash='0'*64)
    before=writer.path.read_bytes()
    with pytest.raises(ValueError):RunJournal(writer.path)
    assert writer.path.read_bytes()==before
    with writer_lock(writer.path):
        with pytest.raises(ValueError):
            with writer_lock(writer.path):pass


def test_async_readonly_ovc_chart_to_existing_forward_end_to_end(tmp_path,monkeypatch):
    from scripts import work9_ls_forward as runner
    writer,clock,_=sink(tmp_path);_,frames=window();messages=[({'header':{'tr_cd':'OVC','rsp_cd':'00000'}},START-timedelta(seconds=2))]+frames
    calls=[]
    class Socket:
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def send(self,payload):calls.append(('WS',json.loads(payload)['body']))
        async def recv(self):
            await asyncio.sleep(.003)
            if not messages:
                await asyncio.Future()
            value,at=messages.pop(0);clock[0]=at;return json.dumps(value)
    def connect(url,**kw):
        assert url==runner.DEMO_WS_URL and ':29443/' in url and kw['proxy'] is None
        return Socket()
    def rest(client,token,contract,cursor,header_key,count):
        calls.append(('REST','o3103'));assert count==12 and cursor is None
        return {'rows':chart()}
    monkeypatch.setattr(runner,'read_demo_token',lambda *args:'synthetic-token-never-logged')
    result=asyncio.run(runner.run(writer,credentials=lambda:('synthetic-key','synthetic-secret'),
        duration=1,connect=connect,chart_reader=rest,clock=lambda:clock[0]))
    assert result['new_observations']==1 and len(writer.forward._records()[1])==1
    assert calls==[('WS',{'tr_cd':'OVC','tr_key':'MNQZ26'}),('REST','o3103')]
    assert 'synthetic-token' not in str(writer.journal.records())


def test_capture_journal_corruption_is_not_repaired(tmp_path):
    writer,_,_=sink(tmp_path);writer.deliver(candidate())
    with sqlite3.connect(writer.journal.path) as db:
        db.execute('DROP TRIGGER immutable_UPDATE');db.execute("UPDATE journal SET digest='tampered'")
    with pytest.raises(ValueError,match='CORRUPT'):RunJournal(writer.journal.path)


def test_gap_is_recorded_and_price_warmup_restarts(tmp_path):
    writer,clock,_=sink(tmp_path);writer.deliver(candidate())
    next_end=END+timedelta(minutes=10);book,_=window(start=next_end-timedelta(minutes=5))
    clock[0]=next_end+timedelta(seconds=12)
    result=writer.deliver(candidate(book,end=next_end))
    assert result['gap_from_previous'] is True
    assert writer.forward._records()[1][-1]['price'] is None


def test_async_transport_interruption_never_appends_partial_window(tmp_path,monkeypatch):
    from scripts import work9_ls_forward as runner
    writer,clock,_=sink(tmp_path)
    class Socket:
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def send(self,payload):pass
        async def recv(self):raise ConnectionResetError('synthetic secret must never enter journal')
    monkeypatch.setattr(runner,'read_demo_token',lambda *args:'synthetic-token')
    result=asyncio.run(runner.run(writer,credentials=lambda:('k','s'),duration=1,
        connect=lambda *args,**kw:Socket(),clock=lambda:clock[0]))
    assert result['new_observations']==0
    assert any(r['kind']=='DISCONNECTED' for r in writer.journal.records())
    assert 'synthetic secret' not in str(writer.journal.records())
