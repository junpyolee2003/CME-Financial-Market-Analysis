"""Read-only repeated o3103 candle stability check; hypothesis only, no Work15 admission."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
import re

FIELDS=("open","high","low","close","volume")
def utc(t):
    if not isinstance(t,datetime) or t.tzinfo is None: raise ValueError("TZ_REQUIRED")
    return t.astimezone(timezone.utc)

def chart_time(r):
    label=str(r["local_date"])+str(r["local_time"])
    if not re.fullmatch(r"[0-9]{14}",label): raise ValueError("INVALID_LABEL")
    wall=datetime.strptime(label,"%Y%m%d%H%M%S")
    if wall.second: raise ValueError("NON_MINUTE")
    z=ZoneInfo("America/Chicago")
    a=wall.replace(tzinfo=z,fold=0);b=wall.replace(tzinfo=z,fold=1)
    if a.utcoffset()!=b.utcoffset() or a.astimezone(z).replace(tzinfo=None)!=wall:
        raise ValueError("DST_CLOCK_UNRESOLVED")
    return a.astimezone(timezone.utc)

def normalize(rows):
    if not isinstance(rows,list) or len(rows)>180: raise ValueError("INVALID_ROWS")
    values={}
    for row in rows:
        t=chart_time(row)
        if t in values: raise ValueError("DUPLICATE_CHART_LABEL")
        v=tuple(Decimal(str(row[k])) for k in FIELDS)
        o,h,l,c,qty=v
        if any(not n.is_finite() for n in v) or any(p<=0 or p%Decimal(".25") for p in v[:4]):
            raise ValueError("BAD_PRICE")
        if l>min(o,c) or h<max(o,c) or h<l or qty<0 or qty!=qty.to_integral_value():
            raise ValueError("BAD_OHLCV")
        values[t]=v
    return values

def compare_reads(first,second,*,contract,first_at,second_at,maturity_seconds=20):
    result=dict(status="BLOCKED",execution_permitted=False,provider_clock_verified=False,roll_verified=False)
    if not re.fullmatch(r"MNQ[HMUZ][0-9]{2}",str(contract)):
        return {**result,"reason":"INVALID_CONTRACT"}
    try:
        a,b=utc(first_at),utc(second_at)
        if not 10<=(b-a).total_seconds()<=60: return {**result,"reason":"BAD_RECHECK_SPACING"}
        early,later=normalize(first),normalize(second)
        stable=[];revised=[];missing=[]
        for t,v in sorted(early.items()):
            if (a-t).total_seconds()<maturity_seconds or not 0<=(b-t).total_seconds()<=120: continue
            if t not in later: missing.append(t.isoformat())
            elif later[t]!=v: revised.append(t.isoformat())
            else:
                stable.append(dict(end_at=t.isoformat(),start_at=(t-timedelta(minutes=1)).isoformat(),
                    **{k:(int(n) if k=="volume" else float(n)) for k,n in zip(FIELDS,v)}))
        return dict(status="RESEARCH_STABILITY_ONLY" if stable else "BLOCKED",
            stable_bars=stable,stable_count=len(stable),revised_ends=revised,missing_ends=missing,
            clock_policy="CHICAGO_END_HYPOTHESIS_UNATTESTED",
            provider_clock_verified=False,roll_verified=False,execution_permitted=False)
    except (ValueError,KeyError,TypeError,InvalidOperation,OverflowError):
        return {**result,"reason":"UNVERIFIED_CHART_OR_CLOCK"}
