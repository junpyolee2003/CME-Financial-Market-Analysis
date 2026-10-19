"""Offline LS DEMO research-only Work14 compatibility and guarded frozen-model prediction.

No HTTP posts, broker orders, ledger writes, model fitting or fake features.
"""
import argparse,json,sqlite3
from pathlib import Path
import numpy as np
import pandas as pd
from services.trading.ls_mnq_history import DEFAULT_ARCHIVE
from services.trading.bplus.work15.features import minute_features
from services.trading.bplus.work15.m15_warmup import diagnose_m15
from services.trading.bplus.work15.inference import FrozenModels

def run(archive=DEFAULT_ARCHIVE,root=None,predict_research=False,fresh_rows=None,asof=None,verified_terminal=None):
    base=dict(execution_permitted=False,production_ready=False,provider_clock_verified=False,
              roll_verified=False,mode="RESEARCH_ONLY_UNATTESTED",model_inference_executed=False)
    if root is None:
        return {**base,"status":"BLOCKED","reason":"MODEL_ROOT_REQUIRED"}
    p=Path(archive)
    if not p.is_file():
        return {**base,"status":"BLOCKED","reason":"STAGING_NOT_FOUND"}
    with sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True) as db:
        data=db.execute("""SELECT local_date,local_time,o,h,l,c,volume
          FROM raw_bars WHERE contract='MNQZ26' AND interval_minutes=1
          ORDER BY local_date,local_time""").fetchall()
        conflicts=db.execute("""SELECT count(*) FROM bar_revisions
          WHERE contract='MNQZ26' AND interval_minutes=1""").fetchone()[0]
    if conflicts or not data:
        return {**base,"status":"BLOCKED","reason":"STAGING_REVISIONS_OR_EMPTY"}
    if fresh_rows is not None:
        # A caller must supply ONLY independently reread, closed and unchanged
        # o3103 research rows; this path never writes to the staging database.
        from services.trading.bplus.work15.rest_stability import normalize
        if asof is None or asof.tzinfo is None:
            return {**base,"status":"BLOCKED","reason":"FRESH_RECEIPT_REQUIRED"}
        if not isinstance(fresh_rows,list) or len(fresh_rows)>2160:
            return {**base,"status":"BLOCKED","reason":"FRESH_HISTORY_TOO_LARGE"}
        normalized={}
        for i in range(0,len(fresh_rows),180):
            segment=normalize(fresh_rows[i:i+180])
            if set(normalized).intersection(segment):
                return {**base,"status":"BLOCKED","reason":"DUPLICATE_BRIDGED_BAR"}
            normalized.update(segment)
        latest_saved=data[-1][0]+data[-1][1]
        archive_values={(d+t):tuple(float(v) for v in nums) for d,t,*nums in data}
        overlap=0
        conflicts=[]
        corrections=[]
        overlay=[]
        for at,values in sorted(normalized.items()):
            label=at.astimezone(__import__("zoneinfo").ZoneInfo("America/Chicago")).strftime("%Y%m%d%H%M%S")
            if label in archive_values:
                overlap+=1
                reference=archive_values[label]
                comparison=tuple(float(v) for v in values)
                if reference!=comparison and label==latest_saved and verified_terminal is not None and label in verified_terminal and tuple(float(v) for v in verified_terminal[label])==comparison:
                    corrections.append({"local_label":label,
                      "different_fields":[name for name,a,b in zip(("open","high","low","close","volume"),reference,comparison) if a!=b],
                      "original_immutable":True,"replacement":"DOUBLE_READ_REST_RESEARCH_ONLY"})
                    archive_values[label]=comparison
                elif reference!=comparison:
                    conflicts.append({
                        "local_label":label,
                        "different_fields":[name for name,a,b in zip(
                            ("open","high","low","close","volume"),reference,comparison) if a!=b]
                    })
                continue
            if label <= latest_saved:
                return {**base,"status":"BLOCKED","reason":"HISTORIC_REST_UNEXPECTED_ORDER"}
            if not 20 <= (asof.astimezone(__import__("datetime").timezone.utc)-at).total_seconds():
                return {**base,"status":"BLOCKED","reason":"FRESH_BAR_NOT_MATURE"}
            overlay.append((label[:8],label[8:],*[str(v) for v in values]))
        if conflicts:
            return {**base,"status":"BLOCKED","reason":"HISTORIC_REST_OVERLAP_CONFLICT",
                    "overlap_checked":overlap,"overlap_conflicted":len(conflicts),
                    "first_conflicts":conflicts[:8],"staging_preserved":True}
        if not overlap:
            return {**base,"status":"BLOCKED","reason":"NO_ARCHIVE_REST_OVERLAP"}
        if corrections:
            terminal=latest_saved
            data[-1]=(terminal[:8],terminal[8:],*[str(v) for v in archive_values[terminal]])
        data.extend(overlay)
        # Never bridge an arbitrary missing active-session interval with invented data.
        all_labels=pd.to_datetime([a+b for a,b,*_ in data],format="%Y%m%d%H%M%S")
        if all_labels.has_duplicates or not all_labels.is_monotonic_increasing:
            return {**base,"status":"BLOCKED","reason":"RESEARCH_BAR_ORDER_OR_DUPLICATE"}
    idx=pd.to_datetime([a+b for a,b,*_ in data],format="%Y%m%d%H%M%S").tz_localize(
        "America/Chicago",ambiguous="NaT",nonexistent="NaT").tz_convert("UTC")
    if idx.isna().any() or idx.has_duplicates:
        return {**base,"status":"BLOCKED","reason":"AMBIGUOUS_CHART_CLOCK"}
    z=pd.DataFrame(np.asarray([r[2:] for r in data],dtype=float),
                   index=idx-pd.Timedelta(minutes=1),
                   columns=["open","high","low","close","volume"])
    x=minute_features(z)
    x=x[(x.index.minute%15==0)&x.warm]
    x=x[np.isfinite(x["own_vol20"])&np.isfinite(x["own_trend20"])]
    if fresh_rows is not None:
        # A stale decision must not be presented as live research.
        if asof is None or not len(x):
            return {**base,"status":"BLOCKED","reason":"NO_FRESH_RESEARCH_DECISION"}
        age=(pd.Timestamp(asof).tz_convert("UTC")-x.index[-1]).total_seconds()
        if age < 0 or age > 1200:
            return {**base,"status":"BLOCKED","reason":"STALE_RESEARCH_DECISION",
                    "decision_age_seconds":age}
    if not len(x):
        return {**base,"status":"BLOCKED","reason":"NO_20DAY_15M_FEATURE_ROW"}
    warmup=diagnose_m15(z,x.index[-1])
    if fresh_rows is not None and warmup["status"]!="M15_WARMUP_READY":
        return {**base,"status":"WAITING_FOR_M15_WARMUP",
                "reason":"INSUFFICIENT_M15_WARMUP",
                "m15_warmup":warmup,
                "latest_feature_time":x.index[-1].isoformat(),
                "staged_bars":len(z)}
    m=FrozenModels(root)
    candidates=[(cid,c) for cid,c in m.cases.items()
                if c.get("work")=="work14" and c.get("group")=="P"
                and c.get("effective_variant") not in ("original","restricted_first","restricted_vintage")]
    if not candidates:
        return {**base,"status":"BLOCKED","reason":"NO_SUPPORTED_WORK14_P_CASE",
                "case_count":len(m.cases)}
    # Base predictions may require these existing Work15-derived meta inputs.
    x["archive_any"]=False
    x["document"]=""
    x["regime_id"]=((x.own_trend20.abs()>.02).astype(int)+2*(x.own_vol20>.015).astype(int))
    checks=[]
    for cid,c in candidates:
        rel="work14/models/{}/{}_outer.joblib".format(c["fold"],c["base_model_key"])
        if rel not in m.files:
            checks.append({"case_id":cid,"status":"MODEL_NOT_IN_MANIFEST"})
            continue
        estimator=m.load(rel)  # Each file is SHA256 verified by FrozenModels.
        required=getattr(estimator,"columns",None)
        if required is None:
            required=getattr(estimator,"feature_names_in_",None)
        if required is None:
            checks.append({"case_id":cid,"status":"MODEL_SCHEMA_UNAVAILABLE"})
            continue
        required=list(required)
        if not required or any(not isinstance(v,str) for v in required):
            checks.append({"case_id":cid,"status":"MODEL_SCHEMA_UNAVAILABLE"})
            continue
        missing=[v for v in required if v not in x.columns]
        sample=x.iloc[[-1]][required] if not missing else None
        invalid=[] if sample is None else [v for v in required if not
                   np.isfinite(pd.to_numeric(sample[v],errors="coerce").to_numpy(dtype=float)).all()]
        checks.append({"case_id":cid,"status":"FEATURE_COLUMNS_READY" if not missing and not invalid else "INCOMPATIBLE",
                       "required_columns":len(required),"missing_columns":missing[:20],
                       "invalid_columns":invalid[:20]})
    compatible=[v for v in checks if v["status"]=="FEATURE_COLUMNS_READY"]
    invalid_feature_frequency={}
    for item in checks:
        for col in item.get("invalid_columns",[]):
            invalid_feature_frequency[col]=invalid_feature_frequency.get(col,0)+1
    invalid_feature_summary=sorted(invalid_feature_frequency.items(),key=lambda kv:(-kv[1],kv[0]))[:25]
    prediction=None
    prediction_diagnostics={"eligible_minute_only":0,"missing_meta_columns":[],
                            "invalid_meta_columns":[],"model_runtime_error_class":None}
    if predict_research:
        # Historical research-only; do not substitute stale timestamps or fill missing features.
        eligible=[v for v in checks if v["status"]=="FEATURE_COLUMNS_READY"
                  and m.cases[v["case_id"]].get("effective_variant")=="minute_only"]
        prediction_diagnostics["eligible_minute_only"]=len(eligible)
        meta_cols=["atr","ret3","vol12","ma_distance","own_trend20","own_vol20","rth","archive_any"]
        prediction_diagnostics["missing_meta_columns"]=[k for k in meta_cols if k not in x.columns]
        if not prediction_diagnostics["missing_meta_columns"]:
            prediction_diagnostics["invalid_meta_columns"]=[k for k in meta_cols if
                not np.isfinite(pd.to_numeric(x[k].iloc[-1],errors="coerce"))]
        if eligible and not prediction_diagnostics["missing_meta_columns"] and not prediction_diagnostics["invalid_meta_columns"]:
            cid=eligible[0]["case_id"]
            try:
                values=np.asarray(m.predict(cid,x.iloc[[-1]].copy()),dtype=float)
                if values.shape[0]==1 and np.isfinite(values).all():
                    prediction={"status":"HISTORICAL_RESEARCH_PREDICTION_UNATTESTED",
                                "case_id":cid,"historical_at":x.index[-1].isoformat(),
                                "raw_model_values":[float(v) for v in values[0]],
                                "not_live_decision":True,"execution_permitted":False}
                else:
                    prediction={"status":"RESEARCH_PREDICTION_BLOCKED","reason":"INVALID_MODEL_OUTPUT"}
            except (ValueError,TypeError,KeyError,AttributeError,IndexError) as exc:
                prediction_diagnostics["model_runtime_error_class"]=type(exc).__name__
                prediction={"status":"RESEARCH_PREDICTION_BLOCKED","reason":"MODEL_PREDICT_INPUT_OR_RUNTIME_ERROR"}
        if prediction is None:
            prediction={"status":"RESEARCH_PREDICTION_BLOCKED",
                        "reason":"NO_VALID_MINUTE_ONLY_CASE_OR_META_FEATURES"}
    return {**base,"status":"MODEL_INPUT_COMPATIBILITY_AUDITED",
            "terminal_research_corrections":corrections if fresh_rows is not None else [],
            "staged_bars":len(z),"feature_rows":len(x),
            "m15_warmup":warmup,"latest_feature_time":x.index[-1].isoformat(),
            "candidate_cases":len(candidates),"compatible_cases":len(compatible),
            "invalid_feature_frequency":dict(invalid_feature_summary),
            "case_status_counts":{v:sum(c["status"]==v for c in checks) for v in sorted(set(c["status"] for c in checks))},
            "checks":checks[:16],
            "research_prediction":prediction,
            "prediction_diagnostics":prediction_diagnostics,
            "model_inference_executed":bool(prediction and prediction.get("status")=="HISTORICAL_RESEARCH_PREDICTION_UNATTESTED"),
            "reason":("UNATTESTED_HISTORICAL_RESEARCH_ONLY_NO_TRADING" if prediction and prediction.get("status")=="HISTORICAL_RESEARCH_PREDICTION_UNATTESTED" else "FULL_PREDICTION_NOT_EXECUTED_OR_BLOCKED")}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--archive",default=str(DEFAULT_ARCHIVE))
    parser.add_argument("--model-root",required=True)
    parser.add_argument("--predict-research",action="store_true",help="Historical, unverified, no-signal offline model prediction")
    a=parser.parse_args()
    try: result=run(a.archive,a.model_root,predict_research=a.predict_research)
    except Exception as exc:
        result={"status":"BLOCKED","reason":"MODEL_COMPATIBILITY_CHECK_FAILED",
                "error_class":type(exc).__name__,"execution_permitted":False,
                "model_inference_executed":False}
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
