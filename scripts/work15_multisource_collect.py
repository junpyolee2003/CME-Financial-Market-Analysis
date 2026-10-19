"""Single-run, isolated Work15 multi-provider SHADOW research collection.

Runs existing ALFRED and daily market providers, plus separately identified
official Fed/BLS RSS receipts. Does NOT backdate live observations, attest
macroeconomic release clocks, replace the historical news sources, load models,
run strategies, place orders, or alter Work15 systemd services.
"""
from __future__ import annotations
import argparse
from dataclasses import replace
from datetime import datetime,timedelta,timezone
import json,os
import importlib.util
from pathlib import Path
import tempfile
from zoneinfo import ZoneInfo

from scripts.work15_official_rss import collect as collect_rss,write_jsonl

def safe_failure(exc):
    """Redact provider secrets while revealing actionable dependency failures."""
    result={"status":"FAILED","reason_class":type(exc).__name__}
    if isinstance(exc,ImportError):
        # Both legacy collectors use pandas.to_parquet; pandas raises ImportError
        # without pyarrow or fastparquet. Module presence does not guarantee ABI health.
        result["pyarrow_module_found"]=importlib.util.find_spec("pyarrow") is not None
        result["fastparquet_module_found"]=importlib.util.find_spec("fastparquet") is not None
        result["action"]="CHECK_PARQUET_ENGINE_IN_WORK15_VENV"
    return result

ROOT=Path(__file__).resolve().parents[1]
BASE_REL=Path("data/runtime/competition2026/work15_multisource")

def short_status(frame):
    return [{"series_id":str(row["series_id"]),"status":str(row["status"]),
             "latest_reference_date":str(row.get("provider_last_reference_date",row.get("end_date",""))),
             "new_reference_periods":int(row.get("new_reference_periods",0))}
            for row in frame.to_dict("records")]

def run(root=ROOT, *,now=None, run_alfred=True,run_market=True,run_news=True,
        alfred_refresh=None,market_refresh=None,news_collect=None,progress=None):
    root=Path(root).resolve()
    now=datetime.now(timezone.utc) if now is None else now
    if now.tzinfo is None:raise ValueError("UTC_CLOCK_REQUIRED")
    now=now.astimezone(timezone.utc)
    cutoff=now.astimezone(ZoneInfo("America/New_York")).date()
    from src.operations.market_inputs import load_env_file,load_specs,refresh_market_inputs
    from src.operations.alfred_calendar import load_config,refresh_alfred_calendar
    load_env_file(root/".env")
    alfred_refresh=refresh_alfred_calendar if alfred_refresh is None else alfred_refresh
    market_refresh=refresh_market_inputs if market_refresh is None else market_refresh
    news_collect=collect_rss if news_collect is None else news_collect

    base=root/BASE_REL
    # Never follow a redirected/symlinked output root to a protected archive.
    if base.is_symlink() or any(p.is_symlink() for p in [base.parent,base.parent.parent]):
        raise ValueError("UNSAFE_OUTPUT_SYMLINK")
    base.mkdir(parents=True,exist_ok=True,mode=0o700)
    # A unique directory prevents modification of any prior snapshot.
    run_dir=Path(tempfile.mkdtemp(prefix="snapshot-",dir=base)).resolve()
    os.chmod(run_dir,0o700)
    report={"status":"RESEARCH_MULTI_PROVIDER_INCOMPLETE",
       "snapshot_path":str(run_dir.relative_to(root)),"asof_utc":now.isoformat(),
       "providers":{},"research_only":True,
       "macro_intraday_release_clock_verified":False,
       "historical_news_source_compatible":False,
       "price_macro_news_model_inference_executed":False,
       "production_ready":False,"execution_permitted":False,
       "existing_shadow_service_modified":False,
       "existing_price_archive_modified":False,
       "frozen_models_modified":False}
    try:
        if run_alfred:
            if progress:progress("ALFRED: reading 11 vintage series into isolated snapshot")
            if not os.environ.get("FRED_API_KEY","").strip():
                report["providers"]["ALFRED"]={"status":"BLOCKED","reason":"FRED_API_KEY_MISSING"}
            else:
                try:
                    config=load_config(root/"config/alfred_calendar_v1.yaml")
                    # NEVER use the configured global data/update_cache output.
                    status,_,_=alfred_refresh(config,as_of=cutoff,output_dir=run_dir/"alfred")
                    items=short_status(status)
                    report["providers"]["ALFRED"]={"status":"FETCHED" if all(x["status"]=="ok" for x in items) else "PARTIAL_OR_FAILED",
                      "series":items,"date_only_vintage_not_verified_intraday":True}
                except Exception as exc:
                    report["providers"]["ALFRED"]={"status":"FAILED","reason_class":type(exc).__name__}
        else:
            report["providers"]["ALFRED"]={"status":"SKIPPED"}
        if run_market:
            if progress:progress("MARKET: FRED, Yahoo, Cboe, EODHD recent window")
            if not (os.environ.get("FRED_API_KEY","").strip() and os.environ.get("EODHD_API_KEY","").strip()):
                report["providers"]["MARKET"]={"status":"BLOCKED","reason":"FRED_OR_EODHD_KEY_MISSING"}
            else:
                try:
                    specs,settings=load_specs(root/"config/market_inputs_v1.yaml")
                    # Only recent vendor observations. Preserve full frozen baselines
                    # through the existing official stitch_frozen_baseline code.
                    start=cutoff-timedelta(days=90)
                    recent={k:replace(v,start_date=max(v.start_date,start)) for k,v in specs.items()}
                    status,_=market_refresh(recent,output_dir=run_dir/"market_inputs",
                        as_of=cutoff,overlap_days=10,full=False)
                    items=short_status(status)
                    report["providers"]["MARKET"]={"status":"FETCHED" if all(x["status"]=="ok" for x in items) else "PARTIAL_OR_FAILED",
                      "series":items,"source_window_calendar_days":90,
                      "daily_close_is_not_intraday_news_or_macro":True}
                except Exception as exc:
                    report["providers"]["MARKET"]={"status":"FAILED","reason_class":type(exc).__name__}
        else:
            report["providers"]["MARKET"]={"status":"SKIPPED"}
        if run_news:
            if progress:progress("OFFICIAL_RSS: Fed and BLS first-seen receipts")
            try:
                news,feeds=news_collect()
                # Exclusive create in an isolated new snapshot; never touch any
                # existing work15_news.jsonl or historical training news.
                if news:
                    write_jsonl(run_dir/"official_rss_receipts.jsonl",news)
                report["providers"]["OFFICIAL_RSS"]={
                    "status":"RECEIVED" if news and all(x["status"]=="RECEIVED" for x in feeds) else
                       "PARTIAL_OR_FAILED" if news else "BLOCKED",
                    "feeds":feeds,"first_observed_rows":len(news),
                    "receipt_time_is_first_observation_not_historical_publication":True,
                    "not_the_historical_financialjuice_webull_feed":True}
            except Exception as exc:
                report["providers"]["OFFICIAL_RSS"]={"status":"FAILED","reason_class":type(exc).__name__}
        else:
            report["providers"]["OFFICIAL_RSS"]={"status":"SKIPPED"}
        statuses=[v["status"] for v in report["providers"].values()]
        report["status"]="RESEARCH_SOURCES_COLLECTED_NOT_MODEL_READY" if statuses==["FETCHED","FETCHED","RECEIVED"] else "RESEARCH_MULTI_PROVIDER_INCOMPLETE"
        report["blockers"]=[
          "ALFRED_VINTAGE_DAY_DOES_NOT_ATTEST_EXACT_RELEASE_OR_RECEIPT_TIME",
          "OFFICIAL_RSS_IS_NOT_THE_FROZEN_MODEL_NEWS_UNIVERSE",
          "NO_VALIDATED_MULTISOURCE_WORK13_14_MODEL_FEATURE_FRAME",
          "NO_PROGRAMGARDEN_MULTISOURCE_ROUTE",
          "EXECUTION_FORBIDDEN"]
    finally:
        path=run_dir/"report.json"
        temp=run_dir/"report.json.tmp"
        temp.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        os.chmod(temp,0o600)
        temp.replace(path)
    return report

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,default=ROOT)
    p.add_argument("--skip-alfred",action="store_true")
    p.add_argument("--skip-market",action="store_true")
    p.add_argument("--skip-news",action="store_true")
    a=p.parse_args()
    try:
        result=run(a.root,run_alfred=not a.skip_alfred,
                   run_market=not a.skip_market,run_news=not a.skip_news,
                   progress=lambda message: print("Work15 "+message,flush=True))
    except Exception as exc:
        result={"status":"FAILED_SAFE","reason_class":type(exc).__name__,
                "execution_permitted":False,"production_ready":False}
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result["status"]=="RESEARCH_SOURCES_COLLECTED_NOT_MODEL_READY" else 2
if __name__=="__main__":
    raise SystemExit(main())
