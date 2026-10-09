"""Pin every network/team input of the silver integrated research into one hashed folder.

Runs once per analysis date. scripts/build_silver_research.py reads only these files.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yaml
import yfinance as yf

ROOT = Path(__file__).resolve().parents[1]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def daily_history(ticker: str, end_exclusive: str) -> pd.DataFrame:
    frame = yf.download(ticker, start="2000-08-01", end=end_exclusive, auto_adjust=False, progress=False,
                        multi_level_index=False)
    if frame.empty:
        raise ValueError(f"no rows for {ticker}")
    frame = frame.reset_index().rename(columns={"Date": "date"})
    frame["date"] = pd.to_datetime(frame["date"]).dt.strftime("%Y-%m-%d")
    return frame[["date", "Open", "High", "Low", "Close", "Volume"]]


def main() -> int:
    cfg = yaml.safe_load((ROOT / "config/silver_research_v1.yaml").read_text(encoding="utf-8"))
    snap = ROOT / cfg["snapshot_dir"]
    snap.mkdir(parents=True, exist_ok=True)
    as_of = str(cfg["as_of"])
    files = []

    # Completed sessions only: the as-of date's own session is still trading.
    for ticker, stem in [("SI=F", "SI_continuous"), (f"{cfg['execution_contract']}.CMX", cfg["execution_contract"])]:
        path = snap / f"{stem}_daily.csv"
        daily_history(ticker, as_of).to_csv(path, index=False, encoding="utf-8-sig")
        files.append({"series": stem, "origin": f"yfinance {ticker} daily, sessions before {as_of}", "path": path})

    captured = datetime.now(timezone.utc)
    rows = []
    for symbol in cfg["curve_contracts"]:
        ticker = yf.Ticker(f"{symbol}.CMX")
        history = ticker.history(period="5d", interval="1d", auto_adjust=False)
        info = ticker.fast_info
        last_session = history.iloc[-1] if len(history) else None
        rows.append({
            "symbol": symbol,
            "last_price": float(info.last_price) if info.last_price else None,
            "previous_close": float(info.previous_close) if info.previous_close else None,
            "last_session_date": history.index[-1].strftime("%Y-%m-%d") if len(history) else None,
            "last_session_volume": int(last_session["Volume"]) if last_session is not None else None,
            "captured_utc": captured.isoformat(),
        })
    curve = snap / "curve_quotes.csv"
    pd.DataFrame(rows).to_csv(curve, index=False, encoding="utf-8-sig")
    files.append({"series": "curve_quotes", "origin": "yfinance fast_info, delayed intraday", "path": curve})

    team = Path(cfg["team_snapshot_dir"])
    for name in cfg["team_series"]:
        source = team / "series" / f"{name}.csv"
        target = snap / f"team_{name}.csv"
        shutil.copyfile(source, target)
        files.append({"series": name, "origin": f"team snapshot {cfg['team_snapshot_run']} series/{name}.csv",
                      "path": target})
    for name in ("macro.csv", "summary.json"):
        source = team / "regime" / name
        target = snap / f"team_regime_{name}"
        shutil.copyfile(source, target)
        files.append({"series": f"regime_{name}", "origin": f"team snapshot {cfg['team_snapshot_run']} regime/{name}",
                      "path": target})

    manifest = {
        "analysis_id": cfg["analysis_id"], "as_of": as_of, "captured_utc": captured.isoformat(),
        "network_collection_performed": True,
        "files": [{"series": f["series"], "origin": f["origin"], "path": f["path"].relative_to(ROOT).as_posix(),
                   "sha256": sha256(f["path"])} for f in files],
    }
    (snap / "provenance.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"files": len(files), "captured_utc": manifest["captured_utc"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
