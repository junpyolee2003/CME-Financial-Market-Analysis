"""Read-only CME regular-session gap classification under an UNATTESTED Chicago END-label hypothesis.

Special holidays, unscheduled halts and LS provider clock semantics remain unverified.
No account requests, model inference, staging writes or orders.
"""
import json,sqlite3
from datetime import datetime,timedelta,time
from pathlib import Path
from services.trading.ls_mnq_history import DEFAULT_ARCHIVE

def regularly_open(t):
    """CME micro equity futures Chicago wall time, only a schedule hypothesis."""
    wd=t.weekday()
    m=t.hour*60+t.minute
    if wd==5:return False
    if wd==6:return m>=17*60
    if wd==4:return m<16*60 and not(15*60+15<=m<15*60+30)
    return (m>=17*60 or m<16*60) and not (15*60+15<=m<15*60+30)

def boundary_only(t):
    """Tentative first reopening minute, not certified missing trade data."""
    return t.hour == 17 and t.minute == 0 and t.weekday() != 5

def gap_audit(path=DEFAULT_ARCHIVE,contract="MNQZ26"):
    base=dict(status="BLOCKED",execution_permitted=False,
              provider_clock_verified=False,roll_verified=False,
              model_inference_executed=False,session_calendar_verified=False)
    path=Path(path)
    if not path.is_file():return {**base,"reason":"STAGING_NOT_FOUND"}
    with sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True) as db:
        values=db.execute("""SELECT local_date,local_time FROM raw_bars
                   WHERE contract=? AND interval_minutes=1
                   ORDER BY local_date,local_time""",(contract,)).fetchall()
    if not values:return {**base,"reason":"NO_BARS"}
    stamps=[datetime.strptime(d+t,"%Y%m%d%H%M%S") for d,t in values]
    gaps=[];potential=0;closed=0;boundary_total=0
    for left,right in zip(stamps,stamps[1:]):
        delta=int((right-left).total_seconds()//60)-1
        if delta<=0:continue
        missing=[left+timedelta(minutes=i) for i in range(1,delta+1)]
        open_count=sum(regularly_open(t) for t in missing)
        boundary_count=sum(regularly_open(t) and boundary_only(t) for t in missing)
        unexplained=open_count-boundary_count
        closed_count=delta-open_count
        potential+=unexplained;closed+=closed_count;boundary_total+=boundary_count
        gaps.append(dict(after=left.isoformat(),before=right.isoformat(),
                         missing_minutes=delta,regular_open_candidate_minutes=open_count,
                         expected_closed_minutes=closed_count,
                         reopening_boundary_minutes_unattested=boundary_count,
                         unexplained_regular_session_minutes=unexplained,
                         classification=("REOPEN_BOUNDARY_HYPOTHESIS_NEEDS_ATTESTATION" if boundary_count and unexplained==0
                                         else "EXPECTED_CLOSED_HYPOTHESIS" if open_count==0
                                         else "REVIEW_POSSIBLE_TRADING_GAP")))
    return {**base,"status":"SESSION_GAP_AUDIT_RESEARCH_ONLY",
            "observed_bars":len(stamps),"total_gaps":len(gaps),
            "expected_closed_gap_count":sum(g["regular_open_candidate_minutes"]==0 for g in gaps),
            "review_gap_count":sum(g["unexplained_regular_session_minutes"]>0 for g in gaps),
            "candidate_missing_regular_session_minutes":potential,
            "unattested_reopening_boundary_minutes":boundary_total,
            "expected_closed_minutes_inside_gaps":closed,
            "gap_examples":sorted(gaps,key=lambda g:g["unexplained_regular_session_minutes"],reverse=True)[:20],
            "assumptions":["AMERICA_CHICAGO_END_LABEL_HYPOTHESIS",
                           "REGULAR_CME_SUNDAY_1700_TO_FRIDAY_1600_CT",
                           "DAILY_1600_TO_1700_CT_CLOSED",
                           "DAILY_1515_TO_1530_CT_HALT",
                           "REOPEN_1700_LABEL_IS_NOT_CERTIFIED",
                           "NO_SPECIAL_HOLIDAY_CALENDAR_ATTESTATION"]}
def main():
    print(json.dumps(gap_audit(),ensure_ascii=False))
if __name__=="__main__":main()
