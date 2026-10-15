"""Confirmed fills and official qualification are different ledgers."""
from dataclasses import dataclass
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from ..data import utc

@dataclass(frozen=True)
class WeeklyRule:
    version:str='UNVERIFIED'
    verified:bool=False
    evidence_url:str=''
    evidence_sha256:str=''
    timezone:str='UTC'
    week_start_weekday:int=0
    week_start_hour:int=0
    count_basis:str='UNKNOWN'
    scope:str='UNVERIFIED'
    def __post_init__(self):
        ZoneInfo(self.timezone)
        if not 0<=self.week_start_weekday<=6 or not 0<=self.week_start_hour<=23:raise ValueError('INVALID_WEEK_BOUNDARY')
        if self.verified and (not self.evidence_url or len(self.evidence_sha256)!=64 or self.count_basis not in ('ENTRY_ORDER_FIRST_FILL','COMPLETED_ROUND_TRIP')):
            raise ValueError('OFFICIAL_RULE_EVIDENCE_REQUIRED')
    def bounds(self,now):
        t=utc(now).astimezone(ZoneInfo(self.timezone))
        start=(t-timedelta(days=(t.weekday()-self.week_start_weekday)%7)).replace(hour=self.week_start_hour,minute=0,second=0,microsecond=0)
        if start>t:start-=timedelta(days=7)
        return start,start+timedelta(days=7)


def governor(fills,now,rule=WeeklyRule(),remaining_open_seconds=None):
    start,end=rule.bounds(now);seen={};records=[]
    for f in fills:
        if f.get('confirmed') is not True or f.get('quantity',0)<=0:continue
        if f['execution_id'] in seen:
            if seen[f['execution_id']]!=f:raise ValueError('CONFLICTING_DUPLICATE_EXECUTION')
            continue
        seen[f['execution_id']]=f
        if start<=utc(f['at_utc'])<end:records.append(f)
    entry_orders={f['order_id'] for f in records if f['kind']=='ENTRY'}
    closed={f['trade_id'] for f in records if f['kind']=='EXIT' and f.get('trade_fully_closed') is True}
    known=rule.verified
    count=len(entry_orders if rule.count_basis=='ENTRY_ORDER_FIRST_FILL' else closed) if known else None
    wall_seconds=max(0,(end-utc(now)).total_seconds())
    urgent=count is None or count<2
    return {'rule_status':'VERIFIED_'+rule.scope if known else 'RULE_UNVERIFIED','weekly_rule_version':rule.version,
            'weekly_qualified_trade_count':count,'observed_entry_orders':len(entry_orders),'observed_completed_trades':len(closed),
            'target_minimum':2,'shortfall':max(0,2-count) if count is not None else None,
            'week_start_utc':start.isoformat(),'week_end_utc':end.isoformat(),'qualification_scope':rule.scope,'boundary_is_official':known and rule.scope=='OFFICIAL_VERIFIED',
            'remaining_open_seconds':remaining_open_seconds,'remaining_wall_seconds_research_only':wall_seconds,
            'urgent_evaluation':urgent,'deadline_risk':'UNKNOWN_RULE' if not known else 'HIGH' if urgent and (remaining_open_seconds is None or remaining_open_seconds<86400) else 'MONITOR' if urgent else 'SATISFIED',
            'evaluation_interval_seconds':60 if urgent else 300,
            'warning':'NO_SAFE_CANDIDATE_MUST_NOT_FORCE_TRADE' if urgent else None,'risk_override_allowed':False,
            'contest_score_formula':'UNVERIFIED_RETURN_PLUS_MDD','execution_permitted':False}
