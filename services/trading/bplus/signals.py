"""Frozen-at-first-observation 1/2/3 completed 5m confirmation state."""
from dataclasses import dataclass,asdict
from datetime import timedelta
from hashlib import sha256
from ..data import utc

@dataclass(frozen=True)
class ConfirmationPolicy:
    version:str
    required_bars:int
    tick_buffer:int=1
    atr_fraction:float=.1
    max_wait_minutes:int=15
    def __post_init__(self):
        if self.required_bars not in (1,2,3) or type(self.tick_buffer) is not int or self.tick_buffer<1 or self.atr_fraction<0 or not 5<=self.max_wait_minutes<=15:raise ValueError('INVALID_RESEARCH_CONFIRMATION_POLICY')


def observe(state,bar,level,side,atr,policy,setup_id,*,available_at_utc,decision_time_utc):
    t=utc(bar.close_time)
    if t>utc(decision_time_utc) or utc(available_at_utc)>utc(decision_time_utc):raise ValueError('UNCOMPLETED_OR_FUTURE_BAR')
    if t.minute%5 or t.second or t.microsecond:raise ValueError('COMPLETED_5M_REQUIRED')
    if side not in ('LONG','SHORT') or atr<=0:raise ValueError('INVALID_SIGNAL_SETUP')
    cfg=asdict(policy);buffer=max(policy.tick_buffer*.25,policy.atr_fraction*atr)
    if state and state['status']=='WATCH':state=None
    if state:
        if state['setup_id']!=setup_id or state['policy']!=cfg or state['level']!=level or state['side']!=side:
            raise ValueError('FROZEN_CONFIRMATION_POLICY_CHANGED')
        if t<=utc(state['last_at']):return state
        if state['status'] in ('INVALIDATED','CONFIRMED'):return state
        buffer=state['buffer']
        if t-utc(state['last_at'])!=timedelta(minutes=5) or (t-utc(state['first_at'])).total_seconds()>policy.max_wait_minutes*60:
            return {**state,'status':'INVALIDATED','reason':'GAP_OR_TIMEOUT','last_at':t.isoformat()}
    beyond=bar.close>level+buffer if side=='LONG' else bar.close<level-buffer
    if not state:
        if not beyond:return {'status':'WATCH','setup_id':setup_id,'reason':'TOUCH_IS_NOT_CONFIRMATION'}
        state={'setup_id':setup_id,'policy':cfg,'level':level,'side':side,'buffer':buffer,'count':0,
               'first_at':t.isoformat(),'last_at':t.isoformat(),'status':'CONFIRMING'}
    if not beyond:return {**state,'status':'INVALIDATED','reason':'LEVEL_BOUNDARY_FAILED','last_at':t.isoformat()}
    count=state['count']+1
    result={**state,'count':count,'last_at':t.isoformat(),'status':'CONFIRMED' if count>=policy.required_bars else 'CONFIRMING'}
    if result['status']=='CONFIRMED':result['signal_id']='sig-'+sha256((setup_id+'|'+t.isoformat()+'|'+policy.version).encode()).hexdigest()[:24]
    return result
