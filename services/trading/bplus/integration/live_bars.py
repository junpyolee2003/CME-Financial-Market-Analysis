"""Bounded OVC diagnostics and completed UTC 5m bars, without account I/O.

OVC's cumulative volume is a continuity counter, not an exchange trade ID.
Raw feed incompleteness never becomes a certified OHLCV observation. The
default caller confirms the contemporaneous bar through existing o3103.
"""
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
import re
from ...ls_mnq_ws_probe import parse_ovc
from .ls_research import normalize_ls, five_minute_bars
from .runtime import bars_payload
from ..quant.contract import timestamp
from ..validation import content_hash


def floor5(at):
    return at.replace(minute=at.minute//5*5, second=0, microsecond=0)


def utc(at):
    return timestamp(at.isoformat()) if isinstance(at, datetime) else timestamp(at)


def whole(value, *, positive=False):
    if isinstance(value, bool) or value is None:
        raise ValueError('INVALID_VOLUME')
    try:
        n = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError('INVALID_VOLUME') from exc
    if not n.is_finite() or n < int(positive) or n != n.to_integral_value() or n > 10**15:
        raise ValueError('INVALID_VOLUME')
    return int(n)


@dataclass(frozen=True)
class Trade:
    contract: str
    event_at: datetime
    received_at: datetime
    price: float
    size: int | None
    cumulative: int | None
    session: str | None

    @property
    def identity(self):
        return (self.session, self.cumulative) if self.session and self.cumulative is not None else None


def decode_trade(frame, contract, received_at):
    received = utc(received_at)
    if isinstance(frame,dict) and isinstance(frame.get('body'),dict) and isinstance(frame['body'].get('curpr'),bool):
        raise ValueError('INVALID_PRICE_TICK')
    parsed = parse_ovc(frame, contract, received)
    if parsed is None or not parsed['timestamp_parseable']:
        raise ValueError('INVALID_OVC_PRICE_CONTRACT_OR_TIME')
    event = utc(parsed['event_timestamp_utc'])
    if not 0 <= (received-event).total_seconds() <= 2:
        raise ValueError('FUTURE_OR_DELAYED_OVC')
    if Decimal(str(parsed['price'])) % Decimal('.25'):
        raise ValueError('INVALID_PRICE_TICK')
    body = frame['body']; size = cumulative = None
    # Missing quantity fields permits chart-assisted PRICE diagnostics only.
    # Present but invalid fields are corruption, not an implicit zero volume.
    if 'trdq' in body:
        size = whole(body['trdq'], positive=True)
    if 'totq' in body:
        cumulative = whole(body['totq'], positive=True)
    if cumulative is not None and size is not None and cumulative < size:
        raise ValueError('CUMULATIVE_VOLUME_BELOW_TRADE')
    session = str(body.get('ovsdate',''))
    try:
        if not re.fullmatch(r'\d{8}',session):
            raise ValueError()
        datetime.strptime(session,'%Y%m%d')
    except ValueError:
        session = None
    return Trade(contract,event,received,parsed['price'],size,cumulative,session)


class LiveBars:
    """Only full windows after connection/restart, never a partial first bar."""
    def __init__(self, contract):
        if not re.fullmatch(r'MNQ[HMUZ]\d{2}',contract):
            raise ValueError('EXACT_QUARTERLY_MNQ_CONTRACT_REQUIRED')
        self.contract=contract; self.connected=False; self.epoch=None
        self.buckets={}; self.previous=None; self.seen={}; self.watermark=None
        self.last_received=None; self.finalized=None; self.losses=0

    def connect(self, now):
        self.connected=True; self.epoch=utc(now); self.previous=None; self.seen={}; self.watermark=None
        self.buckets={}; self.last_received=None

    def disconnect(self):
        self.connected=False; self.buckets={}; self.previous=None; self.watermark=None

    def _bucket(self, start):
        return self.buckets.setdefault(start,{'trades':[],'faults':set(),'volume_complete':True})

    def fault(self, now, reason, event_at=None):
        current=floor5(utc(now))
        for start in {current,floor5(utc(event_at)) if event_at else current-timedelta(minutes=5)}:
            self._bucket(start)['faults'].add(reason)
        self.losses+=1

    def add(self, frame, received_at):
        now=utc(received_at)
        if not self.connected:
            raise ValueError('STREAM_DISCONNECTED')
        try:
            trade=decode_trade(frame,self.contract,now)
        except (ValueError,TypeError,KeyError) as exc:
            # Codes are our fixed messages, never raw provider content.
            self.fault(now,'INVALID_EVENT')
            return {'status':'QUARANTINED','reason':'INVALID_EVENT'}
        start=floor5(trade.event_at); bucket=self._bucket(start)
        if self.finalized and start+timedelta(minutes=5)<=self.finalized:
            return {'status':'QUARANTINED','reason':'SEALED_INTERVAL_LATE_EVENT'}
        payload=(trade.event_at.isoformat(),trade.price,trade.size)
        if trade.identity is not None and trade.identity in self.seen:
            if self.seen[trade.identity]==payload:
                return {'status':'DUPLICATE','reason':'SAME_SESSION_CUMULATIVE_AND_VALUES'}
            self.fault(now,'CONFLICTING_EVENT',trade.event_at)
            return {'status':'QUARANTINED','reason':'CONFLICTING_EVENT'}
        prior=self.previous
        if prior and (trade.event_at<prior.event_at or now<prior.received_at):
            self.fault(now,'REVERSED_EVENT',trade.event_at)
            return {'status':'QUARANTINED','reason':'REVERSED_EVENT'}
        if prior and (trade.received_at-prior.received_at).total_seconds()>20:
            # Conservatively invalidate all windows spanning an idle/data gap.
            edge=floor5(prior.event_at)
            while edge<=start:
                self._bucket(edge)['faults'].add('RECEIVE_GAP');edge+=timedelta(minutes=5)
        complete=trade.identity is not None and trade.size is not None
        if prior and complete and prior.identity is not None and prior.size is not None:
            if trade.session!=prior.session:
                bucket['faults'].add('SESSION_COUNTER_RESET')
                complete=False
            elif trade.cumulative-prior.cumulative!=trade.size:
                # A skipped cumulative quantity means even tick OHLC is uncertain.
                self.fault(now,'CUMULATIVE_GAP',trade.event_at)
                if floor5(prior.event_at)!=start:
                    prior_bucket=self._bucket(floor5(prior.event_at))
                    prior_bucket['faults'].add('CUMULATIVE_GAP');prior_bucket['volume_complete']=False
                complete=False
        elif prior is not None:
            complete=False
        bucket['volume_complete'] &= complete
        bucket['trades'].append(trade)
        if trade.identity is not None:
            self.seen[trade.identity]=payload
        if len(self.seen)>100000:
            # Old intervals can no longer enter Forward; keep memory bounded.
            self.seen=dict(list(self.seen.items())[-50000:])
        self.previous=trade;self.last_received=now;self.watermark=trade.event_at
        # Keep no more than two hours of diagnostic bars during chart failures.
        self.buckets={k:v for k,v in self.buckets.items() if now-k<timedelta(hours=2)}
        return {'status':'ACCEPTED','volume_fields_complete':complete}

    def window(self, end, now):
        end=utc(end);now=utc(now);start=end-timedelta(minutes=5)
        if end!=floor5(end) or not 3 <= (now-end).total_seconds() <= 60:
            raise ValueError('BAR_NOT_MATURE_OR_OVER_60_SECONDS')
        if not self.connected or self.epoch is None or self.epoch>start:
            raise ValueError('PARTIAL_OR_RESTART_WINDOW')
        if not self.last_received or (now-self.last_received).total_seconds()>20:
            raise ValueError('STREAM_SILENT_OR_DISCONNECTED')
        if self.watermark is None or self.watermark<end:
            raise ValueError('NO_POST_CLOSE_STREAM_WATERMARK')
        bucket=self.buckets.get(start)
        if not bucket or not bucket['trades']:
            raise ValueError('NO_OBSERVED_TRADES')
        # A volume-counter jump may reflect coalesced OVC messages. It cannot
        # supply tick OHLCV, but the caller may confirm a fresh full chart bar.
        # Transport gaps, bad events and reversed clocks are never exempted.
        blocking=bucket['faults']-{'CUMULATIVE_GAP'}
        if blocking:
            raise ValueError(sorted(blocking)[0])
        trades=bucket['trades']
        return {'close_time':end.isoformat(),'open':trades[0].price,'high':max(t.price for t in trades),
            'low':min(t.price for t in trades),'close':trades[-1].price,
            'volume':sum(t.size or 0 for t in trades),
            'volume_complete':bucket['volume_complete'], 'trade_messages':len(trades),
            'stream_diagnostics':sorted(bucket['faults']),
            'first_event_at':trades[0].event_at.isoformat(),'last_event_at':trades[-1].event_at.isoformat(),
            'event_clock_basis':'OVC_KORDATE_KORTM_KST_TO_UTC',
            'identity_basis':'OVSDATE_AND_TOTQ_CONTINUITY_NOT_EXCHANGE_TRADE_ID',
            'session':trades[-1].session,'first_cumulative':trades[0].cumulative,'last_cumulative':trades[-1].cumulative,
            'first_received_at':trades[0].received_at.isoformat(),
            'last_received_at':trades[-1].received_at.isoformat()}


def confirm_chart(rows, *, contract, end, received_at, diagnostic):
    """Contemporaneous o3103 END/Chicago research convention, no backfill API.

    Five complete one-minute rows, acquired after close during a fully watched
    stream window. Unknown stream volume is replaced ONLY by these actual
    chart quantities, explicitly marked as chart-assisted rather than ticks.
    """
    end=utc(end);received=utc(received_at)
    if not 0 <= (received-end).total_seconds() <= 60:
        raise ValueError('CHART_NOT_RECEIVED_WITHIN_60_SECONDS')
    raw=[{'symbol':contract,'provider_local_label':r['local_date']+r['local_time'],
        'source_received_at_utc':received.isoformat(),**{k:r[k] for k in ('open','high','low','close','volume')}} for r in rows]
    normalized=normalize_ls(raw,contract=contract,asof=received.isoformat())
    bars=five_minute_bars(normalized['rows'],asof=received.isoformat())
    found=[b for b in bars if b.close_time==end]
    if len(found)!=1:
        raise ValueError('FIVE_EXACT_COMPLETED_MINUTES_REQUIRED')
    result=bars_payload(found)[0]
    if diagnostic['volume_complete']:
        if any(result[k]!=diagnostic[k] for k in ('open','high','low','close','volume')):
            raise ValueError('OVC_CHART_OHLCV_MISMATCH')
    elif result['high']<diagnostic['high'] or result['low']>diagnostic['low']:
        raise ValueError('OVC_PRICE_OUTSIDE_CHART_RANGE')
    return {'bar':result,'contract':contract,'received_at':received.isoformat(),
        'source':'LS_DEMO_OVC_PLUS_O3103_CONTEMPORANEOUS',
        'chart_clock_policy':'LS_CHICAGO_END_RESEARCH_ACCEPTED_20261018',
        'ovc_volume_continuity_checked':diagnostic['volume_complete'],
        'chart_rows_hash':content_hash(raw),'diagnostic':diagnostic,'execution_permitted':False}
