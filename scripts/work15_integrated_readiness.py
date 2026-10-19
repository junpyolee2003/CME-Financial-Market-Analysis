"""One-shot offline root-cause and frozen-model readiness audit. Never executes predictions/orders.

Read-only staged LS o3103 data and optional hash-pinned model manifest.
"""
import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from services.trading.ls_mnq_history import DEFAULT_ARCHIVE
from scripts.work15_feature_audit import feature_audit
from services.trading.bplus.work15.features import SERIES

def audit(path=DEFAULT_ARCHIVE, model_root=None):
    safe = {"execution_permitted": False, "model_inference_executed": False,
            "production_ready": False, "provider_clock_verified": False,
            "roll_verified": False}
    result = feature_audit(path)
    if result.get("status") != "RESEARCH_FEATURES_AUDITED_NOT_CERTIFIED":
        return {**safe, "status": "BLOCKED", "reason": result.get("reason", "FEATURE_AUDIT_BLOCKED")}
    p = Path(path)
    try:
        with sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True) as db:
            rows = db.execute("""SELECT local_date,local_time,c FROM raw_bars
                WHERE contract='MNQZ26' AND interval_minutes=1
                ORDER BY local_date,local_time""").fetchall()
        # This is explicitly an unverified END-time interpretation for research.
        close_at = pd.to_datetime(
            [d+t for d,t,_ in rows], format="%Y%m%d%H%M%S"
        ).tz_localize("America/Chicago", ambiguous="NaT", nonexistent="NaT").tz_convert("UTC")
        if close_at.isna().any():
            return {**safe, "status": "BLOCKED", "reason": "AMBIGUOUS_HISTORICAL_CLOCK"}
        starts = close_at - pd.Timedelta(minutes=1)
        et_days = starts.tz_convert("America/New_York").tz_localize(None).normalize()
        daily = pd.DataFrame({"date": et_days, "close": [float(r[2]) for r in rows]})
        daily = daily.groupby("date", sort=True).agg(last_close=("close","last"), minutes=("close","size"))
        ret = daily.last_close.pct_change(fill_method=None)
        vol20 = ret.rolling(20, min_periods=20).std()
        trend20 = daily.last_close/daily.last_close.rolling(20, min_periods=20).mean()-1
        # Mirror production's next ET midnight availability exactly.
        available = (daily.index + pd.Timedelta(days=1)).tz_localize("America/New_York").tz_convert("UTC")
        decision = pd.Timestamp(result["latest_decision_at"]) if result["latest_decision_at"] else None
        available_mask = (available <= decision) if decision is not None else np.zeros(len(daily),dtype=bool)
        eligible = np.flatnonzero(available_mask)
        last = int(eligible[-1]) if len(eligible) else None
        finite_vol = bool(np.isfinite(vol20.iloc[last])) if last is not None else False
        finite_trend = bool(np.isfinite(trend20.iloc[last])) if last is not None else False
        diagnostic = {
            "status": "INTEGRATED_RESEARCH_AUDIT",
            "staged_1m_bars": result["source_rows"],
            "feature_rows": result["feature_rows"],
            "warm_15m_rows": result["warm_15m_decision_rows"],
            "work15_20day_ready_rows": result["rows_with_20day_context"],
            "distinct_et_dates": int(len(daily)),
            "et_date_first": str(daily.index[0].date()),
            "et_date_last": str(daily.index[-1].date()),
            "et_daily_row_counts_last_6": [{"date":str(t.date()),"minutes":int(n)} for t,n in daily.minutes.tail(6).items()],
            "available_daily_closes_at_latest_decision": int(len(eligible)),
            "returns_available_at_latest_decision": max(0,len(eligible)-1),
            "requires_at_least_21_daily_closes_for_vol20": True,
            "latest_own_vol20_finite": finite_vol,
            "latest_own_trend20_finite": finite_trend,
            "latest_decision_at_utc": result["latest_decision_at"],
            "remaining_minimum_daily_closes": max(0, 21-len(eligible)),
            "model_case_scan": "NOT_REQUESTED",
            "blockers": [],
            **safe,
        }
        if result["conflicted_bars"]:
            diagnostic["blockers"].append("STAGING_BAR_REVISIONS")
        if not (finite_vol and finite_trend):
            diagnostic["blockers"].append("PRIOR_20_DAY_CONTEXT_NOT_READY")
        if model_root is not None:
            root = Path(model_root)
            manifest = root/"manifest.json"
            cases = root/"cases.json"
            if not manifest.is_file() or not cases.is_file():
                diagnostic["model_case_scan"] = "MODEL_MANIFEST_NOT_FOUND"
                diagnostic["blockers"].append("MODEL_MANIFEST_UNAVAILABLE")
            else:
                from services.trading.bplus.work15.inference import FrozenModels
                model = FrozenModels(root)
                compatible = [
                    {"case_id":cid,"variant":c.get("effective_variant"),"group":c.get("group")}
                    for cid,c in model.cases.items()
                    if c.get("work")=="work14" and c.get("effective_variant") not in (
                        "original","restricted_first","restricted_vintage")
                ]
                diagnostic["model_case_scan"] = "HASH_PINNED_CASE_MANIFEST_VERIFIED"
                diagnostic["research_candidate_cases"] = compatible[:12]
                diagnostic["candidate_case_count"] = len(compatible)
                if not compatible:
                    diagnostic["blockers"].append("NO_ELIGIBLE_WORK14_CASE")
        diagnostic["blockers"].extend(["UNVERIFIED_LS_BAR_CLOCK","UNVERIFIED_BROKER_CONTRACT_ROLL",
                                        "PIT_MACRO_CASE_REQUIREMENTS_NOT_TESTED"])
        diagnostic["research_feature_ready"] = bool(finite_vol and finite_trend and not result["conflicted_bars"])
        return diagnostic
    except (ValueError, TypeError, KeyError, sqlite3.DatabaseError, OSError) as exc:
        return {**safe, "status":"BLOCKED","reason":"INTEGRATED_AUDIT_FAILED",
                "error_class":type(exc).__name__}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--archive",default=str(DEFAULT_ARCHIVE))
    parser.add_argument("--model-root",default=None)
    a=parser.parse_args()
    print(json.dumps(audit(a.archive,a.model_root),ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
