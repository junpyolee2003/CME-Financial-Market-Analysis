"""Provider-neutral read-only MNQ feed contracts, pagination, rate pacing, and reconnect.

No account/order routes or credentials. Providers must supply verified UTC event
and bar-close times; receive times are never substituted for exchange times.
"""
import asyncio
from dataclasses import dataclass
from datetime import datetime,timedelta,timezone
from math import isfinite
from .core import Bar
from .data import CONTRACT,BarArchive,DatasetIdentity,utc

@dataclass(frozen=True)
class Tick:
    contract:str
    event_at_utc:datetime
    received_at_utc:datetime
    price:float
    trade_volume:float
    event_id:str
    provider:str
    source_role:str='UNVERIFIED'
    entitlement_verified:bool=False
    timestamp_verified:bool=False
    def __post_init__(self):
        if not CONTRACT.fullmatch(self.contract) or not self.provider or not self.event_id:
            raise ValueError('INVALID_TICK_IDENTITY')
        if not isfinite(self.price) or self.price<=0 or not isfinite(self.trade_volume) or self.trade_volume<0:
            raise ValueError('INVALID_TICK_VALUES')
        utc(self.event_at_utc);utc(self.received_at_utc)

class MinuteBuilder:
    def __init__(self,contract):
        if not CONTRACT.fullmatch(contract):raise ValueError('INVALID_CONTRACT')
        self.contract=contract;self.current=None;self.previous_event=None;self.seen=set()
    def accept(self,tick:Tick):
        if abs(tick.price/0.25-round(tick.price/0.25))>1e-8:
            raise ValueError('MNQ_TICK_ALIGNMENT_REQUIRED')
        if tick.contract!=self.contract or tick.source_role!='ACTUAL_CME_CONTRACT_REALTIME' or not tick.entitlement_verified or not tick.timestamp_verified:
            raise ValueError('VERIFIED_ACTUAL_MNQ_TICK_REQUIRED')
        t,received=utc(tick.event_at_utc),utc(tick.received_at_utc)
        if not -2<=(received-t).total_seconds()<=90:
            raise ValueError('STALE_OR_FUTURE_TICK')
        if tick.event_id in self.seen:return None
        if self.previous_event and t<self.previous_event:raise ValueError('OUT_OF_ORDER_TICK')
        self.previous_event=t;self.seen.add(tick.event_id)
        if len(self.seen)>10000:self.seen={tick.event_id}
        end=datetime.fromtimestamp((int(t.timestamp())//60+1)*60,timezone.utc)
        closed=None
        if self.current and end!=self.current['end']:
            b=self.current;closed=Bar(b['end'],b['open'],b['high'],b['low'],b['close'],b['volume'])
            self.current=None
        if self.current is None:
            self.current={'end':end,'open':tick.price,'high':tick.price,'low':tick.price,'close':tick.price,'volume':tick.trade_volume}
        else:
            self.current['high']=max(self.current['high'],tick.price);self.current['low']=min(self.current['low'],tick.price)
            self.current['close']=tick.price;self.current['volume']+=tick.trade_volume
        # Never force-complete an unfinished candle or fill a market gap.
        return closed

async def archive_history(fetch_page,identity:DatasetIdentity,archive:BarArchive,max_pages=100,min_interval_seconds=1):
    """fetch_page(cursor) -> {identity, bars:[Bar], next_cursor}. Tests inject FAKE IO.

    A provider-specific o3103 adapter still needs verified timestamp semantics and
    entitlements. Never label an arbitrary input as verified live history.
    """
    if max_pages<1 or min_interval_seconds<0:raise ValueError('INVALID_PAGINATION_POLICY')
    cursor=None;seen=set();counts=[]
    for page in range(max_pages):
        response=await fetch_page(cursor)
        if response.get('identity')!=identity:
            raise ValueError('HISTORY_SOURCE_OR_CONTRACT_MISMATCH')
        bars=response.get('bars')
        if not isinstance(bars,list) or not bars:
            raise ValueError('EMPTY_OR_INVALID_HISTORY_PAGE')
        bars=sorted(bars,key=lambda b:utc(b.close_time))
        archive.append(bars,identity);counts.append(len(bars))
        cursor=response.get('next_cursor')
        if cursor is None:return {'pages':len(counts),'received_rows':sum(counts),'truncated':False,
                                 'retained_rows':len(archive.read(identity))}
        if not isinstance(cursor,str) or not cursor or cursor in seen:
            raise ValueError('REPEATED_OR_INVALID_HISTORY_CURSOR')
        seen.add(cursor)
        if page+1<max_pages:await asyncio.sleep(min_interval_seconds)
    return {'pages':len(counts),'received_rows':sum(counts),'truncated':True,'retained_rows':len(archive.read(identity))}

async def reconnect_stream(connect,max_retries=3,base_delay_seconds=1):
    """Bounded reconnect: the caller must reconcile state after every disconnect."""
    if max_retries<0 or base_delay_seconds<0:raise ValueError('INVALID_RECONNECT_POLICY')
    for attempt in range(max_retries+1):
        yield {'kind':'CONNECTING','attempt':attempt}
        try:
            async for tick in connect():yield {'kind':'TICK','tick':tick}
            yield {'kind':'DISCONNECTED','new_entries_allowed':False}
        except (OSError,TimeoutError):
            yield {'kind':'DISCONNECTED','new_entries_allowed':False}
        if attempt<max_retries:await asyncio.sleep(base_delay_seconds*(2**attempt))
    yield {'kind':'STOPPED','new_entries_allowed':False}
