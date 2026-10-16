"""Completed NQ features and synchronized, segment-safe future research labels."""
from dataclasses import dataclass, asdict
from datetime import timedelta
from statistics import pstdev
import math
from ..technical import features as technical
from ...core import Bar
from ..validation import content_hash
from .contract import Cell, DICTIONARY, timestamp, snapshot, number

@dataclass(frozen=True)
class PriceObservation:
    close_time: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    received_at: str | None
    segment: str
    source: str
    source_hash: str
    instrument: str
    role: str = 'UNVERIFIED'
    completed: bool = True
    def __post_init__(self):
        timestamp(self.close_time)
        if self.received_at: timestamp(self.received_at)
        if not all(number(getattr(self,n)) for n in ('open','high','low','close','volume')): raise ValueError('INVALID_OHLCV')
        if self.low<=0 or self.volume<0 or not self.low<=min(self.open,self.close)<=max(self.open,self.close)<=self.high: raise ValueError('INVALID_OHLCV')
        if len(self.source_hash)!=64 or not all((self.segment,self.source,self.instrument)): raise ValueError('PRICE_PROVENANCE_REQUIRED')

def ordered(prices):
    if any(timestamp(a.close_time)>=timestamp(b.close_time) for a,b in zip(prices,prices[1:])): raise ValueError('UNIQUE_ORDERED_PRICES_REQUIRED')

def aggregate(prices,minutes,asof):
    """UTC right-end 5m -> 15m/60m. Partial buckets, gaps and segment/roll crossings excluded."""
    ordered(prices)
    if minutes not in (15,60): raise ValueError('SUPPORTED_AGGREGATION_REQUIRED')
    buckets={};now=timestamp(asof)
    for p in prices:
        t=timestamp(p.close_time)
        if not p.completed or p.received_at is None or max(t,timestamp(p.received_at))>now:continue
        if int(t.timestamp())%300 or t.microsecond: raise ValueError('FIVE_MINUTE_END_ALIGNMENT_REQUIRED')
        end=math.ceil(t.timestamp()/(minutes*60))*minutes*60
        buckets.setdefault(end,[]).append(p)
    out=[]
    for end,rows in sorted(buckets.items()):
        if len(rows)!=minutes//5 or timestamp(rows[-1].close_time).timestamp()!=end:continue
        if len({(p.segment,p.instrument,p.source,p.role) for p in rows})!=1:continue
        if any(timestamp(b.close_time)-timestamp(a.close_time)!=timedelta(minutes=5) for a,b in zip(rows,rows[1:])):continue
        a,b=rows[0],rows[-1]
        out.append(PriceObservation(b.close_time,a.open,max(p.high for p in rows),min(p.low for p in rows),b.close,sum(p.volume for p in rows),
                                   max(rows,key=lambda p:timestamp(p.received_at)).received_at,a.segment,a.source,content_hash([asdict(p) for p in rows]),a.instrument,a.role))
    return out

def technical_cells(prices,frame,asof):
    if frame not in ('5m','15m','1h','1d'): raise ValueError('UNSUPPORTED_FRAME')
    ordered(prices);now=timestamp(asof)
    rows=[p for p in prices if p.completed and p.received_at and max(timestamp(p.close_time),timestamp(p.received_at))<=now]
    if not rows:return []
    if any(p.instrument!='NQ_CONTINUOUS' for p in rows): raise ValueError('ANALYTICAL_NQ_CONTINUOUS_REQUIRED_NO_MNQ_OR_YAHOO_SUBSTITUTION')
    # No calculation over roll/gap boundary. Daily calendar validity must come from feed provenance.
    tail=[rows[-1]]; step={'5m':5,'15m':15,'1h':60}.get(frame)
    for p in reversed(rows[:-1]):
        if p.segment!=tail[-1].segment or (step and timestamp(tail[-1].close_time)-timestamp(p.close_time)!=timedelta(minutes=step)):break
        tail.append(p)
    rows=list(reversed(tail))[-220:]
    bars=[Bar(timestamp(p.close_time),p.open,p.high,p.low,p.close,p.volume) for p in rows]
    f=technical(bars)
    if f['status']=='INSUFFICIENT_HISTORY':return []
    atr=max(f['atr14'],.25);close=rows[-1].close
    vals={'return1':close/rows[-2].close-1,'realized_vol20':pstdev([b.close/a.close-1 for a,b in zip(rows[-21:-1],rows[-20:])]),
          'atr14':f['atr14'],'bb_position':(close-f['bb']['lower'])/(f['bb']['upper']-f['bb']['lower']) if f['bb']['upper']>f['bb']['lower'] else None,
          'bb_width':(f['bb']['upper']-f['bb']['lower'])/close,'macd_atr':f['macd']['histogram']/atr,'volume_ratio20':f['volume_ratio20']}
    for p in (20,50,100,200):
        vals[f'ma{p}_distance_atr']=f['ma_distance_atr'][str(p)];vals[f'ma{p}_slope_atr']=f['ma_slope_atr'][str(p)]
    for ratio in ('0.236','0.382','0.5','0.618','0.786'):
        level=f['fibonacci'].get(ratio);vals['fib'+ratio+'_distance_atr']=(close-level)/atr if level is not None else None
    for kind in ('HIGH','LOW'):
        trend=f['causal_trendlines'].get(kind);vals['trend_'+kind+'_distance_atr']=(close-trend['level_now'])/atr if trend else None
    at=max(timestamp(p.received_at) for p in rows).isoformat();p=rows[-1];sha=content_hash([asdict(p) for p in rows])
    role='VERIFIED_PIT' if all(p.role=='VERIFIED_PIT' for p in rows) else ('SYNTHETIC_QA_ONLY' if all(p.role=='SYNTHETIC_QA_ONLY' for p in rows) else 'UNVERIFIED')
    return [Cell(frame+'.'+n,v,p.close_time,p.close_time,at,max(timestamp(p.close_time),timestamp(at)).isoformat(),p.source,sha,'completed_technical.v1','1',DICTIONARY[frame+'.'+n]['unit'],role) for n,v in vals.items()]

def feature_row(prices,asof,external=(),daily=()):
    cells=list(external)+technical_cells(prices,'5m',asof)
    for frame,minutes in [('15m',15),('1h',60)]: cells+=technical_cells(aggregate(prices,minutes,asof),frame,asof)
    if daily: cells+=technical_cells(daily,'1d',asof)
    return snapshot(cells,asof)

def targets(nq,mnq,horizon_minutes):
    """NQ labels with separate actual MNQ outcomes/cost basis. No future targets as features."""
    if horizon_minutes not in (5,15,60): raise ValueError('RESEARCH_HORIZON_REQUIRED')
    ordered(nq);ordered(mnq);execution={p.close_time:p for p in mnq};k=horizon_minutes//5;out={}
    for i,a in enumerate(nq[:-k]):
        rows=nq[i:i+k+1]; times=[p.close_time for p in rows]
        if not all(t in execution for t in times):continue
        trades=[execution[t] for t in times]
        if any(p.instrument!='NQ_CONTINUOUS' for p in rows) or any(not p.instrument.startswith('MNQ') or p.instrument=='MNQ_CONTINUOUS' for p in trades): raise ValueError('TARGET_INSTRUMENT_ROLES_REQUIRED')
        if len({p.segment for p in rows})!=1 or len({(p.segment,p.instrument) for p in trades})!=1:continue
        if any(not p.completed for p in rows+trades):continue
        if any(timestamp(b.close_time)-timestamp(a.close_time)!=timedelta(minutes=5) for a,b in zip(rows,rows[1:])):continue
        # An actual entry is not promised at the decision close; close-to-close is research only.
        e=trades[0].close
        out[a.close_time]={'return':rows[-1].close/a.close-1,'execution_return':trades[-1].close/e-1,
                          'adverse_long':max(0,1-min(p.low for p in trades[1:])/e),
                          'adverse_short':max(0,max(p.high for p in trades[1:])/e-1),'entry_price':e,
                          'label_end_utc':rows[-1].close_time,'segment':a.segment,
                          'scope':'CLOSE_TO_CLOSE_RESEARCH_NOT_EXECUTABLE_FILL'}
    return out
