"""Read-only Work14 feature readiness from historical LS DEMO o3103 staging.

All timestamps are America/Chicago END-label HYPOTHESES, never certified receipts.
Never sends observations or invokes fitted model / order code.
"""
import json,sqlite3
from pathlib import Path
import numpy as np
import pandas as pd
from services.trading.ls_mnq_history import DEFAULT_ARCHIVE
from services.trading.bplus.work15.features import minute_features

def feature_audit(path=DEFAULT_ARCHIVE, contract="MNQZ26"):
    base={"execution_permitted":False,"model_inference_executed":False,
          "provider_clock_verified":False,"roll_verified":False,
          "production_ready":False}
    p=Path(path)
    if not p.is_file():
        return {**base,"status":"BLOCKED","reason":"STAGING_NOT_FOUND"}
    try:
        with sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True) as db:
            data=db.execute("""SELECT local_date,local_time,o,h,l,c,volume
                FROM raw_bars WHERE contract=? AND interval_minutes=1
                ORDER BY local_date,local_time""",(contract,)).fetchall()
            conflicts=db.execute("""SELECT COUNT(DISTINCT local_date||local_time)
                FROM bar_revisions WHERE contract=? AND interval_minutes=1""",
                (contract,)).fetchone()[0]
        if not data:return {**base,"status":"BLOCKED","reason":"NO_STAGED_BARS"}
        labels=[d+t for d,t,*_ in data]
        idx=pd.to_datetime(labels,format="%Y%m%d%H%M%S").tz_localize(
            "America/Chicago",ambiguous="NaT",nonexistent="NaT").tz_convert("UTC")
        if idx.isna().any() or idx.has_duplicates:
            return {**base,"status":"BLOCKED","reason":"AMBIGUOUS_OR_DUPLICATE_CLOCK"}
        # Staging's END-label assumption maps each bar to START for Work15.
        start=idx-pd.Timedelta(minutes=1)
        z=pd.DataFrame(np.asarray([r[2:] for r in data],dtype=float),
                       index=start,columns=["open","high","low","close","volume"])
        if not np.isfinite(z.to_numpy()).all() or (z[["open","high","low","close"]]<=0).any().any():
            return {**base,"status":"BLOCKED","reason":"INVALID_OHLCV"}
        feature=minute_features(z)
        decision=feature[(feature.index.minute%15==0)&feature.warm].copy()
        warm=int(len(decision))
        context=decision[["own_vol20","own_trend20"]].apply(pd.to_numeric,errors="coerce")
        usable=context.notna().all(axis=1)&np.isfinite(context.to_numpy()).all(axis=1)
        return {**base,"status":"RESEARCH_FEATURES_AUDITED_NOT_CERTIFIED",
                "source_rows":len(z),"conflicted_bars":conflicts,
                "feature_rows":len(feature),"warm_15m_decision_rows":warm,
                "rows_with_20day_context":int(usable.sum()),
                "latest_decision_at":decision.index[-1].isoformat() if warm else None,
                "latest_context_finite":bool(usable.iloc[-1]) if warm else False,
                "research_feature_ready":bool(warm and usable.iloc[-1] and conflicts==0),
                "unverified_inputs":["PROVIDER_TIMEZONE_AND_END_LABEL",
                    "CME_SPECIAL_SESSION_AND_REOPEN_BOUNDARY",
                    "BROKER_ACTIVE_CONTRACT_ROLL",
                    "PIT_MACRO_AND_CASE_MODEL_COMPATIBILITY"]}
    except (ValueError,TypeError,KeyError,sqlite3.DatabaseError) as exc:
        return {**base,"status":"BLOCKED","reason":"FEATURE_AUDIT_FAILED",
                "error_class":type(exc).__name__}

def main():
    print(json.dumps(feature_audit(),ensure_ascii=False))
if __name__=="__main__":main()
