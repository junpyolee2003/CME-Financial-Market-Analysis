"""Offline Work15 gate-3 snapshot and gate-4 PIT provenance audit.

Reads the already-collected snapshot and immutable LS DEMO archive; no HTTP,
data refresh, model inference, persisted feature frame, or order methods.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime,timezone
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from services.trading.bplus.work15.features import SERIES,utc,validate_observation

ALFRED_REQUIRED=set(SERIES)
MARKET_REQUIRED={"DGS20","ZW","SKEW","MOVE"}

def rows_csv(path):
    with path.open("r",encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))

def protected_snapshot(root,snapshot):
    root=Path(root).resolve()
    p=Path(snapshot)
    if not p.is_absolute():p=root/p
    # Resolve and only accept snapshots under the dedicated isolated research root.
    container=(root/"data/runtime/competition2026/work15_multisource").resolve()
    rp=p.resolve()
    if rp.parent!=container or not rp.name.startswith("snapshot-"):
        raise ValueError("UNAPPROVED_SNAPSHOT_PATH")
    if p.is_symlink() or any(x.is_symlink() for x in
                             (p.parent,p.parent.parent,p.parent.parent.parent)):
        raise ValueError("SNAPSHOT_SYMLINK")
    return rp

def audit_snapshot(root,snapshot,*,price_audit=None):
    root=Path(root).resolve()
    base={"execution_permitted":False,"production_ready":False,
          "model_inference_executed":False,"historical_macro_news_model_ready":False,
          "research_only":True}
    try:
        run=protected_snapshot(root,snapshot)
        report=json.loads((run/"report.json").read_text(encoding="utf-8"))
        if Path(report.get("snapshot_path","")).name!=run.name:
            raise ValueError("SNAPSHOT_REPORT_ID_MISMATCH")
        providers=report["providers"]
        a=providers["ALFRED"]
        m=providers["MARKET"]
        n=providers["OFFICIAL_RSS"]
        # Reconcile status rows against the actual existing raw files, without
        # trusting provider summary counts alone.
        arows=rows_csv(run/"alfred"/"_status.csv")
        mrows=rows_csv(run/"market_inputs"/"_status.csv")
        aval={r["series_id"]:r for r in arows}
        mval={r["series_id"]:r for r in mrows}
        macro_ok=[s for s in sorted(ALFRED_REQUIRED) if
                  s in aval and aval[s]["status"]=="ok" and
                  (run/"alfred"/"raw"/(s+"_all_releases.csv")).is_file() and
                  (run/"alfred"/"raw"/(s+"_all_releases.csv")).stat().st_size>100]
        market_ok=[s for s in sorted(MARKET_REQUIRED) if
                   s in mval and mval[s]["status"]=="ok" and
                   (run/"market_inputs"/"raw"/(s+".csv")).is_file() and
                   (run/"market_inputs"/"raw"/(s+".csv")).stat().st_size>30]
        expected_a={r["series_id"] for r in a.get("series",[]) if r["status"]=="ok"}
        expected_m={r["series_id"] for r in m.get("series",[]) if r["status"]=="ok"}
        status_consistent=(set(macro_ok)==ALFRED_REQUIRED==expected_a and
                           set(market_ok)==MARKET_REQUIRED==expected_m)
        receipt_path=run/"official_rss_receipts.jsonl"
        news=[];invalid=0;seen=set()
        if receipt_path.is_file():
            with receipt_path.open(encoding="utf-8") as handle:
                for line in handle:
                    if not line.strip():continue
                    try:
                        r=json.loads(line)
                        key,validated=validate_observation(r,datetime.now(timezone.utc))
                        if key in seen:raise ValueError("DUPLICATE_RECEIPT")
                        seen.add(key)
                        if r.get("source")!="OFFICIAL_RSS_FIRST_SEEN" or not r.get("source_receipt_verified"):
                            raise ValueError("NOT_FIRST_SEEN_OFFICIAL_RSS")
                        news.append(validated)
                    except (ValueError,TypeError,KeyError,json.JSONDecodeError):
                        invalid+=1
        feeds=n.get("feeds",[])
        feed_counts={x["channel"]:x.get("records",0) for x in feeds if x.get("status")=="RECEIVED"}
        feed_failures=[{"channel":x["channel"],"reason_class":x.get("reason_class"),
                        "http_status":x.get("http_status")}
                       for x in feeds if x["status"]!="RECEIVED"]
        receipts_consistent=(len(news)==sum(int(v) for v in feed_counts.values()) and invalid==0)
        gate3_ready=bool(status_consistent and receipts_consistent and len(news)>0)
        gate3={"status":"VERIFIED_WITH_RSS_EXCEPTION" if gate3_ready and feed_failures else
                         "VERIFIED" if gate3_ready else "BLOCKED",
               "ready_for_provenance_audit":gate3_ready,
               "alfred_verified_series":macro_ok,
               "market_verified_series":market_ok,
               "official_rss_first_seen_count":len(news),
               "rss_invalid_records":invalid,
               "rss_unavailable_feeds":feed_failures,
               "news_scope":"FED_BLS_OFFICIAL_RSS_NOT_FINANCIALJUICE_WEBULL",
               "provider_summary_and_files_consistent":status_consistent}
        if not gate3_ready:
            return {**base,"status":"GATE3_BLOCKED","gate3":gate3,
                    "gate4":{"status":"NOT_STARTED"}}
        if price_audit is None:
            from scripts.work15_feature_audit import feature_audit
            price_audit=feature_audit()
        at=price_audit.get("latest_decision_at")
        price_decision=utc(at) if at else None
        usable_news=([r for r in news if utc(r["available_at"])<=price_decision]
                     if price_decision is not None else [])
        # Calendar is only a date-level vintage extension, not an actual
        # intraday release or original collector receipt attestation.
        calendar=run/"alfred"/"release_calendar.csv"
        date_only_coverage=[]
        if calendar.is_file() and price_decision is not None:
            from datetime import date,timedelta
            ny_date=price_decision.tz_convert("America/New_York").date()
            # Even a next-day conservative eligibility estimate is not a
            # verified PIT observation; we count series, not features.
            eligible_limit=(ny_date-timedelta(days=1)).isoformat()
            eligible=set()
            for row in rows_csv(calendar):
                if row.get("first_release_date","")<=eligible_limit and row.get("series_id") in ALFRED_REQUIRED:
                    eligible.add(row["series_id"])
            date_only_coverage=sorted(eligible)
        gate4={"status":"BLOCKED_UNATTESTED_PIT",
               "price_assumed_decision_at":at,
               "price_feature_research_ready":bool(price_audit.get("research_feature_ready")),
               "price_provider_clock_verified":False,
               "price_roll_verified":False,
               "date_only_conservative_macro_candidates":date_only_coverage,
               "macro_series_with_verified_intraday_receipt":0,
               "verified_news_receipts_before_price_decision":len(usable_news),
               "historic_news_universe_matches_frozen_model":False,
               "blocked_reasons":[
                   "NO_ATTESTED_INTRADAY_MACRO_RELEASE_AND_ORIGINAL_RECEIPT",
                   "FROZEN_FJ_WEBULL_NEWS_FEATURES_NOT_MATCHED_BY_OFFICIAL_RSS",
                   "PRICE_PROVIDER_CLOCK_AND_ROLL_UNVERIFIED"
               ]}
        if not price_audit.get("research_feature_ready"):
            gate4["blocked_reasons"].append("HISTORICAL_PRICE_FEATURE_NOT_READY")
        if not usable_news:
            gate4["blocked_reasons"].append("NO_NEWS_FIRST_RECEIVED_BEFORE_ARCHIVED_PRICE_DECISION")
        return {**base,"status":"GATE3_VERIFIED_GATE4_BLOCKED",
                "gate3":gate3,"gate4":gate4}
    except (OSError,KeyError,ValueError,TypeError,UnicodeDecodeError,AttributeError,json.JSONDecodeError) as exc:
        return {**base,"status":"BLOCKED","error_class":type(exc).__name__,
                "reason":"INVALID_ISOLATED_SNAPSHOT_OR_AUDIT_INPUT"}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--snapshot",required=True,
                   help="Existing isolated snapshot path. Never creates a new fetch.")
    p.add_argument("--root",default=".")
    a=p.parse_args()
    print(json.dumps(audit_snapshot(a.root,a.snapshot),ensure_ascii=False,indent=2))

if __name__=="__main__":main()
