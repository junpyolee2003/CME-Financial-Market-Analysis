"""Entitled futures tick-to-bar seam. Inactive until an actual adapter supplies ticks.
Empty intervals are never filled. Contract changes create separate series.
"""
from dataclasses import dataclass
import re
from datetime import datetime,timezone
from math import isfinite
from typing import Protocol,Iterable
from services.integration.futures_options import validate_identity
from services.runtime.store import RuntimeStateStore

@dataclass(frozen=True)
class FuturesTick:
    asset:str
    contract:str
    event_time:datetime
    received_at:datetime
    price:float
    size:float
    provider:str
    entitlement_status:str
    declared_delay_seconds:int

class FuturesProvider(Protocol):
    def ticks(self)->Iterable[FuturesTick]: ...

class BarBuilder:
    def __init__(self,seconds=60):
        if seconds not in (60,300,600,900,3600,14400): raise ValueError('Unsupported actual tick interval')
        self.seconds=seconds;self.current={};self.last={}
    def accept(self,tick:FuturesTick):
        validate_identity(tick.asset,tick.contract)
        if not re.search(r'[FGHJKMNQUVXZ]\d{1,4}$',tick.contract): raise ValueError('Dated actual futures contract required')
        if tick.entitlement_status not in {'ENTITLED','REALTIME_ENTITLED'}: raise ValueError('Entitlement required')
        if tick.event_time.tzinfo is None or tick.received_at.tzinfo is None or not tick.provider or not all(isfinite(x) for x in (tick.price,tick.size)) or tick.size<0 or tick.declared_delay_seconds<0: raise ValueError('Invalid tick')
        key=(tick.asset,tick.contract,tick.provider)
        if key in self.last and tick.event_time<=self.last[key]: raise ValueError('Out-of-order or duplicate tick requires adapter reconciliation')
        if tick.received_at<tick.event_time: raise ValueError('Future timestamp')
        self.last[key]=tick.event_time
        bucket=int(tick.event_time.timestamp())//self.seconds*self.seconds
        old=self.current.get(key);closed=old if old and old['bucket']!=bucket else None
        if not old or closed:
            old={'asset':tick.asset,'contract':tick.contract,'bucket':bucket,'event_time':datetime.fromtimestamp(bucket,timezone.utc).isoformat(),'interval_seconds':self.seconds,
                'open':tick.price,'high':tick.price,'low':tick.price,'close':tick.price,'volume':0,'source':tick.provider,
                'source_role':'ACTUAL_CONTRACT_TRADE_BARS','actual_contract':True,'continuous_research_series':False}
            self.current[key]=old
        old.update(high=max(old['high'],tick.price),low=min(old['low'],tick.price),close=tick.price,volume=old['volume']+tick.size,
                   source_timestamp=tick.event_time.isoformat(),received_at=tick.received_at.isoformat(),realtime_claim=False,
                   declared_delay_seconds=tick.declared_delay_seconds,freshness_status='DELAYED' if tick.declared_delay_seconds else 'UNKNOWN')
        # A realtime label requires a runtime freshness check, not merely entitlement.
        return closed

class LiveFeedPipeline:
    def __init__(self,store=None,seconds=60): self.store=store or RuntimeStateStore();self.builder=BarBuilder(seconds)
    def consume(self,provider:FuturesProvider):
        for tick in provider.ticks():
            closed=self.builder.accept(tick)
            if closed:
                dataset=f'{tick.asset}_{tick.contract}_{self.builder.seconds}'
                prior=self.store.read('futures',dataset) or {'bars':[]}
                self.store.write('futures',dataset,{'bars':(prior['bars']+[closed])[-5000:],'last_successful_update':tick.received_at.isoformat(),'provider':tick.provider})
