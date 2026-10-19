"""Gate 4 research-only PIT boundary and frozen multi-input schema inventory.

Reuses the existing collected snapshot and existing stage-3 audit.
No provider calls, predictions, model refits, archive writes, or deployment.
"""
from __future__ import annotations
import argparse,json
from pathlib import Path
import pandas as pd
from scripts.work15_snapshot_pit_audit import audit_snapshot,protected_snapshot,rows_csv
from services.trading.bplus.work15.features import SERIES,utc

def audit(root,snapshot,model_root=None,price_audit=None):
    base={"execution_permitted":False,"production_ready":False,
          "model_inference_executed":False,"research_only":True}
    prior=audit_snapshot(root,snapshot,price_audit=price_audit)
    if prior.get("status")!="GATE3_VERIFIED_GATE4_BLOCKED":
        return {**base,"status":"BLOCKED","reason":"STAGE3_NOT_VERIFIED","upstream_status":prior.get("status")}
    run=protected_snapshot(root,snapshot)
    when=prior["gate4"].get("price_assumed_decision_at")
    at=utc(when) if when else None
    conservative={}
    vintage_count=0
    for s in SERIES:
        p=run/"alfred"/"raw"/(s+"_all_releases.csv")
        frame=pd.read_csv(p,usecols=["realtime_start","date","value"])
        vintage_count+=len(frame)
        frame["realtime_start"]=pd.to_datetime(frame["realtime_start"],errors="coerce")
        frame["date"]=pd.to_datetime(frame["date"],errors="coerce")
        frame["value"]=pd.to_numeric(frame["value"],errors="coerce")
        frame=frame.dropna(subset=["realtime_start","date","value"])
        if at is None:
            conservative[s]={"reference_observations":0,"last_vintage_date":None}
            continue
        # Conservative research date floor ONLY. Never attest release clock.
        date_limit=(at.tz_convert("America/New_York").normalize()-pd.Timedelta(days=1)).tz_localize(None)
        used=frame[frame["realtime_start"]<=date_limit]
        # A series may have many historical revisions, so only latest known
        # vintage per reference period can be used in a hypothetical PIT view.
        latest=(used.sort_values(["date","realtime_start"]).drop_duplicates("date",keep="last"))
        conservative[s]={"reference_observations":len(latest),
          "last_vintage_date":used["realtime_start"].max().strftime("%Y-%m-%d") if len(used) else None,
          "last_reference_date":latest["date"].max().strftime("%Y-%m-%d") if len(latest) else None,
          "research_only_date_floor":True,"original_receipt_proven":False}
    # Audit the news receipt against this particular archived price decision.
    feed=run/"official_rss_receipts.jsonl"
    before=0;after=0
    if feed.exists():
        with feed.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():continue
                r=json.loads(line);received=utc(r["received_at"])
                if at is not None and received<=at:before+=1
                else:after+=1
    schemas={"status":"NOT_AUDITED","work13_or_14_cases":0,"nonprice_groups":{},
             "required_feature_prefixes":{},"model_hashes_modified":False}
    if model_root:
        from services.trading.bplus.work15.inference import FrozenModels
        m=FrozenModels(model_root)
        counts={};prefixes={}
        for case in m.cases.values():
            g=case.get("group","")
            counts[g]=counts.get(g,0)+1
        # Schema metadata is from hash-verified frozen estimators;
        # never invoke predict(), signal() or fit().
        seen=set();models=0
        for case in m.cases.values():
            tag=case.get("fold")
            key=case.get("base_model_key")
            if case.get("work")!="work14" or not tag or not key:continue
            rel=f"work14/models/{tag}/{key}_outer.joblib"
            if rel in seen or rel not in m.files:continue
            seen.add(rel)
            est=m.load(rel)
            cols=getattr(est,"columns",None)
            if cols is None:cols=getattr(est,"feature_names_in_",None)
            if cols is None:continue
            models+=1
            for col in cols:
                col=str(col)
                pref=("safe_vintage_" if col.startswith("safe_vintage_") else
                      "news_" if col.startswith("news_") else
                      "axis_" if col.startswith("axis_") else
                      "other")
                prefixes[pref]=prefixes.get(pref,0)+1
        schemas={"status":"HASH_VERIFIED_SCHEMA_INVENTORIED","work13_or_14_cases":len(m.cases),
                 "case_groups":counts,"work14_base_estimators_inspected":models,
                 "feature_prefix_occurrences":prefixes,"model_hashes_modified":False}
    return {**base,"status":"GATE4_CAUSAL_BOUNDARIES_AUDITED_NOT_ATTESTED",
        "gate3_status":prior["gate3"]["status"],
        "archived_price_decision":when,"original_macro_intraday_receipts_verified":0,
        "macro_vintage_rows_examined":vintage_count,
        "conservative_research_macro_coverage":conservative,
        "news_first_seen_before_decision":before,
        "news_first_seen_after_decision":after,
        "model_schema_inventory":schemas,
        "gate4_passed":False,
        "hard_blockers":prior["gate4"]["blocked_reasons"],
        "next_gate":"GATE5_BLOCKED_UNTIL_ATTESTED_MULTISOURCE_FEATURES"}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--snapshot",required=True)
    p.add_argument("--root",default=".")
    p.add_argument("--model-root",default=None)
    a=p.parse_args()
    try:r=audit(a.root,a.snapshot,model_root=a.model_root)
    except (ValueError,TypeError,KeyError,OSError,ImportError) as exc:
        r={"status":"BLOCKED","reason_class":type(exc).__name__,
           "execution_permitted":False,"model_inference_executed":False}
    print(json.dumps(r,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
