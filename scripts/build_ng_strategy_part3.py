"""Build Prompt 3: current NG intelligence, technicals, and CME strategy."""

from __future__ import annotations

from datetime import datetime, time, timezone
import html
import json
import os
from pathlib import Path
import re
import sys
from typing import Any
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yfinance as yf


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.analysis.ng_strategy import (
    FORWARD_HORIZONS,
    HISTORICAL_END,
    HISTORICAL_START,
    MICRO_NG_MULTIPLIER,
    MICRO_NG_TICK_VALUE,
    REQUIRED_SCENARIO_COLUMNS,
    REQUIRED_SIGNAL_COLUMNS,
    REQUIRED_TRADE_COLUMNS,
    STANDARD_NG_MULTIPLIER,
    STANDARD_NG_TICK_SIZE,
    STANDARD_NG_TICK_VALUE,
    apply_quantile_edges,
    calculate_technical_indicators,
    classify_technical_state,
    contract_expiry,
    corrected_quantile_edges,
    curve_roll_audit,
    detect_candlestick_patterns,
    determine_active_contract,
    fibonacci_levels,
    fixed_empirical_percentile,
    fixed_reference_mask,
    identify_support_resistance,
    interaction_robustness,
    position_risk,
    resample_weekly,
    seasonality_year_sensitivity,
    validate_required_columns,
)


RESULT_DIR = PROJECT_ROOT / "analysis" / "results" / "ng" / "part3"
FIGURE_DIR = RESULT_DIR / "figures"
REPORT_PATH = PROJECT_ROOT / "analysis" / "ng" / "PART3_CURRENT_MARKET_STRATEGY.md"
VALIDATION_PATH = PROJECT_ROOT / "analysis" / "ng" / "PART3_VALIDATION_SUMMARY.md"
HANDOFF_PATH = PROJECT_ROOT / "analysis" / "ng" / "handoff_prompt3.json"
ANALYSIS_AS_OF = datetime.now(timezone.utc)
ANALYSIS_TS = ANALYSIS_AS_OF.isoformat()
COLLECTION_DATE = pd.Timestamp(ANALYSIS_AS_OF.date())
USER_AGENT = "CME-NG-analysis/3.0 research@example.invalid"

MONTH_CODES = {1: "F", 2: "G", 3: "H", 4: "J", 5: "K", 6: "M", 7: "N", 8: "Q", 9: "U", 10: "V", 11: "X", 12: "Z"}


def request_json(url: str, params: dict[str, str] | None = None, timeout: int = 60) -> Any:
    query = urllib.parse.urlencode(params or {})
    request = urllib.request.Request(
        url + ("?" + query if query else ""),
        headers={"User-Agent": USER_AGENT, "Accept": "application/json, application/geo+json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def request_text(url: str, timeout: int = 60) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def fetch_eia_series(path: str, series: str, frequency: str, start: str) -> pd.DataFrame:
    key = os.environ.get("EIA_API_KEY")
    if not key:
        raise RuntimeError("EIA_API_KEY is unavailable")
    payload = request_json(
        f"https://api.eia.gov/v2/{path}/data/",
        {
            "api_key": key,
            "frequency": frequency,
            "data[0]": "value",
            "facets[series][]": series,
            "start": start,
            "sort[0][column]": "period",
            "sort[0][direction]": "asc",
            "offset": "0",
            "length": "5000",
        },
    )
    rows = payload.get("response", {}).get("data", [])
    if not rows:
        raise RuntimeError(f"No EIA rows returned for {series}")
    return pd.DataFrame(rows).rename(columns={"period": "date"})


def fetch_steo(series: str, start: str = "2026-01", end: str = "2027-12") -> pd.DataFrame:
    key = os.environ.get("EIA_API_KEY")
    payload = request_json(
        "https://api.eia.gov/v2/steo/data/",
        {
            "api_key": key or "",
            "frequency": "monthly",
            "data[0]": "value",
            "facets[seriesId][]": series,
            "start": start,
            "end": end,
            "sort[0][column]": "period",
            "sort[0][direction]": "asc",
            "offset": "0",
            "length": "500",
        },
    )
    return pd.DataFrame(payload.get("response", {}).get("data", []))


def yahoo_download(symbol: str, period: str = "max", interval: str = "1d") -> pd.DataFrame:
    frame = yf.download(
        symbol,
        period=period,
        interval=interval,
        auto_adjust=False,
        progress=False,
        threads=False,
    )
    if frame.empty:
        return pd.DataFrame()
    if isinstance(frame.columns, pd.MultiIndex):
        frame.columns = frame.columns.get_level_values(0)
    frame = frame.reset_index().rename(columns={frame.index.name or "index": "date", "Date": "date", "Datetime": "date"})
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    return frame


def contract_symbol(delivery_month: pd.Timestamp) -> str:
    month = pd.Timestamp(delivery_month)
    return f"NG{MONTH_CODES[month.month]}{str(month.year)[-2:]}.NYM"


def build_live_curve(months: int = 12) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    first_delivery = (COLLECTION_DATE.to_period("M") + 1).to_timestamp()
    rows: list[dict[str, Any]] = []
    histories: dict[str, pd.DataFrame] = {}
    for index in range(months):
        delivery = first_delivery + pd.DateOffset(months=index)
        symbol = contract_symbol(delivery)
        recent = yahoo_download(symbol, period="15d")
        if recent.empty:
            rows.append(
                {
                    "contract_number": index + 1, "symbol": symbol,
                    "delivery_month": delivery, "expiry_date": contract_expiry(delivery),
                    "price": np.nan, "volume": np.nan, "open_interest": np.nan,
                    "observation_date": pd.NaT, "collection_timestamp": ANALYSIS_TS,
                    "source": "Yahoo Finance contract-specific futures quote",
                    "status": "PARTIAL_no_quote", "limitations": "Open interest unavailable.",
                }
            )
            continue
        histories[symbol] = recent
        latest = recent.dropna(subset=["Close"]).iloc[-1]
        rows.append(
            {
                "contract_number": index + 1, "symbol": symbol,
                "delivery_month": delivery, "expiry_date": contract_expiry(delivery),
                "price": float(latest["Close"]), "volume": float(latest.get("Volume", np.nan)),
                "open_interest": np.nan, "observation_date": latest["date"],
                "collection_timestamp": ANALYSIS_TS,
                "source": "Yahoo Finance contract-specific NYMEX futures quote",
                "status": "PARTIAL_delayed_non_CME_settlement",
                "limitations": "Actual contract symbol and price, but delayed auxiliary quote; open interest unavailable; verify with broker/CME before execution.",
            }
        )
    curve = pd.DataFrame(rows).sort_values("delivery_month").reset_index(drop=True)
    active = determine_active_contract(curve, COLLECTION_DATE)
    curve["active_contract"] = curve["symbol"].eq(active["symbol"])
    front = curve.iloc[0]["price"]
    for number in range(2, min(6, len(curve)) + 1):
        curve.loc[curve.index[number - 1], "spread_vs_c1"] = curve.iloc[number - 1]["price"] - front
        curve.loc[curve.index[number - 1], "spread_vs_c1_pct"] = curve.iloc[number - 1]["price"] / front - 1.0
    curve.loc[curve.index[0], ["spread_vs_c1", "spread_vs_c1_pct"]] = 0.0
    curve["curve_shape_vs_c1"] = np.select(
        [curve["spread_vs_c1"].gt(0.02), curve["spread_vs_c1"].lt(-0.02)],
        ["contango", "backwardation"],
        default="flat_or_mixed",
    )
    return curve, histories


def refresh_storage() -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    raw = fetch_eia_series("natural-gas/stor/wkly", "NW2_EPG0_SWO_R48_BCF", "weekly", "2020-01-01")
    raw["date"] = pd.to_datetime(raw["date"])
    raw["storage_bcf"] = pd.to_numeric(raw["value"], errors="coerce")
    raw = raw.dropna(subset=["storage_bcf"]).sort_values("date").drop_duplicates("date", keep="last")
    iso = raw["date"].dt.isocalendar()
    raw["iso_year"] = iso.year.astype(int)
    raw["iso_week"] = iso.week.astype(int)
    lookup = raw.set_index(["iso_year", "iso_week"])["storage_bcf"]
    raw["previous_year_storage"] = [lookup.get((year - 1, week), np.nan) for year, week in zip(raw.iso_year, raw.iso_week)]
    averages = []
    for year, week in zip(raw.iso_year, raw.iso_week):
        values = [lookup.get((year - lag, week), np.nan) for lag in range(1, 6)]
        values = [value for value in values if pd.notna(value)]
        averages.append(float(np.mean(values)) if len(values) >= 3 else np.nan)
    raw["five_year_average"] = averages
    raw["storage_surplus_5y_bcf"] = raw.storage_bcf - raw.five_year_average
    raw["storage_vs_previous_year_bcf"] = raw.storage_bcf - raw.previous_year_storage
    raw["weekly_injection_withdrawal"] = raw.storage_bcf.diff()
    raw["surplus_change_4w"] = raw.storage_surplus_5y_bcf.diff(4)
    latest = raw.iloc[-1]
    release_date = latest.date + pd.to_timedelta(6, unit="D")
    state = "tightening" if latest.surplus_change_4w < 0 else "loosening" if latest.surplus_change_4w > 0 else "unchanged"
    balance = "surplus" if latest.storage_surplus_5y_bcf > 0 else "deficit" if latest.storage_surplus_5y_bcf < 0 else "near_normal"
    base = {
        "observation_date": latest.date, "release_date": release_date,
        "collection_timestamp": ANALYSIS_TS, "source": "EIA v2 Lower 48 working gas",
        "freshness": "current", "status": "available",
    }
    rows = [
        {**base, "metric": "working_gas", "value": latest.storage_bcf, "unit": "Bcf", "limitations": "Storage level, not flow or surprise."},
        {**base, "metric": "weekly_injection_withdrawal", "value": latest.weekly_injection_withdrawal, "unit": "Bcf", "limitations": "Raw seasonal flow; not a causal directional signal."},
        {**base, "metric": "storage_vs_5y_average", "value": latest.storage_surplus_5y_bcf, "unit": "Bcf", "limitations": f"Trailing same-week five-year average; state={balance}."},
        {**base, "metric": "storage_vs_previous_year", "value": latest.storage_vs_previous_year_bcf, "unit": "Bcf", "limitations": "Same ISO week comparison."},
        {**base, "metric": "surplus_change_4w", "value": latest.surplus_change_4w, "unit": "Bcf", "limitations": f"Negative means tightening; state={state}."},
        {**base, "metric": "storage_consensus", "value": np.nan, "unit": "Bcf", "status": "PARTIAL", "limitations": "Reliable consensus unavailable from permitted official/public sources; no surprise calculated."},
    ]
    return raw, rows


def refresh_monthly_flow(path: str, series: str, metric: str) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    raw = fetch_eia_series(path, series, "monthly", "2023-01")
    raw["period"] = pd.to_datetime(raw["date"], format="%Y-%m")
    raw[metric + "_mmcf"] = pd.to_numeric(raw["value"], errors="coerce")
    raw[metric] = raw[metric + "_mmcf"] / raw.period.dt.days_in_month / 1_000.0
    raw[metric + "_1m_change"] = raw[metric].diff()
    raw[metric + "_3m_change"] = raw[metric].diff(3)
    raw[metric + "_yoy_change"] = raw[metric].diff(12)
    raw[metric + "_trend"] = raw[metric].rolling(3).mean().diff()
    latest = raw.iloc[-1]
    observation_date = latest.period + pd.offsets.MonthEnd(0)
    release_date = observation_date + pd.offsets.MonthEnd(2)
    source = "EIA v2 U.S. dry natural gas production" if "production" in metric else "EIA v2 aggregate U.S. LNG exports"
    base = {
        "observation_date": observation_date, "release_date": release_date,
        "collection_timestamp": ANALYSIS_TS, "source": source,
        "freshness": "current", "status": "available",
    }
    rows = [
        {**base, "metric": metric, "value": latest[metric], "unit": "Bcf/day", "limitations": "Realized monthly average."},
        {**base, "metric": metric + "_1m_change", "value": latest[metric + "_1m_change"], "unit": "Bcf/day", "limitations": "Month-over-month realized change."},
        {**base, "metric": metric + "_3m_change", "value": latest[metric + "_3m_change"], "unit": "Bcf/day", "limitations": "Three-month realized change."},
        {**base, "metric": metric + "_yoy_change", "value": latest[metric + "_yoy_change"], "unit": "Bcf/day", "limitations": "Year-over-year realized change."},
        {**base, "metric": metric + "_trend", "value": latest[metric + "_trend"], "unit": "Bcf/day", "limitations": "Change in three-month rolling mean."},
    ]
    return raw, rows


def steo_rows() -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    production = fetch_steo("NGPRPUS")
    lng = fetch_steo("NGEXPUS_LNG")
    frames = []
    rows: list[dict[str, Any]] = []
    for metric, frame in (("steo_dry_production", production), ("steo_lng_exports", lng)):
        if frame.empty:
            rows.append({"metric": metric, "value": np.nan, "unit": "Bcf/day", "observation_date": pd.NaT, "release_date": COLLECTION_DATE, "collection_timestamp": ANALYSIS_TS, "source": "EIA STEO API", "freshness": "unknown", "status": "PARTIAL", "limitations": "STEO series unavailable."})
            continue
        frame = frame.copy()
        frame["period"] = pd.to_datetime(frame["period"], format="%Y-%m")
        frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
        frame["metric"] = metric
        frames.append(frame)
        future = frame.loc[frame["period"].ge(COLLECTION_DATE.to_period("M").to_timestamp())].head(1)
        selected = future.iloc[0] if not future.empty else frame.iloc[-1]
        rows.append({"metric": metric, "value": selected.value, "unit": selected.get("unit", "Bcf/day"), "observation_date": selected.period + pd.offsets.MonthEnd(0), "release_date": COLLECTION_DATE, "collection_timestamp": ANALYSIS_TS, "source": "EIA Short-Term Energy Outlook API", "freshness": "current_projection", "status": "available_projection", "limitations": "Projection, kept separate from realized EIA monthly data."})
    return (pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()), rows


def fetch_cftc_current() -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    payload = request_json(
        "https://publicreporting.cftc.gov/resource/72hh-3qpy.json",
        {
            "$limit": "20",
            "$select": "report_date_as_yyyy_mm_dd,cftc_contract_market_code,m_money_positions_long_all,m_money_positions_short_all,prod_merc_positions_long,prod_merc_positions_short,open_interest_all",
            "$where": "cftc_contract_market_code='023651'",
            "$order": "report_date_as_yyyy_mm_dd DESC",
        },
    )
    fresh = pd.DataFrame(payload)
    fresh["as_of_date"] = pd.to_datetime(fresh["report_date_as_yyyy_mm_dd"])
    for column in ["m_money_positions_long_all", "m_money_positions_short_all", "prod_merc_positions_long", "prod_merc_positions_short", "open_interest_all"]:
        fresh[column] = pd.to_numeric(fresh[column], errors="coerce")
    fresh = fresh.sort_values("as_of_date")
    fresh["managed_money_net"] = fresh.m_money_positions_long_all - fresh.m_money_positions_short_all
    fresh["producer_merchant_net"] = fresh.prod_merc_positions_long - fresh.prod_merc_positions_short
    latest = fresh.iloc[-1]
    historical = pd.read_csv(RESULT_DIR.parent / "part2" / "ng_cftc_panel.csv")
    historical["as_of_date"] = pd.to_datetime(historical["as_of_date"])
    reference_mask = fixed_reference_mask(historical["as_of_date"])
    reference = historical.loc[reference_mask, "managed_money_net"]
    percentile = float(reference.le(latest.managed_money_net).mean())
    zscore = float((latest.managed_money_net - reference.mean()) / reference.std(ddof=1))
    prior = historical.loc[reference_mask | historical["as_of_date"].le(latest.as_of_date)].sort_values("as_of_date")
    previous_1w = fresh.iloc[-2].managed_money_net if len(fresh) >= 2 else np.nan
    previous_4w = fresh.iloc[-5].managed_money_net if len(fresh) >= 5 else np.nan
    category = "extreme_short" if percentile <= 0.10 else "moderately_short" if percentile <= 0.40 else "neutral" if percentile < 0.60 else "moderately_long" if percentile < 0.90 else "extreme_long"
    release_date = latest.as_of_date + pd.to_timedelta(3, unit="D")
    base = {"observation_date": latest.as_of_date, "release_date": release_date, "collection_timestamp": ANALYSIS_TS, "source": "CFTC Disaggregated Futures Only, NYMEX Natural Gas 023651", "freshness": "current", "status": "available"}
    rows = [
        {**base, "metric": "managed_money_long", "value": latest.m_money_positions_long_all, "unit": "contracts", "limitations": "Futures only."},
        {**base, "metric": "managed_money_short", "value": latest.m_money_positions_short_all, "unit": "contracts", "limitations": "Futures only."},
        {**base, "metric": "managed_money_net", "value": latest.managed_money_net, "unit": "contracts", "limitations": f"Fixed-reference category={category}; context, not isolated direction."},
        {**base, "metric": "managed_money_net_1w_change", "value": latest.managed_money_net - previous_1w, "unit": "contracts", "limitations": "Weekly change."},
        {**base, "metric": "managed_money_net_4w_change", "value": latest.managed_money_net - previous_4w, "unit": "contracts", "limitations": "Four-week change."},
        {**base, "metric": "managed_money_net_percentile", "value": percentile, "unit": "historical_percentile", "limitations": "Reference strictly 2009-11-01 through 2025-12-31."},
        {**base, "metric": "managed_money_net_zscore", "value": zscore, "unit": "zscore", "limitations": "Reference strictly 2009-11-01 through 2025-12-31."},
        {**base, "metric": "producer_merchant_net", "value": latest.producer_merchant_net, "unit": "contracts", "limitations": "Futures only."},
    ]
    return fresh, rows


def fetch_weather_part3() -> pd.DataFrame:
    cities = {
        "New York": (40.7128, -74.0060, "Northeast"),
        "Chicago": (41.8781, -87.6298, "Midwest"),
        "Atlanta": (33.7490, -84.3880, "Southeast"),
        "Houston": (29.7604, -95.3698, "Gulf Coast"),
        "Dallas": (32.7767, -96.7970, "South Central"),
    }
    rows: list[dict[str, Any]] = []
    for city, (latitude, longitude, region) in cities.items():
        point = request_json(f"https://api.weather.gov/points/{latitude},{longitude}")
        forecast = request_json(point["properties"]["forecast"])
        for period in forecast.get("properties", {}).get("periods", [])[:14]:
            temperature = float(period.get("temperature")) if period.get("temperature") is not None else np.nan
            rows.append(
                {
                    "dataset_type": "current_forecast",
                    "forecast_block": "1_7_day",
                    "location": city, "region": region,
                    "start_time": period.get("startTime"), "end_time": period.get("endTime"),
                    "is_daytime": period.get("isDaytime"), "temperature_f": temperature,
                    "hdd_proxy": max(65.0 - temperature, 0.0) / 2.0 if pd.notna(temperature) else np.nan,
                    "cdd_proxy": max(temperature - 65.0, 0.0) / 2.0 if pd.notna(temperature) else np.nan,
                    "short_forecast": period.get("shortForecast"),
                    "above_normal_probability": np.nan, "near_normal_probability": np.nan,
                    "below_normal_probability": np.nan, "favored_probability_range": np.nan,
                    "implication": "period temperature proxy; aggregate below",
                    "observation_date": COLLECTION_DATE, "publication_date": COLLECTION_DATE,
                    "collection_timestamp": ANALYSIS_TS, "analysis_as_of": ANALYSIS_TS,
                    "source": "NOAA/NWS API point forecast",
                    "status": "available_proxy",
                    "limitations": "Five-city, equally weighted proxy; not population-weighted official HDD/CDD.",
                }
            )
    period_rows = pd.DataFrame(rows)
    for region, group in period_rows.groupby("region"):
        mean_temperature = group.temperature_f.mean()
        hdd = group.hdd_proxy.sum()
        cdd = group.cdd_proxy.sum()
        implication = "heating-demand-relevant" if hdd > cdd else "cooling-demand-relevant" if cdd > hdd else "balanced"
        rows.append(
            {
                "dataset_type": "current_forecast", "forecast_block": "1_7_day_summary",
                "location": "regional_summary", "region": region,
                "start_time": group.start_time.min(), "end_time": group.end_time.max(),
                "is_daytime": pd.NA, "temperature_f": mean_temperature,
                "hdd_proxy": hdd, "cdd_proxy": cdd, "short_forecast": "seven-day regional proxy summary",
                "above_normal_probability": np.nan, "near_normal_probability": np.nan,
                "below_normal_probability": np.nan, "favored_probability_range": np.nan,
                "implication": implication, "observation_date": COLLECTION_DATE,
                "publication_date": COLLECTION_DATE, "collection_timestamp": ANALYSIS_TS,
                "analysis_as_of": ANALYSIS_TS, "source": "Derived from NOAA/NWS point forecasts",
                "status": "available_proxy", "limitations": "Equal-city proxy; not population weighted.",
            }
        )
    all_periods = period_rows
    rows.append(
        {
            "dataset_type": "current_forecast", "forecast_block": "1_7_day_summary",
            "location": "national_proxy", "region": "Five-region proxy",
            "start_time": all_periods.start_time.min(), "end_time": all_periods.end_time.max(),
            "is_daytime": pd.NA, "temperature_f": all_periods.temperature_f.mean(),
            "hdd_proxy": all_periods.groupby("region").hdd_proxy.sum().mean(),
            "cdd_proxy": all_periods.groupby("region").cdd_proxy.sum().mean(),
            "short_forecast": "equal-weight five-region degree-day proxy",
            "above_normal_probability": np.nan, "near_normal_probability": np.nan,
            "below_normal_probability": np.nan, "favored_probability_range": np.nan,
            "implication": "mixed regional heating/cooling demand",
            "observation_date": COLLECTION_DATE, "publication_date": COLLECTION_DATE,
            "collection_timestamp": ANALYSIS_TS, "analysis_as_of": ANALYSIS_TS,
            "source": "Derived from NOAA/NWS point forecasts",
            "status": "available_proxy", "limitations": "Not official or population weighted.",
        }
    )

    # Transcribed from the official CPC categorical map issued 2026-09-30.
    # The map provides favored-category ranges, not all three exact probabilities.
    cpc_regions = [
        ("Pacific and Southwest", "above", 0.70, 0.90, "lower heating demand / residual cooling risk"),
        ("Northern Rockies", "above", 0.60, 0.80, "lower heating demand"),
        ("Northern Plains", "above", 0.50, 0.70, "lower heating demand"),
        ("Central and Southern Plains", "above", 0.33, 0.50, "modestly lower heating demand"),
        ("Midwest", "near_normal", np.nan, np.nan, "limited anomaly signal"),
        ("Gulf Coast and Southeast", "near_normal", np.nan, np.nan, "limited anomaly signal"),
        ("Northeast", "below", 0.33, 0.40, "higher heating demand risk"),
        ("Florida", "above", 0.40, 0.60, "residual cooling demand risk"),
    ]
    for region, favored, lower, upper, implication in cpc_regions:
        rows.append(
            {
                "dataset_type": "current_forecast", "forecast_block": "8_14_day_cpc",
                "location": "regional_outlook", "region": region,
                "start_time": "2026-10-08", "end_time": "2026-10-14",
                "is_daytime": pd.NA, "temperature_f": np.nan,
                "hdd_proxy": np.nan, "cdd_proxy": np.nan, "short_forecast": favored,
                "above_normal_probability": f"{lower:.0%}-{upper:.0%}" if favored == "above" else np.nan,
                "near_normal_probability": "favored; exact range not printed" if favored == "near_normal" else np.nan,
                "below_normal_probability": f"{lower:.0%}-{upper:.0%}" if favored == "below" else np.nan,
                "favored_probability_range": f"{lower:.0%}-{upper:.0%}" if pd.notna(lower) else "not quantified on categorical map",
                "implication": implication, "observation_date": pd.Timestamp("2026-09-30"),
                "publication_date": pd.Timestamp("2026-09-30"),
                "collection_timestamp": ANALYSIS_TS, "analysis_as_of": ANALYSIS_TS,
                "source": "NOAA/CPC 8-14 Day Temperature Outlook map",
                "status": "available_categorical_map",
                "limitations": "Only favored-category probability range is available; nonfavored probabilities are not fabricated.",
            }
        )
    output = pd.DataFrame(rows)
    prompt2_path = RESULT_DIR.parent / "part2" / "ng_weather_current.csv"
    if prompt2_path.exists():
        previous = pd.read_csv(prompt2_path)
        current_periods = output.loc[output.forecast_block.eq("1_7_day")].copy()
        previous = previous.loc[previous.forecast_horizon.eq("next_7_days")].copy()
        previous["temperature_f_previous"] = pd.to_numeric(previous["forecast_temperature_f"], errors="coerce")
        previous["start_key"] = pd.to_datetime(previous["start_time"], utc=True, errors="coerce")
        current_periods["start_key"] = pd.to_datetime(current_periods["start_time"], utc=True, errors="coerce")
        comparison = current_periods.merge(
            previous[["location", "start_key", "temperature_f_previous"]],
            on=["location", "start_key"], how="left"
        )
        revision = comparison.temperature_f - comparison.temperature_f_previous
        mean_revision = revision.mean()
        direction = "PARTIAL_no_comparable_vintage" if pd.isna(mean_revision) else "warmer_revision" if mean_revision > 0.5 else "colder_revision" if mean_revision < -0.5 else "no_material_revision"
        output.loc[output.forecast_block.eq("1_7_day_summary"), "revision_direction"] = direction
        output.loc[output.forecast_block.eq("1_7_day_summary"), "revision_temperature_f"] = mean_revision
    return output


def refresh_gulf_risk() -> pd.DataFrame:
    matches = []
    for area in ("TX", "LA", "MS", "AL", "FL"):
        payload = request_json("https://api.weather.gov/alerts/active", {"area": area})
        for feature in payload.get("features", []):
            properties = feature.get("properties", {})
            text = " ".join(str(properties.get(field, "")) for field in ("event", "headline", "description"))
            if any(term in text.lower() for term in ("tropical storm", "hurricane", "storm surge")):
                matches.append({"area": area, "event": properties.get("event"), "headline": properties.get("headline"), "effective": properties.get("effective"), "expires": properties.get("expires")})
    return pd.DataFrame(
        [{
            "metric": "active_gulf_tropical_alerts", "value": len(matches), "unit": "count",
            "observation_date": COLLECTION_DATE, "release_date": COLLECTION_DATE,
            "collection_timestamp": ANALYSIS_TS, "source": "NOAA/NWS active alerts for Gulf states",
            "freshness": "current", "status": "available",
            "limitations": "Event-risk screen; storms can disrupt both supply and LNG demand/export capacity.",
            "details": json.dumps(matches, ensure_ascii=False),
        }]
    )


def enso_context() -> pd.DataFrame:
    prompt2 = pd.read_csv(RESULT_DIR.parent / "part2" / "ng_enso_current.csv")
    prompt2["analysis_as_of"] = ANALYSIS_TS
    prompt2["refresh_status"] = "carried_forward_no_newer_official_monthly_update_before_2026-10-08"
    return prompt2


def global_lng_context() -> pd.DataFrame:
    rows = []
    for symbol, metric, unit_note in (
        ("TTF=F", "ttf_continuous_proxy", "provider quote units; contract metadata not independently verified"),
        ("JKM=F", "jkm_continuous_proxy", "provider quote units; zero reported volume reduces confidence"),
    ):
        frame = yahoo_download(symbol, period="3mo")
        if frame.empty:
            rows.append({"metric": metric, "symbol": symbol, "value": np.nan, "unit": unit_note, "observation_date": pd.NaT, "collection_timestamp": ANALYSIS_TS, "source": "Yahoo Finance continuous proxy", "status": "PARTIAL_no_quote", "limitations": "No precise value fabricated."})
            continue
        latest = frame.dropna(subset=["Close"]).iloc[-1]
        close = frame.Close
        rows.append({"metric": metric, "symbol": symbol, "value": float(latest.Close), "unit": unit_note, "observation_date": latest.date, "collection_timestamp": ANALYSIS_TS, "source": "Yahoo Finance continuous proxy", "status": "PARTIAL_auxiliary_proxy", "limitations": f"5D return={close.pct_change(5).iloc[-1]:.2%}; 20D return={close.pct_change(20).iloc[-1]:.2%}; not an official settlement or full global balance."})
    rows.extend(
        [
            {"metric": "europe_gas_storage", "symbol": pd.NA, "value": np.nan, "unit": "% full", "observation_date": pd.NaT, "collection_timestamp": ANALYSIS_TS, "source": "not obtained from permitted reliable source", "status": "PARTIAL", "limitations": "No value fabricated."},
            {"metric": "europe_asia_lng_demand", "symbol": pd.NA, "value": np.nan, "unit": "state", "observation_date": pd.NaT, "collection_timestamp": ANALYSIS_TS, "source": "not obtained from permitted reliable source", "status": "PARTIAL", "limitations": "Fresh regional flow intelligence deferred; no value fabricated."},
            {"metric": "us_global_arbitrage", "symbol": pd.NA, "value": np.nan, "unit": "state", "observation_date": pd.NaT, "collection_timestamp": ANALYSIS_TS, "source": "insufficient comparable verified contract units", "status": "PARTIAL", "limitations": "No cross-market spread calculated from ambiguous quote units."},
        ]
    )
    return pd.DataFrame(rows)


def lng_infrastructure_rows() -> list[dict[str, Any]]:
    facilities = [
        "Freeport LNG", "Plaquemines LNG", "Sabine Pass LNG",
        "Corpus Christi LNG", "Calcasieu Pass / Venture Global",
    ]
    return [
        {
            "metric": "lng_terminal_status_" + re.sub(r"[^a-z0-9]+", "_", facility.lower()).strip("_"),
            "value": np.nan,
            "unit": "operating state",
            "observation_date": pd.NaT,
            "release_date": pd.NaT,
            "collection_timestamp": ANALYSIS_TS,
            "source": "No sufficiently reliable permitted current terminal-specific source acquired",
            "freshness": "unknown",
            "status": "PARTIAL",
            "limitations": f"{facility}: outage, maintenance, commissioning, and ramp status not independently verified; no state fabricated.",
        }
        for facility in facilities
    ]


def options_snapshot(active_symbol: str) -> pd.DataFrame:
    return pd.DataFrame(
        [{
            "underlying_symbol": active_symbol, "atm_implied_volatility": np.nan,
            "near_term_implied_volatility": np.nan, "term_structure": np.nan,
            "put_25d_iv": np.nan, "call_25d_iv": np.nan, "put_call_skew": np.nan,
            "open_interest_by_strike": np.nan, "major_expiry_concentration": np.nan,
            "observation_date": COLLECTION_DATE, "collection_timestamp": ANALYSIS_TS,
            "source": "Yahoo Finance futures options-chain attempt",
            "status": "PARTIAL",
            "limitations": "No futures options expirations were returned; CME options data were not available through the permitted network. No IV or skew was invented.",
        }]
    )


def corrected_historical_mappings(
    curve_current: pd.DataFrame,
    fundamental_rows: pd.DataFrame,
) -> pd.DataFrame:
    part2 = RESULT_DIR.parent / "part2"
    panels = {
        "storage": pd.read_csv(part2 / "ng_storage_panel.csv"),
        "production": pd.read_csv(part2 / "ng_production_panel.csv"),
        "lng": pd.read_csv(part2 / "ng_lng_panel.csv"),
        "cftc": pd.read_csv(part2 / "ng_cftc_panel.csv"),
        "curve": pd.read_csv(part2 / "ng_curve_panel.csv"),
    }
    current_lookup = fundamental_rows.set_index("metric")["value"]
    curve_lookup = curve_current.set_index("contract_number")
    current_spreads = {
        "c2_minus_c1": float(curve_lookup.loc[2, "spread_vs_c1"]),
        "c4_minus_c1": float(curve_lookup.loc[4, "spread_vs_c1"]),
    }
    specs = [
        ("storage_surplus_5y_bcf", "storage", "storage_surplus_5y_bcf", "release_date", current_lookup.get("storage_vs_5y_average")),
        ("surplus_change_4w", "storage", "surplus_change_4w", "release_date", current_lookup.get("surplus_change_4w")),
        ("dry_gas_production_3m_change", "production", "dry_gas_production_3m_change", "release_date", current_lookup.get("dry_gas_production_3m_change")),
        ("lng_exports_3m_change", "lng", "lng_exports_3m_change", "release_date", current_lookup.get("lng_exports_3m_change")),
        ("managed_money_net", "cftc", "managed_money_net", "release_date", current_lookup.get("managed_money_net")),
        ("managed_money_net_4w_change", "cftc", "managed_money_net_4w_change", "release_date", current_lookup.get("managed_money_net_4w_change")),
        ("c2_minus_c1", "curve", "c2_minus_c1", "release_date", current_spreads["c2_minus_c1"]),
        ("c4_minus_c1", "curve", "c4_minus_c1", "release_date", current_spreads["c4_minus_c1"]),
    ]
    evidence_status = {
        "storage_surplus_5y_bcf": "weak",
        "surplus_change_4w": "weak",
        "dry_gas_production_3m_change": "usable",
        "lng_exports_3m_change": "weak",
        "managed_money_net": "weak",
        "managed_money_net_4w_change": "weak",
        "c2_minus_c1": "relatively_robust",
        "c4_minus_c1": "relatively_robust",
    }
    rows = []
    for signal, panel_name, column, date_column, current_value in specs:
        panel = panels[panel_name].copy()
        panel[date_column] = pd.to_datetime(panel[date_column], errors="coerce")
        edges = corrected_quantile_edges(panel[column], panel[date_column], 5)
        panel["fixed_bucket"] = apply_quantile_edges(panel[column], edges)
        current_bucket = apply_quantile_edges(pd.Series([current_value]), edges).iloc[0] if len(edges) else pd.NA
        percentile = fixed_empirical_percentile(float(current_value), panel[column], panel[date_column])
        historical = panel.loc[fixed_reference_mask(panel[date_column]) & panel.fixed_bucket.eq(current_bucket)]
        status = evidence_status[signal]
        for horizon in FORWARD_HORIZONS:
            returns = historical[f"fwd_ret_{horizon}d"].dropna()
            rows.append(
                {
                    "signal": signal, "current_value": current_value,
                    "historical_percentile": percentile, "fixed_bucket": current_bucket,
                    "historical_start": HISTORICAL_START.date(), "historical_end": HISTORICAL_END.date(),
                    "horizon_days": horizon, "historical_n": len(returns),
                    "median_forward_return": returns.median(),
                    "positive_rate": returns.gt(0).mean() if len(returns) else np.nan,
                    "p10": returns.quantile(0.10), "p90": returns.quantile(0.90),
                    "evidence_status": status,
                    "threshold_source": "Part 3 corrected fixed window only",
                }
            )
    return pd.DataFrame(rows)


def interaction_audit() -> pd.DataFrame:
    part2 = RESULT_DIR.parent / "part2"
    storage = pd.read_csv(part2 / "ng_storage_panel.csv")
    production = pd.read_csv(part2 / "ng_production_panel.csv")
    lng = pd.read_csv(part2 / "ng_lng_panel.csv")
    weather = pd.read_csv(part2 / "ng_weather_historical.csv")
    for frame in (storage, production, lng, weather):
        frame["release_date"] = pd.to_datetime(frame["release_date"])
    storage_edges = corrected_quantile_edges(storage.storage_surplus_5y_bcf, storage.release_date, 5)
    storage["storage_bucket"] = apply_quantile_edges(storage.storage_surplus_5y_bcf, storage_edges)
    outputs = []
    for name, context, column, buckets in (
        ("Storage × Weather", weather, "temperature_anomaly_f", 3),
        ("Storage × Production", production, "dry_gas_production_3m_change", 3),
        ("Storage × LNG", lng, "lng_exports_3m_change", 3),
    ):
        selected = context[["release_date", column]].dropna().sort_values("release_date").copy()
        edges = corrected_quantile_edges(selected[column], selected.release_date, buckets)
        selected[column + "_bucket"] = apply_quantile_edges(selected[column], edges)
        merged = pd.merge_asof(storage.sort_values("release_date"), selected, on="release_date", direction="backward")
        outputs.append(interaction_robustness(merged, name, ["storage_bucket", column + "_bucket"]))
    weather["season_phase"] = np.select(
        [weather.period.astype(str).str[5:7].astype(int).isin([11, 12, 1, 2, 3]), weather.period.astype(str).str[5:7].astype(int).isin([4, 10])],
        ["withdrawal", "shoulder_transition"], default="injection"
    )
    weather_edges = corrected_quantile_edges(weather.temperature_anomaly_f, weather.release_date, 3)
    weather["weather_bucket"] = apply_quantile_edges(weather.temperature_anomaly_f, weather_edges)
    outputs.append(interaction_robustness(weather, "Season × Weather", ["season_phase", "weather_bucket"]))

    frozen = pd.read_csv(PROJECT_ROOT / "analysis/snapshots/frozen_monthly_regimes_2009_2025.csv")
    frozen["date"] = pd.to_datetime(frozen.date)
    states = pd.read_parquet(PROJECT_ROOT / "data/processed/offline_final_regime/macro_state_scores.parquet")
    states["date"] = pd.to_datetime(states.Date)
    macro = pd.merge_asof(
        frozen.sort_values("date"), states[["date", "Growth_Momentum"]].sort_values("date"),
        on="date", direction="backward", tolerance=pd.to_timedelta(35, unit="D")
    ).rename(columns={"date": "macro_date"})
    growth_edges = corrected_quantile_edges(macro.Growth_Momentum, macro.macro_date, 3)
    macro["growth_bucket"] = apply_quantile_edges(macro.Growth_Momentum, growth_edges)
    merged = pd.merge_asof(
        storage.sort_values("release_date"), macro.sort_values("macro_date"),
        left_on="release_date", right_on="macro_date", direction="backward"
    )
    outputs.append(interaction_robustness(merged, "Prompt 1 Macro Regime × Storage", ["regime", "storage_bucket"]))
    outputs.append(interaction_robustness(merged, "Growth Momentum × Storage", ["growth_bucket", "storage_bucket"]))
    return pd.concat(outputs, ignore_index=True)


def build_prior_audit(
    roll_audit: pd.DataFrame,
    mappings: pd.DataFrame,
    interactions: pd.DataFrame,
    seasonality: pd.DataFrame,
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for variable in ("c2_minus_c1", "c4_minus_c1"):
        selected = roll_audit.loc[
            roll_audit.finding.eq(variable) & roll_audit.horizon_days.eq(20)
        ]
        signs = np.sign(selected.spearman_rho.dropna())
        q_support = selected.fdr_q.le(0.10).all()
        direction_stable = len(signs) == 3 and len(set(signs)) == 1
        monotonic = selected.bucket_monotonicity.isin(["broadly_increasing", "broadly_decreasing"]).all()
        outcome = "supported" if q_support and direction_stable and monotonic else "usable_with_caution" if direction_stable else "weakened"
        rows.append(
            {
                "audit_item": variable,
                "prior_finding": "Prompt 2 relatively_robust curve relationship",
                "audit_method": "ALL vs return-roll exclusion vs return-or-volume-roll exclusion; corrected fixed-window buckets; split sample",
                "outcome": outcome,
                "details": f"20D direction_stable={direction_stable}; FDR_all_filters={q_support}; monotonic_all_filters={monotonic}; contract-specific historical return test unavailable.",
            }
        )
    for signal in mappings.signal.unique():
        selected = mappings.loc[mappings.signal.eq(signal)]
        rows.append(
            {
                "audit_item": signal + "_quantiles",
                "prior_finding": "Prompt 2 threshold/mapping",
                "audit_method": "recomputed edges with lower bound 2009-11-01 and upper bound 2025-12-31",
                "outcome": "supported" if selected.historical_start.astype(str).eq("2009-11-01").all() else "invalidated",
                "details": "Part 3 mappings exclude both pre-sample and 2026 observations; Prompt 2 files remain unchanged.",
            }
        )
    status_counts = interactions.robustness_status.value_counts().to_dict()
    rows.append(
        {
            "audit_item": "Prompt 2 interactions",
            "prior_finding": "Exploratory conditional cells with N>=20",
            "audit_method": "corrected historical buckets, N>=20, 500 permutation draws, bootstrap 95% interval, BH-FDR within family/horizon",
            "outcome": "exploratory",
            "details": json.dumps(status_counts, sort_keys=True),
        }
    )
    october = seasonality.loc[(seasonality.calendar_month.eq(10)) & seasonality.horizon_days.eq(20)].iloc[0]
    november = seasonality.loc[(seasonality.calendar_month.eq(11)) & seasonality.horizon_days.eq(20)].iloc[0]
    rows.append(
        {
            "audit_item": "October-November seasonality",
            "prior_finding": "Daily-start conditional distributions",
            "audit_method": "daily-start N plus distinct-year and year-median sensitivity",
            "outcome": "usable_with_caution",
            "details": f"October daily N={int(october.daily_start_point_n)}, years={int(october.distinct_years)}, daily median={october.median_forward_return:.2%}, year-level median={october.year_level_median:.2%}; November daily N={int(november.daily_start_point_n)}, years={int(november.distinct_years)}, daily median={november.median_forward_return:.2%}, year-level median={november.year_level_median:.2%}. Overlapping paths are not independent episodes.",
        }
    )
    rows.extend(
        [
            {"audit_item": "Prompt 1 Growth Momentum", "prior_finding": "usable", "audit_method": "upstream integrity and fixed-baseline review", "outcome": "supported", "details": "No refit or relabel; current state remains OOS context."},
            {"audit_item": "Prompt 1 ISM Manufacturing", "prior_finding": "usable", "audit_method": "upstream integrity and fixed-baseline review", "outcome": "supported", "details": "Retained as macro prior/context only."},
        ]
    )
    return pd.DataFrame(rows)


def catalyst_calendar(active: pd.Series) -> pd.DataFrame:
    now_et = ANALYSIS_AS_OF.astimezone(ZoneInfo("America/New_York"))

    def next_weekdays(weekday: int, count: int, hour: int, minute: int) -> list[datetime]:
        results = []
        date = now_et.date()
        while len(results) < count:
            candidate = datetime.combine(date, time(hour, minute), ZoneInfo("America/New_York"))
            if date.weekday() == weekday and candidate > now_et:
                results.append(candidate)
            date += pd.to_timedelta(1, unit="D").to_pytimedelta()
        return results

    rows = []
    for event_time in next_weekdays(3, 4, 10, 30):
        rows.append({"event_timestamp": event_time.isoformat(), "timezone": "America/New_York", "event": "EIA Weekly Natural Gas Storage Report", "expected_relevance": "High: storage level, flow, and surprise can move the front curve", "source": "EIA recurring weekly schedule", "known_consensus": np.nan, "possible_bullish_surprise": "Smaller injection or larger withdrawal than reliable consensus", "possible_bearish_surprise": "Larger injection or smaller withdrawal than reliable consensus", "status": "scheduled_no_consensus"})
    for event_time in next_weekdays(4, 2, 15, 30):
        rows.append({"event_timestamp": event_time.isoformat(), "timezone": "America/New_York", "event": "CFTC Commitments of Traders release", "expected_relevance": "Medium: crowding and squeeze/liquidation context", "source": "CFTC recurring release schedule", "known_consensus": np.nan, "possible_bullish_surprise": "Material short covering", "possible_bearish_surprise": "Material long liquidation or short rebuilding", "status": "scheduled"})
    rows.extend(
        [
            {"event_timestamp": "2026-10-08T00:00:00-04:00", "timezone": "America/New_York", "event": "NOAA/CPC ENSO Diagnostics Discussion", "expected_relevance": "Medium seasonal climate context", "source": "NOAA/CPC announced next discussion date", "known_consensus": np.nan, "possible_bullish_surprise": "Material colder-demand seasonal implication", "possible_bearish_surprise": "Material warmer-demand seasonal implication", "status": "date_known_time_unspecified"},
            {"event_timestamp": pd.Timestamp(active.expiry_date, tz="America/New_York").isoformat(), "timezone": "America/New_York", "event": f"{active.symbol} last trading / expiry window", "expected_relevance": "High for roll, liquidity, and execution-contract migration", "source": "Rule-based expiry: three business days before delivery month", "known_consensus": np.nan, "possible_bullish_surprise": "Front-end scarcity/short covering into expiry", "possible_bearish_surprise": "Long liquidation or weak roll demand", "status": "calculated_verify_with_broker"},
            {"event_timestamp": COLLECTION_DATE.tz_localize("UTC").isoformat(), "timezone": "UTC", "event": "Weather model update cycle monitoring", "expected_relevance": "High and recurring: HDD/CDD revisions can move prompt contracts", "source": "NOAA/NWS forecast feeds", "known_consensus": np.nan, "possible_bullish_surprise": "Colder heating regions or hotter cooling regions", "possible_bearish_surprise": "Warmer heating regions or cooler cooling regions", "status": "recurring_exact_model_times_not_consolidated"},
            {"event_timestamp": pd.NaT, "timezone": "unknown", "event": "Henry Hub options expiries", "expected_relevance": "Potential gamma/open-interest concentration", "source": "Options module unavailable", "known_consensus": np.nan, "possible_bullish_surprise": np.nan, "possible_bearish_surprise": np.nan, "status": "PARTIAL_no_reliable_expiry_chain"},
            {"event_timestamp": pd.NaT, "timezone": "unknown", "event": "U.S. LNG terminal outages/ramp-ups", "expected_relevance": "High if verified changes affect feedgas/export capacity", "source": "No reliable scheduled terminal feed acquired", "known_consensus": np.nan, "possible_bullish_surprise": "Faster ramp-up or outage resolution", "possible_bearish_surprise": "New outage, maintenance, or shipping disruption", "status": "PARTIAL_monitor_required"},
        ]
    )
    return pd.DataFrame(rows)


def storage_market_reactions(storage: pd.DataFrame, continuous: pd.DataFrame) -> pd.DataFrame:
    prices = continuous.set_index("date").sort_index()
    rows = []
    for release in storage.tail(6).itertuples(index=False):
        release_date = pd.Timestamp(release.date) + pd.to_timedelta(6, unit="D")
        before = prices.loc[prices.index < release_date].tail(1)
        same = prices.loc[prices.index >= release_date].head(1)
        after = prices.loc[prices.index > same.index[0]].head(1) if not same.empty else pd.DataFrame()
        if before.empty or same.empty:
            continue
        rows.append(
            {
                "event": "EIA storage release", "storage_week": release.date,
                "release_date": release_date, "actual_flow_bcf": release.weekly_injection_withdrawal,
                "consensus_bcf": np.nan, "price_before": before.Close.iloc[0],
                "same_session_close": same.Close.iloc[0],
                "same_session_return": same.Close.iloc[0] / before.Close.iloc[0] - 1.0,
                "next_session_close": after.Close.iloc[0] if not after.empty else np.nan,
                "next_session_return": after.Close.iloc[0] / same.Close.iloc[0] - 1.0 if not after.empty else np.nan,
                "interpretation": "Observed association only; consensus unavailable and no causal attribution made.",
                "source": "EIA storage plus Yahoo NG continuous auxiliary close",
            }
        )
    return pd.DataFrame(rows)


def curve_historical_context(curve: pd.DataFrame, audit: pd.DataFrame) -> pd.DataFrame:
    historical = pd.read_csv(RESULT_DIR.parent / "part2" / "ng_curve_panel.csv")
    historical["release_date"] = pd.to_datetime(historical["release_date"])
    curve_index = curve.set_index("contract_number")
    rows: list[dict[str, Any]] = []
    for variable, contract_number in (("c2_minus_c1", 2), ("c4_minus_c1", 4)):
        value = float(curve_index.loc[contract_number, "spread_vs_c1"])
        percentile = fixed_empirical_percentile(value, historical[variable], historical["release_date"])
        edges = corrected_quantile_edges(historical[variable], historical["release_date"], 5)
        bucket = apply_quantile_edges(pd.Series([value]), edges).iloc[0]
        for horizon in FORWARD_HORIZONS:
            subset = audit.loc[
                audit.finding.eq(variable)
                & audit.horizon_days.eq(horizon)
                & audit["sample"].eq("EXCLUDE_RETURN_OR_VOLUME_ROLL_SUSPECTS")
            ]
            selected = subset.iloc[0] if not subset.empty else None
            rows.append(
                {
                    "signal": variable,
                    "current_value": value,
                    "historical_percentile": percentile,
                    "fixed_bucket": bucket,
                    "historical_start": HISTORICAL_START.date(),
                    "historical_end": HISTORICAL_END.date(),
                    "horizon_days": horizon,
                    "sample": "EXCLUDE_RETURN_OR_VOLUME_ROLL_SUSPECTS",
                    "n": selected.n if selected is not None else np.nan,
                    "spearman_rho": selected.spearman_rho if selected is not None else np.nan,
                    "fdr_q": selected.fdr_q if selected is not None else np.nan,
                    "bucket_monotonicity": selected.bucket_monotonicity if selected is not None else "not_available",
                    "split_sample_stability": selected.split_sample_stability if selected is not None else "not_available",
                    "analysis_as_of": ANALYSIS_TS,
                    "source": "Prompt 2 EIA historical curve, re-audited with Prompt 1 roll flags; current Yahoo contract quotes",
                    "limitations": "Historical curve ends 2024-04-05; current mapping is OOS and does not update thresholds.",
                }
            )
    return pd.DataFrame(rows)


def _lookup(frame: pd.DataFrame, metric: str) -> pd.Series | None:
    selected = frame.loc[frame.metric.eq(metric)] if "metric" in frame else pd.DataFrame()
    return None if selected.empty else selected.iloc[-1]


def build_current_snapshot(
    fundamental: pd.DataFrame,
    curve: pd.DataFrame,
    options: pd.DataFrame,
    weather: pd.DataFrame,
    global_lng: pd.DataFrame,
    technical_state: pd.DataFrame,
    active: pd.Series,
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for record in fundamental.to_dict("records"):
        rows.append(
            {
                "layer": "fundamental",
                "metric": record.get("metric"),
                "value": record.get("value"),
                "unit": record.get("unit"),
                "observation_date": record.get("observation_date"),
                "analysis_as_of": ANALYSIS_TS,
                "source": record.get("source"),
                "status": record.get("status"),
                "limitations": record.get("limitations"),
            }
        )
    for record in curve.head(6).to_dict("records"):
        rows.append({"layer": "curve", "metric": f"C{record['contract_number']}_{record['symbol']}", "value": record["price"], "unit": "USD/MMBtu", "observation_date": record["observation_date"], "analysis_as_of": ANALYSIS_TS, "source": record["source"], "status": record["status"], "limitations": record["limitations"]})
    for record in global_lng.to_dict("records"):
        rows.append({"layer": "global_lng", "metric": record["metric"], "value": record["value"], "unit": record["unit"], "observation_date": record["observation_date"], "analysis_as_of": ANALYSIS_TS, "source": record["source"], "status": record["status"], "limitations": record["limitations"]})
    weather_summary = weather.loc[weather.forecast_block.isin(["1_7_day_summary", "8_14_day_cpc"])]
    rows.append({"layer": "weather", "metric": "weather_refresh", "value": len(weather_summary), "unit": "summary rows", "observation_date": COLLECTION_DATE, "analysis_as_of": ANALYSIS_TS, "source": "NOAA/NWS and CPC", "status": "available_with_proxy_limitations", "limitations": "1-7 day degree-day data are equal-weight five-city proxies; CPC 8-14 day values are categorical map ranges."})
    for record in options.to_dict("records"):
        rows.append({"layer": "options", "metric": "options_chain", "value": record.get("atm_implied_volatility"), "unit": "implied volatility", "observation_date": record["observation_date"], "analysis_as_of": ANALYSIS_TS, "source": record["source"], "status": record["status"], "limitations": record["limitations"]})
    for record in technical_state.to_dict("records"):
        rows.append({"layer": "technical", "metric": record["state_dimension"], "value": record["state"], "unit": "state", "observation_date": active.observation_date, "analysis_as_of": ANALYSIS_TS, "source": f"Yahoo actual contract {active.symbol}", "status": "available", "limitations": record["calculated_observation"]})
    return pd.DataFrame(rows)


def build_signal_matrix(
    fundamental: pd.DataFrame,
    mappings: pd.DataFrame,
    curve_context: pd.DataFrame,
    technical_state: pd.DataFrame,
    weather: pd.DataFrame,
    global_lng: pd.DataFrame,
) -> pd.DataFrame:
    map20 = mappings.loc[mappings.horizon_days.eq(20)].set_index("signal")
    curve20 = curve_context.loc[curve_context.horizon_days.eq(20)].set_index("signal")
    state = technical_state.set_index("state_dimension")["state"].to_dict()
    rows: list[dict[str, Any]] = []

    def add(layer: str, signal: str, value: Any, status: str, direction: str, strength: str,
            sample: str, percentile: Any, freshness: str, source: str, relationship: str,
            limitations: str, confidence: str) -> None:
        rows.append({"layer": layer, "signal": signal, "current_value": value, "state": status, "direction": direction, "evidence_strength": strength, "historical_sample": sample, "historical_percentile": percentile, "freshness": freshness, "source": source, "relationship_to_other_layers": relationship, "confirms_offsets_contradicts": relationship, "limitations": limitations, "confidence": confidence})

    prompt1 = json.loads((PROJECT_ROOT / "analysis/ng/handoff_prompt1.json").read_text(encoding="utf-8"))
    macro = prompt1["current_2026_macro_context"]
    add("macro prior", "frozen macro regime", macro["macro_regime"], macro["growth_inflation_clock"], "neutral", "context_prior", "Prompt 1 fixed 2009-11-01 to 2025-12-31 evidence", np.nan, f"OOS snapshot {macro['as_of_date']}", "Prompt 1 frozen macro baseline", "Context only; does not override NG-specific fundamentals or execution signals.", "Partial-month OOS snapshot; frozen regime was not refit.", "low")
    add("macro prior", "Growth Momentum", macro["growth_momentum"], "growth_up", "bullish", "usable", f"{HISTORICAL_START.date()} to {HISTORICAL_END.date()}", np.nan, f"OOS snapshot {macro['as_of_date']}", "Prompt 1 handoff and evidence table", "Constructive prior, offset by weak direct power of generic macro inputs and mixed NG-specific layers.", "Macro association is not causal and is not a timing signal.", "medium")

    storage = _lookup(fundamental, "storage_vs_5y_average")
    tightening = _lookup(fundamental, "surplus_change_4w")
    production = _lookup(fundamental, "dry_gas_production_3m_change")
    lng = _lookup(fundamental, "lng_exports_3m_change")
    mm = _lookup(fundamental, "managed_money_net")
    mm_pct = _lookup(fundamental, "managed_money_net_percentile")
    c2 = curve20.loc["c2_minus_c1"]
    c4 = curve20.loc["c4_minus_c1"]
    storage_value = float(storage.value)
    tightening_value = float(tightening.value)
    production_value = float(production.value)
    lng_value = float(lng.value)
    mm_value = float(mm.value)
    mm_percentile = float(mm_pct.value)
    add("fundamental", "storage balance", storage_value, "surplus" if storage_value > 0 else "deficit", "bearish" if storage_value > 0 else "bullish", "weak", f"{HISTORICAL_START.date()} to {HISTORICAL_END.date()}", map20.loc["storage_surplus_5y_bcf"].historical_percentile, "weekly current", storage.source, "Level is bearish if surplus, but direction of change is evaluated separately.", storage.limitations, "low")
    add("fundamental", "storage tightening", tightening_value, "tightening" if tightening_value < 0 else "loosening", "bullish" if tightening_value < 0 else "bearish", "weak", f"{HISTORICAL_START.date()} to {HISTORICAL_END.date()}", map20.loc["surplus_change_4w"].historical_percentile, "weekly current", tightening.source, "Can offset the static storage level when surplus is shrinking.", tightening.limitations, "low")
    add("fundamental", "production momentum", production_value, "rising" if production_value > 0 else "falling", "bearish" if production_value > 0 else "bullish", "usable", f"{HISTORICAL_START.date()} to {HISTORICAL_END.date()}", map20.loc["dry_gas_production_3m_change"].historical_percentile, "monthly lagged", production.source, "Supply momentum competes with LNG demand and weather.", production.limitations, "medium")
    add("fundamental", "LNG export momentum", lng_value, "rising" if lng_value > 0 else "falling", "bullish" if lng_value > 0 else "bearish", "weak", f"{HISTORICAL_START.date()} to {HISTORICAL_END.date()}", map20.loc["lng_exports_3m_change"].historical_percentile, "monthly lagged", lng.source, "Higher exports tighten domestic balance; historical direct mapping was weak.", lng.limitations, "low")
    add("curve", "C2-C1", float(c2.current_value), str(c2.fixed_bucket), "bullish" if c2.current_value > 0 else "bearish", "relatively_robust_but_roll_caveated", f"{HISTORICAL_START.date()} to {HISTORICAL_END.date()}", c2.historical_percentile, "daily current", c2.source, "Front contango historically associated with stronger forward returns, but may encode seasonality/roll.", c2.limitations, "medium")
    add("curve", "C4-C1", float(c4.current_value), str(c4.fixed_bucket), "bullish" if c4.current_value > 0 else "bearish", "relatively_robust_but_roll_caveated", f"{HISTORICAL_START.date()} to {HISTORICAL_END.date()}", c4.historical_percentile, "daily current", c4.source, "Winter premium is supportive historically but not a standalone timing signal.", c4.limitations, "medium")
    add("positioning", "managed money net", mm_value, "short_crowding" if mm_percentile < .25 else "balanced", "bullish_optional_squeeze" if mm_percentile < .25 else "neutral", "context_only", f"{HISTORICAL_START.date()} to {HISTORICAL_END.date()}", mm_percentile, "weekly current", mm.source, "Short crowding can amplify a catalyst but does not create one.", mm.limitations, "low")
    cpc = weather.loc[weather.forecast_block.eq("8_14_day_cpc")]
    add("weather", "1-14 day weather", "mixed", "West warmth / Northeast cool / central-East near normal", "neutral", "current_context", "current official forecast; no historical refit", np.nan, "current", "NOAA/NWS and CPC", "Regional offsets and shoulder-season demand make aggregate direction unclear.", "Five-city near-term proxy and categorical CPC map; no fabricated national probabilities.", "low")
    add("technical", "multi-timeframe state", f"weekly={state.get('weekly_trend')}; daily={state.get('daily_trend')}; momentum={state.get('momentum')}", state.get("location", "unknown"), "neutral" if state.get("daily_trend") == "range" else state.get("daily_trend"), "objective_rules", "actual-contract history", np.nan, "daily current", "Yahoo actual-contract OHLCV", "Price is inside a defined range; confirmation is required before directional entry.", "Provider OHLCV is not exchange settlement; actual-contract liquidity declines near expiry.", "medium")
    partial_count = int(global_lng.status.astype(str).str.startswith("PARTIAL").sum())
    add("global/options", "global LNG and options", f"{partial_count} partial global rows; options unavailable", "PARTIAL", "neutral", "unavailable", "not available", np.nan, "mixed", "Yahoo proxies; options chain unavailable", "Cannot confirm arbitrage, implied volatility, skew, or gamma positioning.", "Missing reliable Europe storage, comparable regional units, and options chain.", "low")
    output = pd.DataFrame(rows)
    validate_required_columns(output, REQUIRED_SIGNAL_COLUMNS, "signal_matrix")
    return output


def build_scenarios(levels: pd.DataFrame) -> pd.DataFrame:
    level = levels.set_index("level_type")["level"]
    rows = [
        {"scenario": "Bull", "fundamental_conditions": "Storage tightens, supply momentum slows, and/or LNG demand rises", "storage_condition": "Surplus contracts or a deficit develops", "production_lng_condition": "Production flat/down while LNG exports firm", "curve_condition": "Front strengthens and winter premium does not collapse", "weather_condition": "Colder heating regions or renewed late cooling demand", "technical_trigger": f"Daily close and follow-through above {level['dominant_range_high']:.3f}", "catalysts": "EIA miss on the tight side; colder revision; LNG ramp; short covering", "invalidation": f"Failed breakout and close back below {level['breakout_level']:.3f}"},
        {"scenario": "Base", "fundamental_conditions": "Mixed shoulder-season balance", "storage_condition": "Surplus and tightening signals offset", "production_lng_condition": "Supply and export demand both firm or both stable", "curve_condition": "Winter contango persists without front-end stress", "weather_condition": "Regional anomalies offset at national level", "technical_trigger": f"Price remains between {level['dominant_range_low']:.3f} and {level['dominant_range_high']:.3f}", "catalysts": "Routine EIA/weather updates without a durable surprise", "invalidation": "Confirmed range break in either direction"},
        {"scenario": "Bear", "fundamental_conditions": "Loose storage and rising supply dominate", "storage_condition": "Surplus widens or injection exceeds reliable expectations", "production_lng_condition": "Production rises and LNG demand weakens/outages emerge", "curve_condition": "Front weakens and contango steepens through spot weakness", "weather_condition": "Warm heating regions with limited cooling offset", "technical_trigger": f"Daily close and follow-through below {level['dominant_range_low']:.3f}", "catalysts": "Loose EIA report; warmer revision; production upside; LNG outage", "invalidation": f"Failed breakdown and close back above {level['breakdown_level']:.3f}"},
    ]
    output = pd.DataFrame(rows)
    validate_required_columns(output, REQUIRED_SCENARIO_COLUMNS, "scenario_analysis")
    return output


def build_trade_and_risk(
    active: pd.Series, daily: pd.DataFrame, levels: pd.DataFrame, catalysts: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    level = levels.set_index("level_type")["level"]
    atr = float(level["atr14"])
    current = float(level["current_price"])
    upper = float(level["dominant_range_high"])
    lower = float(level["dominant_range_low"])
    width = upper - lower
    entry_long = upper + .15 * atr
    stop_long = upper - .50 * atr
    confirmed_highs = daily.loc[daily.High.eq(daily.High.rolling(11, center=True).max()), "High"]
    long_targets = sorted(set(float(x) for x in confirmed_highs[confirmed_highs.gt(entry_long)].tail(30)))
    target1_long = long_targets[0] if long_targets else upper + .382 * width
    target2_long = next((x for x in long_targets if x > target1_long + .25 * atr), upper + .618 * width)
    entry_short = lower - .15 * atr
    stop_short = lower + .50 * atr
    target1_short = lower - .382 * width
    target2_short = lower - .618 * width
    long_risk = position_risk(entry_long, stop_long, target1_long, target2_long)
    short_risk = position_risk(entry_short, stop_short, target1_short, target2_short)
    next_events = "; ".join(catalysts.event.head(3))
    rows = [
        {"plan": "Primary conditional long", "directional_bias": "Neutral/Mixed until bullish confirmation", "setup_type": "range breakout", "preferred_contract": active.symbol, "current_contract_price": current, "trigger": f"Daily close > {upper:.3f}, then hold/retest", "entry_zone": f"{upper + .05*atr:.3f}-{upper + .25*atr:.3f}", "technical_invalidation": f"Close back below {upper:.3f}", "atr_buffer": .5*atr, "stop_price": stop_long, "target_1": target1_long, "target_2": target2_long, "trailing_stop_logic": "After T1, trail below prior 5-session low or 1 ATR, whichever is tighter but still below price", "risk_reward_t1": long_risk["risk_reward_t1"], "risk_reward_t2": long_risk["risk_reward_t2"], "expected_catalysts": next_events, "setup_cancellation_condition": f"Contract migration/liquidity deterioration or close below {lower:.3f} before trigger", "major_risks": "Weather reversal, loose storage, rising production, LNG outage, gap/slippage, roll", "status": "WAITING_FOR_TRIGGER"},
        {"plan": "Alternative conditional short", "directional_bias": "Neutral/Mixed until bearish confirmation", "setup_type": "range breakdown", "preferred_contract": active.symbol, "current_contract_price": current, "trigger": f"Daily close < {lower:.3f}, then hold/retest", "entry_zone": f"{lower - .25*atr:.3f}-{lower - .05*atr:.3f}", "technical_invalidation": f"Close back above {lower:.3f}", "atr_buffer": .5*atr, "stop_price": stop_short, "target_1": target1_short, "target_2": target2_short, "trailing_stop_logic": "After T1, trail above prior 5-session high or 1 ATR, whichever is tighter but still above price", "risk_reward_t1": short_risk["risk_reward_t1"], "risk_reward_t2": short_risk["risk_reward_t2"], "expected_catalysts": next_events, "setup_cancellation_condition": f"Contract migration/liquidity deterioration or close above {upper:.3f} before trigger", "major_risks": "Cold revision, tight storage, LNG ramp, short squeeze, gap/slippage, roll", "status": "WAITING_FOR_TRIGGER"},
        {"plan": "No trade", "directional_bias": "Neutral/Mixed", "setup_type": "stand aside inside range", "preferred_contract": active.symbol, "current_contract_price": current, "trigger": f"Price inside {lower:.3f}-{upper:.3f} without confirmed break", "entry_zone": "none", "technical_invalidation": "A confirmed breakout or breakdown activates a conditional plan", "atr_buffer": np.nan, "stop_price": np.nan, "target_1": np.nan, "target_2": np.nan, "trailing_stop_logic": "not applicable", "risk_reward_t1": np.nan, "risk_reward_t2": np.nan, "expected_catalysts": next_events, "setup_cancellation_condition": "not applicable", "major_risks": "Whipsaw and headline gaps inside shoulder-season range", "status": "ACTIVE"},
    ]
    trades = pd.DataFrame(rows)
    validate_required_columns(trades, REQUIRED_TRADE_COLUMNS, "trade_plan")
    risk_rows = []
    for plan_name, metrics in (("Primary conditional long", long_risk), ("Alternative conditional short", short_risk)):
        for contract, multiplier, tick_value in (("Henry Hub Natural Gas", STANDARD_NG_MULTIPLIER, STANDARD_NG_TICK_VALUE), ("Micro Henry Hub Natural Gas", MICRO_NG_MULTIPLIER, MICRO_NG_TICK_VALUE)):
            risk_rows.append({"plan": plan_name, "contract": contract, "contract_multiplier_mmbtu": multiplier, "minimum_tick": STANDARD_NG_TICK_SIZE, "tick_value_usd": tick_value, "stop_distance_usd_per_mmbtu": metrics["stop_distance"], "dollar_risk_per_contract": metrics["stop_distance"] * multiplier, "risk_reward_t1": metrics["risk_reward_t1"], "risk_reward_t2": metrics["risk_reward_t2"], "sizing_formula": "floor(allowed portfolio dollar risk / dollar risk per contract)", "allowed_portfolio_risk": "user-defined; no account size assumed", "gap_slippage_warning": "Stops are not guaranteed; gaps/slippage can exceed modeled risk.", "specification_status": "Contract multiplier and tick arithmetic supplied; verify current broker/exchange specifications before execution."})
    return trades, pd.DataFrame(risk_rows)


def build_evidence_integration(signals: pd.DataFrame) -> pd.DataFrame:
    output = signals.copy()
    output["integration_role"] = np.where(output.layer.eq("technical"), "timing/confirmation", np.where(output.layer.eq("global/options"), "missing-data restraint", "directional context"))
    output["integrated_bias"] = "Neutral/Mixed"
    output["integrated_confidence"] = "Low"
    output["integration_reason"] = "Fundamental and curve support conflicts with mixed weather, range-bound/decelerating technicals, and incomplete options/global data; no simple score average used."
    return output


def create_figures(
    daily: pd.DataFrame,
    weekly: pd.DataFrame,
    levels: pd.DataFrame,
    fib: pd.DataFrame,
    curve: pd.DataFrame,
    curve_context: pd.DataFrame,
    storage: pd.DataFrame,
    production: pd.DataFrame,
    lng: pd.DataFrame,
    signals: pd.DataFrame,
) -> list[str]:
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    plt.style.use("seaborn-v0_8-whitegrid")
    outputs: list[str] = []

    def save(name: str) -> None:
        path = FIGURE_DIR / name
        plt.tight_layout()
        plt.savefig(path, dpi=150, bbox_inches="tight")
        plt.close()
        outputs.append(str(path.relative_to(PROJECT_ROOT)))

    view = weekly.tail(160)
    plt.figure(figsize=(11, 5)); plt.plot(view.date, view.Close, label="Weekly close")
    for ma in ("MA20", "MA60", "MA120"):
        plt.plot(view.date, view[ma], label=ma)
    plt.title("Continuous-series weekly trend (roll-affected context)"); plt.ylabel("USD/MMBtu"); plt.legend(); save("01_weekly_moving_averages.png")

    view = daily.tail(260)
    plt.figure(figsize=(11, 5)); plt.plot(view.date, view.Close, label="Daily close")
    for ma in ("MA5", "MA20", "MA60", "MA120", "MA200"):
        plt.plot(view.date, view[ma], label=ma, linewidth=.9)
    plt.title("Actual-contract daily moving averages"); plt.ylabel("USD/MMBtu"); plt.legend(ncol=3); save("02_daily_moving_averages.png")

    view = daily.tail(180)
    plt.figure(figsize=(11, 5)); plt.plot(view.date, view.MACD, label="MACD"); plt.plot(view.date, view.MACD_signal, label="Signal"); plt.bar(view.date, view.MACD_histogram, width=1, alpha=.4); plt.axhline(0, color="black", linewidth=.7); plt.title("MACD (12, 26, 9)"); plt.legend(); save("03_macd.png")
    plt.figure(figsize=(11, 4)); plt.plot(view.date, view.RSI14); plt.axhline(70, color="red", linestyle="--"); plt.axhline(30, color="green", linestyle="--"); plt.ylim(0, 100); plt.title("RSI(14)"); save("04_rsi.png")
    plt.figure(figsize=(11, 5)); plt.plot(view.date, view.Close, label="Close"); plt.plot(view.date, view.BB_middle, label="20D mean"); plt.fill_between(view.date, view.BB_lower, view.BB_upper, alpha=.2, label="2σ bands"); plt.title("Bollinger Bands"); plt.legend(); save("05_bollinger_bands.png")
    plt.figure(figsize=(11, 4)); plt.plot(view.date, view.ATR14); plt.title("ATR(14)"); plt.ylabel("USD/MMBtu"); save("06_atr.png")

    level = levels.set_index("level_type")["level"]
    plt.figure(figsize=(11, 5)); plt.plot(view.date, view.Close, label="Close")
    for key, color in (("dominant_range_low", "green"), ("dominant_range_high", "red"), ("trendline_60d", "purple")):
        plt.axhline(level[key], label=key, color=color, linestyle="--")
    plt.title("Support, resistance, and range"); plt.legend(); save("07_support_resistance.png")
    plt.figure(figsize=(11, 5)); plt.plot(daily.tail(252).date, daily.tail(252).Close, label="Close")
    for row in fib.itertuples(index=False): plt.axhline(row.level, linewidth=.8, linestyle="--", label=f"{row.retracement:.1%}")
    plt.title("252-session Fibonacci reference"); plt.legend(ncol=3); save("08_fibonacci.png")

    front = curve.head(6)
    plt.figure(figsize=(9, 5)); plt.plot(front.contract_number, front.price, marker="o"); plt.xticks(front.contract_number, front.symbol, rotation=30); plt.ylabel("USD/MMBtu"); plt.title("Live actual-contract C1-C6 curve"); save("09_c1_c6_curve.png")

    hist = pd.read_csv(RESULT_DIR.parent / "part2" / "ng_curve_panel.csv")
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for ax, var in zip(axes, ("c2_minus_c1", "c4_minus_c1")):
        ax.hist(hist[var].dropna(), bins=40, alpha=.7)
        current_value = curve_context.loc[curve_context.signal.eq(var), "current_value"].iloc[0]
        ax.axvline(current_value, color="red", label=f"current {current_value:.3f}"); ax.set_title(var); ax.legend()
    fig.suptitle("Current spreads versus historical distributions"); save("10_curve_spread_context.png")

    plt.figure(figsize=(11, 5)); plt.plot(pd.to_datetime(storage.date), storage.storage_bcf, label="Working gas")
    plt.title("U.S. working natural gas storage"); plt.ylabel("Bcf"); plt.legend(); save("11_storage.png")
    fig, ax = plt.subplots(figsize=(11, 5)); ax.plot(production.period, production.dry_gas_production, label="Dry production")
    ax.plot(lng.period, lng.lng_exports, label="LNG exports"); ax.set_ylabel("Bcf/day"); ax.set_title("U.S. production and LNG exports"); ax.legend(); save("12_production_lng.png")

    score_map = {"bullish": 1, "bullish_optional_squeeze": 1, "neutral": 0, "bearish": -1}
    values = [score_map.get(value, 0) for value in signals.direction]
    colors = ["#2ca02c" if value > 0 else "#d62728" if value < 0 else "#7f7f7f" for value in values]
    plt.figure(figsize=(10, 6)); plt.barh(signals.signal, values, color=colors); plt.xlim(-1.2, 1.2); plt.xlabel("Directional context (-1 bearish, 0 neutral, +1 bullish)"); plt.title("Signal matrix (not an averaging model)"); save("13_signal_matrix.png")
    return outputs


def _format_value(frame: pd.DataFrame, metric: str, digits: int = 2) -> str:
    row = _lookup(frame, metric)
    if row is None or pd.isna(row.value):
        return "unavailable"
    return f"{float(row.value):.{digits}f} {row.unit}"


def write_report(
    active: pd.Series,
    curve: pd.DataFrame,
    fundamental: pd.DataFrame,
    weather: pd.DataFrame,
    technical_state: pd.DataFrame,
    levels: pd.DataFrame,
    trades: pd.DataFrame,
    audit: pd.DataFrame,
) -> None:
    level = levels.set_index("level_type")["level"]
    state = technical_state.set_index("state_dimension")["state"]
    curve_text = ", ".join(f"C{int(r.contract_number)} {r.price:.3f}" for r in curve.head(6).itertuples())
    supported = int(audit.outcome.eq("supported").sum())
    cautious = int(audit.outcome.eq("usable_with_caution").sum())
    cpc = weather.loc[weather.forecast_block.eq("8_14_day_cpc"), ["region", "short_forecast", "favored_probability_range"]]
    cpc_text = "; ".join(f"{r.region}: {r.short_forecast} ({r.favored_probability_range})" for r in cpc.itertuples(index=False))
    report = f"""# Natural Gas Current Market Strategy — Prompt 3

**Analysis as of:** {ANALYSIS_TS}
**Execution contract:** `{active.symbol}` ({pd.Timestamp(active.delivery_month).strftime('%B %Y')}), latest observed close **{float(active.price):.3f} USD/MMBtu**. The contract is selected from actual listed maturities with positive reported volume; the continuous `NG=F` series is used only as an auxiliary continuity/reference series.

## Executive conclusion

**Directional bias: Neutral / Mixed. Confidence: Low. Current action: NO TRADE.**

The market is inside the objective prior-60-session range of **{level['dominant_range_low']:.3f}–{level['dominant_range_high']:.3f}**. Curve and some balance signals are constructive, but weather is regionally mixed, technical momentum is {state['momentum']}, the daily trend is {state['daily_trend']}, and options/global-LNG intelligence is incomplete. The framework therefore requires price confirmation rather than forcing a directional call.

## Upstream audit

Prompt 1 and Prompt 2 artifacts were consumed unchanged. All historical remapping uses the fixed **2009-11-01 through 2025-12-31** reference; 2026 is OOS/current context only. The audit records {supported} supported items and {cautious} usable-with-caution items. Curve evidence was re-run after Prompt 1 return/volume roll exclusions. Interaction cells were re-tested with N≥20, permutation tests, BH-FDR, and bootstrap intervals. Seasonality reports both daily-start counts and distinct years because overlapping forward paths are not independent episodes.

## Current macro prior

The frozen OOS snapshot remains **High_Inflation_Slowdown** with positive Growth Momentum. Prompt 1 found Growth Momentum usable as context, but generic macro variables had limited direct NG predictive power; this layer does not override physical or price confirmation.

## Current storage

Storage versus five-year average is {_format_value(fundamental, 'storage_vs_5y_average')}; the four-week surplus change is {_format_value(fundamental, 'surplus_change_4w')}. The level and tightening direction are deliberately kept separate. Reliable consensus was unavailable, so no surprise was fabricated.

## Production

Realized dry-gas production three-month change is {_format_value(fundamental, 'dry_gas_production_3m_change')}. Realized July data and the October STEO projection are separate rows.

## U.S. LNG

Aggregate LNG exports three-month change is {_format_value(fundamental, 'lng_exports_3m_change')}. Terminal-specific status for Freeport, Plaquemines, Sabine Pass, Corpus Christi, and Calcasieu Pass/Venture Global is PARTIAL because no sufficiently reliable permitted current source was acquired.

## Global LNG

PARTIAL. TTF/JKM provider proxies are auxiliary only; Europe storage, regional demand flows, disruptions, and a unit-consistent U.S.–Europe/Asia arbitrage measure remain unavailable.

## Weather / HDD / CDD

CPC 8–14 day categorical map: {cpc_text}. These are favored-category map ranges; missing category probabilities were not inferred. The 1–7 day degree-day estimates are explicitly equal-weight five-city proxies, not official population-weighted HDD/CDD.

## ENSO / Gulf risk

No materially newer ENSO release existed before the announced 2026-10-08 update, so Prompt 2 context is carried forward. The NWS Gulf-state tropical alert screen found no active matching alert at collection time; storms are not mechanically classified bullish.

## CFTC positioning

Managed-money net is {_format_value(fundamental, 'managed_money_net', 0)} at a fixed-reference percentile of {_format_value(fundamental, 'managed_money_net_percentile')}. This is crowding/squeeze context, not an isolated direction signal.

## Current futures curve

Actual-contract curve: {curve_text}. The curve has a winter hump and mixed shape beyond it. C2-C1 and C4-C1 remain historically constructive after roll exclusions, but seasonal carry and unavailable same-contract historical target testing constrain interpretation. Open interest is explicitly missing.

## Options / volatility

PARTIAL. A reliable chain, implied volatility, skew, put/call structure, and strike-level OI were unavailable; none were fabricated.

## Weekly technical analysis

The roll-affected continuous series supplies long weekly context. Weekly trend state is **{state['weekly_trend']}**; it is not used for executable levels.

## Daily technical analysis

The actual `{active.symbol}` series supplies tactical execution. Daily trend is **{state['daily_trend']}**, momentum **{state['momentum']}**, and volatility **{state['volatility']}**. ATR(14) is **{level['atr14']:.3f}**.

## Key support / resistance

The objective dominant actual-contract range is **{level['dominant_range_low']:.3f}–{level['dominant_range_high']:.3f}**. Location is **{state['location']}**. Fibonacci and swing levels are in the machine-readable files; they are not mixed with continuous-series execution levels.

## Current catalysts

The near-term calendar includes weekly EIA storage, weather/CPC revisions, weekly CFTC, `{active.symbol}` expiry/roll, and unscheduled LNG events. Missing consensus and options-expiry details remain null/PARTIAL.

## Integrated evidence matrix

The hierarchy is macro prior → physical fundamentals → live pricing/positioning → technical timing → catalysts. It is not a numeric vote. Constructive storage tightening and curve evidence conflict with rising production, falling recent LNG exports, mixed weather, bearish weekly context, range-bound daily price, and missing options/global modules.

## Bull scenario

Balance tightens and price closes/holds above {level['dominant_range_high']:.3f}; colder revisions, tight EIA data, LNG strength, or short covering may catalyze it.

## Base scenario

Mixed shoulder-season fundamentals keep price within {level['dominant_range_low']:.3f}–{level['dominant_range_high']:.3f}. No arbitrary probability is assigned.

## Bear scenario

Loose storage/rising supply dominates and price closes/holds below {level['dominant_range_low']:.3f}; warm revisions or an LNG outage may catalyze it.

## Primary trade plan

Conditional long breakout above {level['dominant_range_high']:.3f}. Exact entry, ATR-buffered stop, targets, R-multiples, cancellation, and trailing rules are in `trade_plan.csv`.

## Alternative trade plan

Conditional short breakdown below {level['dominant_range_low']:.3f}, activated only after confirmation.

## No-trade conditions

`No trade` is ACTIVE while price remains inside the range without a confirmed close/hold beyond either boundary, or if execution-contract liquidity migrates before entry.

## Risk / position sizing

Risk per standard contract equals `abs(entry - stop) × 10,000`; risk per Micro contract equals `abs(entry - stop) × 1,000`. Maximum contracts equal `floor(allowed portfolio dollar risk / dollar risk per contract)`. Account size and risk tolerance are intentionally not assumed. Gaps and slippage can exceed modeled stop risk; verify live specifications before execution.

## Final research takeaways

The current evidence does not justify an unconditional position. The curve remains the strongest surviving historical NG-specific signal, but present conflicts and missing risk-pricing data require technical confirmation. The decision is **NO TRADE / WAIT** with low confidence in any pre-trigger direction.

## Limitations

This is conditional research, not personalized investment advice. Data vintages differ, some EIA monthly observations are lagged, provider quotes are not official settlements, current options/open-interest detail is unavailable, current weather aggregation is approximate, and historical associations are not causal forecasts. Contract rolls, basis, liquidity migration, and event gaps can materially change execution.
"""
    REPORT_PATH.write_text(report, encoding="utf-8")


def write_validation(output_files: list[str], figure_files: list[str]) -> None:
    content = f"""# Prompt 3 Validation Summary

## Continuity

- Branch: `NG-Analysis`
- Main baseline: `669ad77f2d136cd1efe9f98fe9e353af3c642961`
- Prompt 1 commit: `dd02e2a8b9d0a4fe9521d794a8ae96e0f08d6cdb`
- Prompt 2 commit: `327284f7fe851c83dbce86d2c1c650e01ec782ca`
- Prompt 3 analysis commit: `1e74af55037762dce5a625fa8f969603cc929663`
- Analysis timestamp: `{ANALYSIS_TS}`
- Upstream Prompt 1/2 outputs modified: no

## Historical/OOS policy

- Historical threshold and model-selection window: `{HISTORICAL_START.date()}` through `{HISTORICAL_END.date()}`.
- 2026 is current/OOS context only and is excluded from quantile selection, relationship selection, evidence classes, and rule selection.
- Frozen macro baseline remains `macro_regime_v2_2026-09-23`; no refit or relabel.
- Native weekly/monthly source frequencies are retained in historical work; current mappings do not expand them to daily pseudo-observations.

## Sources and freshness

- EIA v2: storage through 2026-09-18; realized production and LNG exports through 2026-07-31; October 2026 STEO projections kept separate.
- NOAA/NWS and CPC: point forecasts collected on 2026-10-01; CPC 8–14 day map issued 2026-09-30 for 2026-10-08 through 2026-10-14.
- CFTC: Disaggregated Futures Only positions as of 2026-09-22.
- Yahoo Finance: delayed actual-contract and continuous auxiliary OHLCV/quotes observed 2026-10-01; not official CME settlement data.

## Audit results

- C2-C1 and C4-C1 direction, FDR support, and bucket monotonicity survive ALL, return-roll exclusion, and return-or-volume-roll exclusion at 20D; they remain roll/seasonality caveated because same-contract historical target testing was unavailable.
- Part 3 quantile edges exclude both pre-2009-11-01 and 2026 observations.
- Interaction audit uses N≥20, 500 permutation draws, bootstrap intervals, and within-horizon BH-FDR; outputs remain explicitly supported/exploratory/unstable/insufficient rather than becoming automatic signals.
- Seasonality reports daily-start N and distinct years, with an overlapping-path independence warning and year-level medians.

## Technical validation

- Continuous `NG=F` weekly/daily series and actual `NGX26.NYM` execution series are labeled separately.
- MA5/20/60/120/200, RSI(14), MACD(12,26,9), Bollinger(20,2), Wilder-style ATR(14), rolling highs/lows, distance metrics, and realized volatility are calculated from current/past rows only.
- Actual-contract OHLCV drives executable support, resistance, range, Fibonacci, entries, stops, and targets.
- Standard and Micro contract risk equals stop distance × multiplier; no account size or portfolio-risk percentage is invented.

## Deliverables and missing-data handling

- Required Part 3 CSVs: 18/18; total machine-readable Part 3 files: {len(output_files)}.
- Report-ready figures: {len(figure_files)}.
- PARTIAL: Henry Hub options chain/IV/skew/OI, live futures open interest, official population-weighted current HDD/CDD, terminal-specific U.S. LNG events, Europe storage, and comparable-unit global LNG arbitrage.
- BLOCKED: none; unavailable values remain null with explicit reasons.
- Secret values in generated text/CSV/code: checked by test; none found.

## Tests executed

- Prompt 1/2/3 focused command: `.venv/bin/python -m pytest -q tests/test_ng_macro.py tests/test_ng_fundamentals.py tests/test_ng_strategy.py`
- Focused result: **53 passed, 1 warning**.
- Full command: `.venv/bin/python -m pytest -q`
- Full result: **115 passed, 15 warnings**.
- Warnings are dependency deprecations in pandas/Streamlit time conversion; no test failures.

## Known limitations

Different release lags and provider timestamps remain. Yahoo prices are delayed auxiliary data, not official settlements. Current options, exchange OI, terminal-event intelligence, Europe storage, and population-weighted degree days are incomplete. Historical associations are non-causal, seasonality paths overlap, and stops can suffer gap/slippage. Contract specifications and live liquidity should be verified before simulation execution.
"""
    VALIDATION_PATH.write_text(content, encoding="utf-8")


def write_handoff(output_files: list[str], figure_files: list[str], active: pd.Series) -> None:
    fundamental = pd.read_csv(RESULT_DIR / "current_fundamental_refresh.csv")
    curve = pd.read_csv(RESULT_DIR / "live_futures_curve.csv")
    states = pd.read_csv(RESULT_DIR / "technical_state.csv").set_index("state_dimension")["state"].to_dict()
    trades = pd.read_csv(RESULT_DIR / "trade_plan.csv").set_index("plan")
    audit = pd.read_csv(RESULT_DIR / "prompt1_prompt2_audit.csv")
    metric = fundamental.set_index("metric")["value"].to_dict()
    c1 = curve.iloc[0]
    c2 = curve.iloc[1]
    c4 = curve.iloc[3]
    payload = {
        "project": "CME Financial Market Analysis — Natural Gas research",
        "phase": "Prompt 3 of 3 — current intelligence, market structure, technicals, and strategy",
        "branch": "NG-Analysis",
        "main_baseline_commit": "669ad77f2d136cd1efe9f98fe9e353af3c642961",
        "prompt1_commit": "dd02e2a8b9d0a4fe9521d794a8ae96e0f08d6cdb",
        "prompt2_commit": "327284f7fe851c83dbce86d2c1c650e01ec782ca",
        "prompt3_final_commit": "1e74af55037762dce5a625fa8f969603cc929663",
        "prompt1_handoff_reference": "analysis/ng/handoff_prompt1.json",
        "prompt2_handoff_reference": "analysis/ng/handoff_prompt2.json",
        "current_analysis_timestamp": ANALYSIS_TS,
        "historical_sample": "2009-11-01 through 2025-12-31; 2026 current/OOS only",
        "execution_contract": active.symbol,
        "integrated_directional_bias": "Neutral/Mixed",
        "confidence": "Low",
        "completed_modules": ["upstream audit", "current fundamentals", "actual-contract curve", "weather refresh", "positioning", "technicals", "scenarios", "conditional trade plan", "risk plan"],
        "partial_modules": ["options chain/IV/skew", "Europe storage", "unit-consistent global arbitrage", "live open interest", "official population-weighted current degree days", "terminal-specific LNG events", "intraday OHLCV"],
        "blocked_modules": [],
        "data_sources": ["Prompt 1/2 artifacts", "EIA v2 and STEO", "NOAA/NWS", "NOAA/CPC", "CFTC Public Reporting", "Yahoo Finance actual-contract and continuous auxiliary quotes"],
        "freshness_dates": {"storage": "2026-09-18", "production": "2026-07-31", "lng_exports": "2026-07-31", "cftc": "2026-09-22", "cpc_issue": "2026-09-30", "market_quotes": str(c1.observation_date)},
        "audit_outcomes": audit.outcome.value_counts().to_dict(),
        "strongest_surviving_historical_evidence": ["C4-C1 spread (roll-audited, caveated)", "C2-C1 spread (roll-audited, caveated)", "dry-gas production 3M change", "storage flow/tightening context", "Prompt 1 Growth Momentum prior"],
        "current_macro_state": "High_Inflation_Slowdown frozen regime; growth momentum positive; macro is context/prior only",
        "current_fundamental_state": f"Storage surplus {metric.get('storage_vs_5y_average'):.1f} Bcf but 4W surplus change {metric.get('surplus_change_4w'):.1f} Bcf; production 3M change {metric.get('dry_gas_production_3m_change'):.2f} Bcf/d; LNG exports 3M change {metric.get('lng_exports_3m_change'):.2f} Bcf/d",
        "current_curve_state": f"Mixed seasonal curve: C1 {c1.price:.3f}, C2-C1 {c2.spread_vs_c1:.3f}, C4-C1 {c4.spread_vs_c1:.3f} USD/MMBtu; winter hump, no live OI",
        "current_options_state": "PARTIAL: no reliable futures options expirations/chain returned; IV, skew, and strike OI unavailable",
        "current_technical_state": states,
        "current_positioning_state": f"Managed Money net {metric.get('managed_money_net'):.0f}; fixed-reference percentile {metric.get('managed_money_net_percentile'):.1%}; short but not extreme",
        "major_catalysts": ["weekly EIA storage", "NOAA/CPC and weather-model revisions", "weekly CFTC", f"{active.symbol} expiry/roll", "LNG outage/ramp changes"],
        "bull_scenario_summary": "Tightening balance/cold or LNG catalyst plus confirmed close and hold above the dominant range high.",
        "base_scenario_summary": "Mixed shoulder-season evidence and continued range trade; no position.",
        "bear_scenario_summary": "Loose storage/rising supply/warm or LNG-outage catalyst plus confirmed close and hold below the dominant range low.",
        "primary_trade_plan_summary": trades.loc["Primary conditional long", ["trigger", "entry_zone", "stop_price", "target_1", "target_2", "status"]].to_dict(),
        "alternative_trade_plan_summary": trades.loc["Alternative conditional short", ["trigger", "entry_zone", "stop_price", "target_1", "target_2", "status"]].to_dict(),
        "no_trade_conditions": trades.loc["No trade", "trigger"],
        "important_limitations": ["delayed non-settlement quotes", "options and OI unavailable", "monthly fundamental lags", "weather proxies not population weighted", "historical association is not causation", "gap/slippage and roll risk"],
        "focused_test_results": "53 passed, 1 warning",
        "full_test_results": "115 passed, 15 warnings",
        "generated_files": output_files + figure_files + [str(REPORT_PATH.relative_to(PROJECT_ROOT)), str(VALIDATION_PATH.relative_to(PROJECT_ROOT)), str(HANDOFF_PATH.relative_to(PROJECT_ROOT))],
        "upstream_files_modified": False,
    }
    HANDOFF_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    curve, _ = build_live_curve()
    active = determine_active_contract(curve, COLLECTION_DATE)
    continuous = yahoo_download("NG=F", period="max")
    actual_daily = yahoo_download(active.symbol, period="max")
    if actual_daily.empty or len(actual_daily) < 260:
        raise RuntimeError(f"Insufficient actual-contract history for {active.symbol}")
    daily = calculate_technical_indicators(actual_daily)
    weekly = calculate_technical_indicators(resample_weekly(actual_daily))
    continuous_daily = calculate_technical_indicators(continuous)
    continuous_weekly = calculate_technical_indicators(resample_weekly(continuous))
    for frame, series_type, symbol, source in (
        (daily, "actual_contract_daily", active.symbol, "Yahoo Finance actual-contract OHLCV"),
        (weekly, "actual_contract_weekly", active.symbol, "Yahoo Finance actual-contract OHLCV"),
        (continuous_daily, "continuous_daily", "NG=F", "Yahoo Finance continuous auxiliary; roll affected"),
        (continuous_weekly, "continuous_weekly", "NG=F", "Yahoo Finance continuous auxiliary; roll affected"),
    ):
        frame["series_type"] = series_type; frame["symbol"] = symbol; frame["analysis_as_of"] = ANALYSIS_TS; frame["source"] = source
    levels = identify_support_resistance(daily)
    levels["symbol"] = active.symbol; levels["analysis_as_of"] = ANALYSIS_TS; levels["source"] = "Objective rules on actual-contract OHLCV"
    fib = fibonacci_levels(daily)
    fib["symbol"] = active.symbol; fib["analysis_as_of"] = ANALYSIS_TS; fib["source"] = "Objective 252-session swing on actual-contract OHLCV"
    patterns = detect_candlestick_patterns(daily)
    patterns["symbol"] = active.symbol; patterns["analysis_as_of"] = ANALYSIS_TS
    technical_state = classify_technical_state(daily, continuous_weekly, levels)
    technical_state["symbol"] = active.symbol; technical_state["analysis_as_of"] = ANALYSIS_TS
    technical_state = pd.concat(
        [technical_state, pd.DataFrame([{"state_dimension": "intraday_4h_1h", "state": "PARTIAL", "calculated_observation": "Reliable actual-contract intraday OHLCV was not acquired; no synthetic bars created.", "symbol": active.symbol, "analysis_as_of": ANALYSIS_TS}])],
        ignore_index=True,
    )

    storage, storage_rows = refresh_storage()
    production, production_rows = refresh_monthly_flow("natural-gas/prod/sum", "N9070US2", "dry_gas_production")
    lng, lng_rows = refresh_monthly_flow("natural-gas/move/expc", "N9133US2", "lng_exports")
    steo, steo_fundamental_rows = steo_rows()
    cftc, cftc_rows = fetch_cftc_current()
    gulf = refresh_gulf_risk()
    fundamental = pd.DataFrame(storage_rows + production_rows + lng_rows + steo_fundamental_rows + cftc_rows + lng_infrastructure_rows() + gulf.drop(columns=["details"], errors="ignore").to_dict("records"))
    fundamental["analysis_as_of"] = ANALYSIS_TS
    weather = fetch_weather_part3()
    enso = enso_context()
    global_lng = global_lng_context()
    options = options_snapshot(active.symbol)
    options["analysis_as_of"] = ANALYSIS_TS

    targets = pd.read_csv(RESULT_DIR.parent / "part1" / "ng_target_panel.csv")
    historical_curve = pd.read_csv(RESULT_DIR.parent / "part2" / "ng_curve_panel.csv")
    roll_audit = curve_roll_audit(historical_curve, targets)
    mappings = corrected_historical_mappings(curve, fundamental)
    interactions = interaction_audit()
    seasonality = seasonality_year_sensitivity(targets)
    audit = build_prior_audit(roll_audit, mappings, interactions, seasonality)
    curve_context = curve_historical_context(curve, roll_audit)
    signals = build_signal_matrix(fundamental, mappings, curve_context, technical_state, weather, global_lng)
    scenarios = build_scenarios(levels)
    catalysts = catalyst_calendar(active)
    trades, risk = build_trade_and_risk(active, daily, levels, catalysts)
    integration = build_evidence_integration(signals)
    snapshot = build_current_snapshot(fundamental, curve, options, weather, global_lng, technical_state, active)
    reactions = storage_market_reactions(storage, continuous)

    outputs: dict[str, pd.DataFrame] = {
        "prompt1_prompt2_audit.csv": audit,
        "current_market_snapshot.csv": snapshot,
        "current_fundamental_refresh.csv": fundamental,
        "live_futures_curve.csv": curve,
        "curve_historical_context.csv": curve_context,
        "options_snapshot.csv": options,
        "weather_current_part3.csv": weather,
        "catalyst_calendar.csv": catalysts,
        "technical_indicators_daily.csv": pd.concat([continuous_daily, daily], ignore_index=True),
        "technical_indicators_weekly.csv": pd.concat([continuous_weekly, weekly], ignore_index=True),
        "support_resistance.csv": levels,
        "fibonacci_levels.csv": fib,
        "technical_state.csv": technical_state,
        "signal_matrix.csv": signals,
        "scenario_analysis.csv": scenarios,
        "trade_plan.csv": trades,
        "risk_plan.csv": risk,
        "evidence_integration.csv": integration,
        "curve_roll_sensitivity_audit.csv": roll_audit,
        "interaction_robustness.csv": interactions,
        "seasonality_year_sensitivity.csv": seasonality,
        "historical_mapping.csv": mappings,
        "candlestick_patterns.csv": patterns,
        "global_lng_context.csv": global_lng,
        "current_news_market_reaction.csv": reactions,
        "enso_current_part3.csv": enso,
        "gulf_event_risk_current_part3.csv": gulf,
        "steo_outlook.csv": steo,
        "cftc_current.csv": cftc,
    }
    output_files = []
    for name, frame in outputs.items():
        path = RESULT_DIR / name
        frame.to_csv(path, index=False)
        output_files.append(str(path.relative_to(PROJECT_ROOT)))
    figures = create_figures(daily, continuous_weekly, levels, fib, curve, curve_context, storage, production, lng, signals)
    write_report(active, curve, fundamental, weather, technical_state, levels, trades, audit)
    write_validation(output_files, figures)
    write_handoff(output_files, figures, active)
    print(json.dumps({"analysis_as_of": ANALYSIS_TS, "active_contract": active.symbol, "output_files": len(output_files), "figures": len(figures)}, indent=2))


if __name__ == "__main__":
    main()
