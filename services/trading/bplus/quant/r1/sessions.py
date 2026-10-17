"""Explicit trusted session intervals; no assumed UTC day, holiday or DST rule."""
from datetime import timedelta,date
from ..contract import timestamp
from ..core_ml.portable import core_digest

class SessionCalendar:
    def __init__(self,manifest):
        if manifest.get('timezone')!='America/Chicago' or len(manifest.get('source_sha256',''))!=64 or not manifest.get('source_url') or not manifest.get('sessions'):raise ValueError('TRUSTED_SESSION_MANIFEST_REQUIRED')
        self.manifest=manifest;self.hash=core_digest(manifest);self.sessions=manifest['sessions'];self.minute_map={}
        for s in self.sessions:
            if not s.get('session_date') or not s.get('week_id'):raise ValueError('SESSION_ID_REQUIRED')
            for a,b in s['intervals_utc']:
                start,end=timestamp(a),timestamp(b)
                if start>=end or start.second or end.second or start.microsecond or end.microsecond:raise ValueError('SESSION_CLOSE_GRID_REQUIRED')
                t=start+timedelta(minutes=1)
                while t<=end:
                    if t in self.minute_map:raise ValueError('OVERLAPPING_SESSIONS')
                    self.minute_map[t]=s;t+=timedelta(minutes=1)
    def at(self,close_time):
        return self.minute_map.get(timestamp(close_time.isoformat() if hasattr(close_time,'isoformat') else close_time))
    def expected(self,s):
        return {t for t,session in self.minute_map.items() if session is s}

def session_bars(rows,calendar,period='1d'):
    if period not in ('1d','1w'):raise ValueError('DAILY_WEEKLY_ONLY')
    mapped={}
    for r in rows:
        t=timestamp(r['close_time_utc']);s=calendar.at(t)
        if s is None:raise ValueError('UNKNOWN_SPECIAL_SESSION')
        if t in mapped:raise ValueError('DUPLICATE_SESSION_MINUTE')
        mapped[t]=r
    daily=[]
    for s in calendar.sessions:
        expected=calendar.expected(s)
        if not expected or not expected<=mapped.keys():continue
        rs=[mapped[t] for t in sorted(expected)]
        if len({r['underlying_contract'] for r in rs})!=1 or len({r['adjustment_policy_id'] for r in rs})!=1:continue
        daily.append(_reduce(rs)|{'session_date':s['session_date'],'week_id':s['week_id'],'calendar_hash':calendar.hash,'complete_session':True})
    if period=='1d':return daily
    weeks=[]
    for week,expected_dates in calendar.manifest.get('complete_weeks',{}).items():
        ds=[r for r in daily if r['week_id']==week]
        if {r['session_date'] for r in ds}!=set(expected_dates) or len({r['underlying_contract'] for r in ds})!=1 or len({r['adjustment_policy_id'] for r in ds})!=1:continue
        weeks.append(_reduce(sorted(ds,key=lambda r:r['close_time_utc']))|{'week_id':week,'calendar_hash':calendar.hash,'complete_week':True})
    return weeks

def _reduce(rs):
    return {**rs[-1],'open':float(rs[0]['open']),'high':max(float(r['high']) for r in rs),'low':min(float(r['low']) for r in rs),
        'close':float(rs[-1]['close']),'volume':sum(float(r['volume']) for r in rs),'received_at':max((r['received_at'] for r in rs),key=timestamp),
        'available_at':max((r['available_at'] for r in rs),key=timestamp),'input_bars':len(rs)}

def daily_ma200(daily):
    if len(daily)<200 or len({r['session_date'] for r in daily[-200:]})!=200 or not all(r.get('complete_session') for r in daily[-200:]):return None
    try:dates=[date.fromisoformat(r['session_date']) for r in daily[-200:]]
    except ValueError:return None
    if dates!=sorted(dates):return None
    return sum(float(r['close']) for r in daily[-200:])/200

def audit_rolls(rows,roll_manifest):
    if len(roll_manifest.get('source_sha256',''))!=64 or not roll_manifest.get('policy_id'):raise ValueError('ROLL_EVIDENCE_REQUIRED')
    declared=roll_manifest.get('rolls',[])
    if not isinstance(declared,list):raise ValueError('ROLL_MANIFEST_LIST_REQUIRED')
    known={}
    for r in declared:
        at=timestamp(r['effective_at_utc'])
        if at in known:raise ValueError('DUPLICATE_ROLL_EFFECTIVE_TIME')
        if r.get('from_contract')==r.get('to_contract') or not r.get('from_contract') or not r.get('to_contract'):
            raise ValueError('INVALID_ROLL_CONSTITUENT_PAIR')
        known[at]=r
    events=[];used=set()
    for a,b in zip(rows,rows[1:]):
        if a['underlying_contract']==b['underlying_contract']:continue
        match=known.get(timestamp(b['close_time_utc']))
        if not match or match['from_contract']!=a['underlying_contract'] or match['to_contract']!=b['underlying_contract']:raise ValueError('UNEXPLAINED_CONSTITUENT_CHANGE')
        used.add(timestamp(b['close_time_utc']))
        events.append({'at':b['close_time_utc'],'raw_gap_points':float(b['close'])-float(a['close']),
            'volume_before':float(a['volume']),'volume_after':float(b['volume']),'adjustment':match.get('adjustment'),
            'same_time_roll_gap_verified':False,'reason':'ADJACENT_BAR_GAP_INCLUDES_MARKET_MOVE_NEEDS_OVERLAPPING_CONTRACT_QUOTES'})
    # A declared but unobserved roll must not certify a continuous contract
    # chain; remove unused declarations rather than silently validating them.
    if set(known)!=used:raise ValueError('UNOBSERVED_ROLL_DECLARATION')
    return {'changes':events,'policy_id':roll_manifest['policy_id'],'independent_source_verified':False,'execution_permitted':False}
