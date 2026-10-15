"""PIT layer contract and NQ-continuous -> actual MNQ price bridge."""
from dataclasses import dataclass,field
from datetime import datetime,timedelta
from math import isfinite
import re
from .policy import finite
from ..core import Bar
from ..data import utc,CONTRACT
FRAMES=('1w','1d','1h','15m','10m','5m','1m')
MAX_AGE={'1w':10*86400,'1d':5*86400,'1h':7200,'15m':1800,'10m':1200,'5m':600,'1m':120}

@dataclass(frozen=True)
class Layer:
    name:str
    version:str
    available_at_utc:str
    published_at_utc:str
    received_at_utc:str
    observed_at_utc:str
    data_hash:str
    pit_verified:bool=False
    bias:int=0
    descriptive_only:bool=True
    def blockers(self,now,max_age):
        try:
            observed,pub,received,available=[utc(x) for x in (self.observed_at_utc,self.published_at_utc,self.received_at_utc,self.available_at_utc)]
            if not observed<=pub<=available or received>available or available>utc(now):return ['LAYER_PIT_TIME_INVALID:'+self.name]
            if (utc(now)-available).total_seconds()>max_age:return ['LAYER_STALE:'+self.name]
        except (ValueError,TypeError):return ['LAYER_TIMESTAMP_MISSING:'+self.name]
        if not self.pit_verified or len(self.data_hash)!=64 or not self.version or self.bias not in (-1,0,1):return ['LAYER_UNVERIFIED:'+self.name]
        return []

@dataclass(frozen=True)
class Frame:
    interval:str
    bars:tuple[Bar,...]
    available_at_utc:str
    source_role:str
    data_hash:str
    completed:bool=False
    roll_verified:bool=False
    def blockers(self,now):
        if not self.bars:return ['FRAME_MISSING:'+self.interval]
        if self.interval not in FRAMES:return ['FRAME_UNKNOWN']
        if not self.completed or not self.roll_verified or len(self.data_hash)!=64:return ['FRAME_IDENTITY_OR_COMPLETION:'+self.interval]
        if self.source_role not in ('VERIFIED_NQ_CONTINUOUS','SYNTHETIC_QA_ONLY'):return ['FRAME_SOURCE_UNVERIFIED:'+self.interval]
        t=utc(now)
        if utc(self.available_at_utc)>t or utc(self.bars[-1].close_time)>utc(self.available_at_utc):return ['FRAME_FUTURE:'+self.interval]
        if any(a.close_time>=b.close_time for a,b in zip(self.bars,self.bars[1:])):return ['FRAME_UNSORTED:'+self.interval]
        if (t-utc(self.bars[-1].close_time)).total_seconds()>MAX_AGE[self.interval]:return ['FRAME_STALE:'+self.interval]
        return []

@dataclass(frozen=True)
class PriceBridge:
    mnq_contract:str
    nq_active_contract:str
    quote_at_utc:str
    continuous_price:float
    active_nq_price:float
    mnq_price:float
    roll_method:str
    evidence_hash:str
    verified:bool=False
    def blockers(self,now):
        if not CONTRACT.fullmatch(self.mnq_contract) or self.nq_active_contract!='NQ'+self.mnq_contract[3:]:return ['CONTRACT_MONTH_MISMATCH']
        if not self.verified or len(self.evidence_hash)!=64 or self.roll_method!='SYNCHRONIZED_ADDITIVE_OFFSET':return ['PRICE_BRIDGE_UNVERIFIED']
        if not finite(self.continuous_price,self.active_nq_price,self.mnq_price) or min(self.continuous_price,self.active_nq_price,self.mnq_price)<=0:return ['PRICE_BRIDGE_NONFINITE']
        if any(abs(x/.25-round(x/.25))>1e-8 for x in (self.active_nq_price,self.mnq_price)):return ['ACTUAL_CONTRACT_OFF_TICK']
        age=(utc(now)-utc(self.quote_at_utc)).total_seconds()
        if age<0 or age>2:return ['PRICE_BRIDGE_STALE_OR_FUTURE']
        return []
    def to_mnq(self,level,now):
        if self.blockers(now):raise ValueError('MNQ_ABSOLUTE_PRICE_MAPPING_BLOCKED')
        return round((level+self.mnq_price-self.continuous_price)/.25)*.25


def data_blockers(frames,layers,bridge,now,stage1_approved,fixture=False):
    reasons=[]
    if not stage1_approved and not fixture:reasons.append('STAGE1_BLOCKED')
    for name in ('macro','tactical','news'):
        layer=layers.get(name)
        reasons+=layer.blockers(now,7*86400 if name=='macro' else 600) if layer else ['LAYER_MISSING:'+name]
    for name in FRAMES:
        frame=frames.get(name)
        reasons+=frame.blockers(now) if frame else ['FRAME_MISSING:'+name]
        if frame and (frame.interval!=name or (frame.source_role=='SYNTHETIC_QA_ONLY')!=fixture):reasons.append('FRAME_SCOPE_MISMATCH:'+name)
    reasons+=bridge.blockers(now) if bridge else ['PRICE_BRIDGE_MISSING']
    return reasons
