"""Offline, read-only audit of existing LS o3103 staging; no auth, network or writes."""
import argparse,json,sqlite3
from datetime import datetime
from pathlib import Path
from services.trading.ls_mnq_history import DEFAULT_ARCHIVE

def audit(path, contract="MNQZ26"):
    base={"execution_permitted":False,"model_inference_executed":False,
          "provider_clock_verified":False,"roll_verified":False,"history_certified":False}
    path=Path(path)
    if not path.is_file():
        return {**base,"status":"BLOCKED","reason":"STAGING_NOT_FOUND"}
    # SQLite URI mode=ro forbids creating/changing the preserved history.
    with sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True) as db:
        try:
            vals=db.execute("""SELECT local_date,local_time FROM raw_bars
                WHERE contract=? AND interval_minutes=1 ORDER BY local_date,local_time""",
                (contract,)).fetchall()
            conflict=db.execute("""SELECT COUNT(*) FROM (
                SELECT local_date,local_time FROM bar_revisions
                WHERE contract=? AND interval_minutes=1
                GROUP BY local_date,local_time)""",(contract,)).fetchone()[0]
        except sqlite3.DatabaseError:
            return {**base,"status":"BLOCKED","reason":"INVALID_STAGING_SCHEMA"}
    if not vals:
        return {**base,"status":"BLOCKED","reason":"NO_STAGED_BARS","unique_bars":0}
    stamps=[datetime.strptime(day+clock,"%Y%m%d%H%M%S") for day,clock in vals]
    dates={t.date() for t in stamps}
    gaps=[(int((b-a).total_seconds()//60)-1,a.isoformat(),b.isoformat())
          for a,b in zip(stamps,stamps[1:]) if (b-a).total_seconds()>60]
    largest=max((g[0] for g in gaps),default=0)
    return {**base,"status":"HISTORY_AUDITED_UNCERTIFIED",
            "contract":contract,"unique_bars":len(stamps),
            "distinct_exchange_local_dates":len(dates),
            "earliest_exchange_local":stamps[0].isoformat(),
            "latest_exchange_local":stamps[-1].isoformat(),
            "conflicted_bars":conflict,
            "within_label_gaps":len(gaps),
            "largest_label_gap_minutes":largest,
            "gap_examples":[{"missing_minutes":g[0],"after":g[1],"before":g[2]} for g in sorted(gaps,reverse=True)[:5]],
            "minimum_20_distinct_dates_seen":len(dates)>=20,
            "limitations":["EXCHANGE_SESSION_AND_HOLIDAY_CALENDAR_NOT_VERIFIED",
                           "CHICAGO_END_LABEL_UNATTESTED",
                           "REVISIONS_NOT_RESOLVED",
                           "MODEL_FEATURE_COVERAGE_NOT_VERIFIED"]}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--archive",default=str(DEFAULT_ARCHIVE))
    p.add_argument("--contract",choices=["MNQZ26"],default="MNQZ26")
    args=p.parse_args()
    print(json.dumps(audit(args.archive,args.contract),ensure_ascii=False))
if __name__=="__main__":main()
