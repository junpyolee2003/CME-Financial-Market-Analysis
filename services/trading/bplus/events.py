"""PIT event scenarios and observation-only shock classification."""
from dataclasses import dataclass,asdict
from datetime import timedelta
from ..data import utc

@dataclass(frozen=True)
class EventScenario:
    event_id:str
    version:str
    kind:str
    known_at_utc:str
    scheduled_at_utc:str
    source_url:str
    source_hash:str
    conditions:tuple[str,...]=()
    published_at_utc:str|None=None
    received_at_utc:str|None=None
    corrected_at_utc:str|None=None
    actual_value:float|None=None
    def snapshot(self,now):
        t=utc(now);scheduled=utc(self.scheduled_at_utc)
        if utc(self.known_at_utc)>t or len(self.source_hash)!=64:raise ValueError('EVENT_SCHEDULE_NOT_KNOWN_ASOF')
        result=asdict(self);available=None
        if self.actual_value is not None:
            if not self.published_at_utc or not self.received_at_utc:raise ValueError('EVENT_ACTUAL_RECEIPT_REQUIRED')
            available=max(utc(self.published_at_utc),utc(self.received_at_utc),utc(self.corrected_at_utc) if self.corrected_at_utc else utc(self.published_at_utc))
            if available>t:
                for key in ('actual_value','published_at_utc','received_at_utc','corrected_at_utc'):result[key]=None
        delta=(scheduled-t).total_seconds()
        phase='PREPARE' if delta>86400 else 'WATCH' if delta>1800 else 'RESTRICT' if delta>0 else 'RELEASE' if delta>-60 else 'DISCOVERY' if delta>-1800 else 'POST_EVENT'
        result.update(phase=phase,available_at_utc=available.isoformat() if available and available<=t else None,
                      horizon='DETAIL_30D' if scheduled<=t+timedelta(days=30) else 'UNCERTAIN_MEDIUM_TERM_90D',
                      future_scenario_is_backtest=False,execution_permitted=False)
        return result


def calendar(events,now):
    t=utc(now);result=[]
    for event in events:
        if t-timedelta(days=1)<=utc(event.scheduled_at_utc)<=t+timedelta(days=90):result.append(event.snapshot(t))
    return sorted(result,key=lambda e:e['scheduled_at_utc'])


def classify_reaction(initial_move,current_move,confirmed_5m,cross_asset_agreement):
    if not initial_move:return 'UNCERTAIN'
    if confirmed_5m>=2 and cross_asset_agreement and current_move*initial_move>0 and abs(current_move)>=abs(initial_move)*.6:return 'CONFIRMED_SHIFT'
    if abs(current_move)<abs(initial_move)*.5 or current_move*initial_move<0:return 'REVERSION'
    return 'INITIAL_SHOCK' if confirmed_5m==0 else 'UNCERTAIN'
