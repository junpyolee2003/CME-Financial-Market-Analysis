"""Pin the network inputs of the silver first pass into a hashed snapshot folder.

Run once per analysis date. Everything downstream (scripts/analyze_silver.py) reads
only the pinned files. Macro series (DXY, REAL10, HY_OAS) and the saved regime run
are copied from the WTI first-pass snapshot and are not re-collected here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import yaml
import yfinance as yf

ROOT = Path(__file__).resolve().parents[1]
CFTC_URL = "https://publicreporting.cftc.gov/resource/72hh-3qpy.json"
# Socrata field names -> stored CFTC column names used by src.analysis.wti.cot_position_context
CFTC_FIELDS = {
    "report_date_as_yyyy_mm_dd": "as_of_date", "cftc_contract_market_code": "CFTC_Contract_Market_Code",
    "open_interest_all": "Open_Interest_All",
    "m_money_positions_long_all": "M_Money_Positions_Long_All", "m_money_positions_short_all": "M_Money_Positions_Short_All",
    "prod_merc_positions_long": "Prod_Merc_Positions_Long_All", "prod_merc_positions_short": "Prod_Merc_Positions_Short_All",
    "swap_positions_long_all": "Swap_Positions_Long_All", "swap__positions_short_all": "Swap__Positions_Short_All",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch_prices(ticker: str, start: str, end_exclusive: str) -> pd.DataFrame:
    frame = yf.download(ticker, start=start, end=end_exclusive, auto_adjust=False, progress=False,
                        multi_level_index=False)
    if frame.empty:
        raise ValueError(f"No Yahoo rows for {ticker}")
    frame = frame.reset_index().rename(columns={"Date": "date"})
    frame["date"] = pd.to_datetime(frame["date"]).dt.strftime("%Y-%m-%d")
    return frame[["date", "Open", "High", "Low", "Close", "Adj Close", "Volume"]]


def fetch_cot_after(code: str, after: str) -> pd.DataFrame:
    query = (f"?cftc_contract_market_code={code}&$where=report_date_as_yyyy_mm_dd%20%3E%20%27{after}T00:00:00.000%27"
             f"&$order=report_date_as_yyyy_mm_dd&$select={','.join(CFTC_FIELDS)}")
    with urllib.request.urlopen(CFTC_URL + query, timeout=60) as response:
        rows = json.loads(response.read())
    frame = pd.DataFrame(rows, columns=list(CFTC_FIELDS)).rename(columns=CFTC_FIELDS)
    frame["as_of_date"] = pd.to_datetime(frame.as_of_date).dt.strftime("%Y-%m-%d")
    return frame


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/silver_analysis_v1.yaml")
    args = parser.parse_args()
    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8-sig"))
    as_of = pd.Timestamp(cfg["as_of"])
    snap = ROOT / cfg["snapshot_dir"]
    snap.mkdir(parents=True, exist_ok=True)
    # The as-of date's own US session is unfinished when the snapshot is taken.
    end_exclusive = str(as_of.date())
    files = []

    for ticker, stem in cfg["snapshot"]["continuous"].items():
        path = snap / f"{stem}.csv"
        fetch_prices(ticker, "2000-08-01", end_exclusive).to_csv(path, index=False, encoding="utf-8-sig")
        files.append({"series": stem, "origin": f"yfinance:{ticker}", "snapshot_path": path.relative_to(ROOT).as_posix()})
    recent_start = str((as_of - timedelta(days=cfg["snapshot"]["contract_lookback_days"])).date())
    for ticker, stem in cfg["snapshot"]["contracts"].items():
        path = snap / f"{stem}.csv"
        fetch_prices(ticker, recent_start, end_exclusive).to_csv(path, index=False, encoding="utf-8-sig")
        files.append({"series": stem, "origin": f"yfinance:{ticker}", "snapshot_path": path.relative_to(ROOT).as_posix()})

    stored = pd.read_csv(ROOT / cfg["cot"]["stored_path"], encoding="utf-8-sig", dtype={"CFTC_Contract_Market_Code": "string"})
    newer = fetch_cot_after(cfg["cot"]["contract_code"], stored.as_of_date.max())
    # Same default rule the stored collection uses: Tuesday reference + 3 days, unless shown otherwise.
    newer["release_date"] = (pd.to_datetime(newer.as_of_date) + pd.Timedelta(days=3)).dt.strftime("%Y-%m-%d")
    newer["release_date_source"] = "rule_snapshot_append"
    newer = newer.loc[pd.to_datetime(newer.release_date).le(as_of)]
    columns = list(CFTC_FIELDS.values()) + ["release_date", "release_date_source"]
    cot = pd.concat([stored[columns], newer[columns]], ignore_index=True)
    cot_path = snap / "SI_cot_disaggregated.csv"
    cot.to_csv(cot_path, index=False, encoding="utf-8-sig")
    files.append({"series": "SI_cot_disaggregated", "origin": f"{cfg['cot']['stored_path']} + {CFTC_URL} ({len(newer)} appended)",
                  "snapshot_path": cot_path.relative_to(ROOT).as_posix()})

    for name in ("DXY", "REAL10", "HY_OAS", "regime_summary"):
        path = snap / (f"{name}.json" if name == "regime_summary" else f"{name}.csv")
        files.append({"series": name, "origin": "analysis/snapshots/wti_first_pass_2026-09-29 (dashboard run 20260928T074143_14a14d58)",
                      "snapshot_path": path.relative_to(ROOT).as_posix()})
    for item in files:
        item["sha256"] = sha256(ROOT / item["snapshot_path"])
    provenance = {"snapshot_captured_on": str(date.today()), "as_of": str(as_of.date()),
                  "network_collection_performed": True, "price_end_exclusive": end_exclusive, "files": files}
    (snap / "provenance.json").write_text(json.dumps(provenance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(provenance, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
