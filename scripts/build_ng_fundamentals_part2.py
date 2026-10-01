"""Build Prompt 2: NG fundamentals, weather, positioning, and seasonality."""

from __future__ import annotations

from datetime import datetime, timezone
import html
import json
import os
from pathlib import Path
import re
import sys
from typing import Any
import urllib.parse
import urllib.request

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.analysis.ng_fundamentals import (
    FORWARD_HORIZONS,
    HISTORICAL_END,
    HISTORICAL_START,
    REQUIRED_SNAPSHOT_COLUMNS,
    assign_historical_quantiles,
    build_cftc_panel,
    build_curve_panel,
    build_evidence_table,
    build_monthly_flow_panel,
    build_seasonality,
    build_storage_panel,
    build_weather_panel,
    default_specs,
    run_bucket_analysis,
    run_relationships,
    season_phase,
    summarize_interaction,
    validate_no_pseudo_replication,
    validate_snapshot,
    validate_weather_separation,
)


RESULT_DIR = PROJECT_ROOT / "analysis" / "results" / "ng" / "part2"
FIGURE_DIR = RESULT_DIR / "figures"
REPORT_PATH = PROJECT_ROOT / "analysis" / "ng" / "PART2_NG_FUNDAMENTALS_WEATHER.md"
HANDOFF_PATH = PROJECT_ROOT / "analysis" / "ng" / "handoff_prompt2.json"
COLLECTION_DATE = pd.Timestamp(datetime.now(timezone.utc).date())
USER_AGENT = "CME-NG-analysis/2.0 research@example.invalid"


def request_json(url: str, params: dict[str, str] | None = None, timeout: int = 45) -> Any:
    query = urllib.parse.urlencode(params or {})
    request_url = url + ("?" + query if query else "")
    request = urllib.request.Request(
        request_url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json, application/geo+json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def request_text(url: str, timeout: int = 45) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def fetch_eia_series(path: str, series: str, frequency: str, start: str) -> pd.DataFrame:
    key = os.environ.get("EIA_API_KEY")
    if not key:
        raise RuntimeError("EIA_API_KEY is not available")
    params = {
        "api_key": key,
        "frequency": frequency,
        "data[0]": "value",
        "facets[series][]": series,
        "start": start,
        "sort[0][column]": "period",
        "sort[0][direction]": "asc",
        "offset": "0",
        "length": "5000",
    }
    payload = request_json(f"https://api.eia.gov/v2/{path}/data/", params)
    rows = payload.get("response", {}).get("data", [])
    if not rows:
        raise RuntimeError(f"EIA returned no rows for {series}")
    return pd.DataFrame({"date": [row["period"] for row in rows], "value": [row["value"] for row in rows]})


def refresh_existing(existing_path: Path, fresh: pd.DataFrame) -> pd.DataFrame:
    existing = pd.read_csv(existing_path, encoding="utf-8-sig")
    replacement = fresh.copy()
    replacement["date"] = replacement["date"].astype(str)
    existing["date"] = existing["date"].astype(str)
    values = replacement.set_index("date")["value"]
    existing = existing.loc[~existing["date"].isin(values.index)].copy()
    template = {column: np.nan for column in existing.columns}
    appended = []
    for row in replacement.itertuples(index=False):
        item = template.copy()
        item["date"] = row.date
        item["value"] = row.value
        appended.append(item)
    return pd.concat([existing, pd.DataFrame(appended)], ignore_index=True).sort_values("date")


def fetch_noaa_monthly_weather() -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    end_year = int(COLLECTION_DATE.year)
    for month in range(1, 13):
        url = (
            "https://www.ncei.noaa.gov/access/monitoring/climate-at-a-glance/"
            f"national/time-series/110/tavg/1/{month}/2009-{end_year}.json"
        )
        payload = request_json(
            url,
            {
                "base_prd": "true",
                "begbaseyear": "1991",
                "endbaseyear": "2020",
            },
        )
        for period, values in payload.get("data", {}).items():
            rows.append(
                {
                    "period": period,
                    "temperature_f": values.get("value"),
                    "temperature_anomaly_f": values.get("departure"),
                }
            )
    output = pd.DataFrame(rows).drop_duplicates("period", keep="last").sort_values("period")
    return output


def fetch_current_weather() -> pd.DataFrame:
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
        forecast_url = point["properties"]["forecast"]
        forecast = request_json(forecast_url)
        periods = forecast.get("properties", {}).get("periods", [])[:14]
        for period in periods:
            rows.append(
                {
                    "dataset_type": "current_forecast",
                    "location": city,
                    "region": region,
                    "forecast_horizon": "next_7_days",
                    "start_time": period.get("startTime"),
                    "end_time": period.get("endTime"),
                    "is_daytime": period.get("isDaytime"),
                    "forecast_temperature_f": period.get("temperature"),
                    "short_forecast": period.get("shortForecast"),
                    "source": "NOAA/NWS API seven-day point forecast",
                    "collection_date": str(COLLECTION_DATE.date()),
                    "status": "current",
                    "limitations": "Five-city regional proxy; not a national population-weighted HDD/CDD forecast.",
                }
            )
    rows.append(
        {
            "dataset_type": "current_forecast",
            "location": "CONUS",
            "region": "National",
            "forecast_horizon": "8_to_14_days",
            "start_time": str((COLLECTION_DATE + pd.to_timedelta(8, unit="D")).date()),
            "end_time": str((COLLECTION_DATE + pd.to_timedelta(14, unit="D")).date()),
            "is_daytime": pd.NA,
            "forecast_temperature_f": np.nan,
            "short_forecast": "Structured 8-14 day anomaly extraction not implemented; defer fresh CPC review to Prompt 3.",
            "source": "NOAA Climate Prediction Center outlook (module status only)",
            "collection_date": str(COLLECTION_DATE.date()),
            "status": "PARTIAL",
            "limitations": "No fabricated national probability or degree-day value.",
        }
    )
    return pd.DataFrame(rows)


def fetch_enso() -> pd.DataFrame:
    url = "https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso_advisory/ensodisc.shtml"
    page = request_text(url)
    cleaned = html.unescape(re.sub(r"<[^>]+>", " ", page))
    cleaned = re.sub(r"\s+", " ", cleaned)
    status_match = re.search(r"ENSO Alert System Status:\s*([^<]{0,80}?)(?:Synopsis:|$)", cleaned, re.I)
    synopsis_match = re.search(r"Synopsis:\s*(.*?)(?:El Niño strengthened|La Niña|This discussion)", cleaned, re.I)
    date_match = re.search(r"(\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+2026)", cleaned)
    status_text = status_match.group(1).strip() if status_match else "Unavailable"
    if "El Niño" in cleaned[: cleaned.find("Synopsis:") + 200]:
        state = "El Niño"
    elif "La Niña" in cleaned[: cleaned.find("Synopsis:") + 200]:
        state = "La Niña"
    elif "ENSO-neutral" in cleaned:
        state = "Neutral"
    else:
        state = "Unavailable"
    synopsis = synopsis_match.group(1).strip() if synopsis_match else "Official synopsis parsing unavailable."
    return pd.DataFrame(
        [
            {
                "enso_state": state,
                "alert_status": status_text,
                "publication_date": date_match.group(1) if date_match else "unavailable",
                "collection_date": str(COLLECTION_DATE.date()),
                "official_outlook": synopsis,
                "contextual_implication": "Seasonal climate context only; not a standalone NG trading signal.",
                "source": url,
                "status": "current" if state != "Unavailable" else "PARTIAL",
            }
        ]
    )


def fetch_gulf_risk() -> pd.DataFrame:
    matches: list[dict[str, Any]] = []
    for area in ("TX", "LA", "MS", "AL", "FL"):
        payload = request_json("https://api.weather.gov/alerts/active", {"area": area})
        for feature in payload.get("features", []):
            properties = feature.get("properties", {})
            alert_text = " ".join(
                str(properties.get(field, "")) for field in ("event", "headline", "description")
            )
            if any(term in alert_text.lower() for term in ("tropical storm", "hurricane", "storm surge")):
                matches.append(
                    {
                        "area": area,
                        "event": properties.get("event"),
                        "effective": properties.get("effective"),
                        "expires": properties.get("expires"),
                        "headline": properties.get("headline"),
                    }
                )
    status = "active_relevant_alerts" if matches else "no_active_relevant_nws_alerts"
    return pd.DataFrame(
        [
            {
                "observation_date": str(COLLECTION_DATE.date()),
                "seasonally_relevant": True,
                "gulf_tropical_risk_status": status,
                "active_alert_count": len(matches),
                "alert_details": json.dumps(matches, ensure_ascii=False),
                "infrastructure_context": "Monitor Gulf production, pipelines, LNG terminals, and shipping if alerts emerge.",
                "source": "NOAA/NWS active alerts for TX, LA, MS, AL, and FL",
                "status": "current",
                "limitations": "Alert screen is current event context, not a historical storm trading model.",
            }
        ]
    )


def fetch_latest_cftc() -> pd.DataFrame:
    params = {
        "$limit": "20",
        "$select": (
            "market_and_exchange_names,report_date_as_yyyy_mm_dd,cftc_contract_market_code,"
            "m_money_positions_long_all,m_money_positions_short_all,prod_merc_positions_long,"
            "prod_merc_positions_short,open_interest_all"
        ),
        "$where": "cftc_contract_market_code='023651'",
        "$order": "report_date_as_yyyy_mm_dd DESC",
    }
    payload = request_json("https://publicreporting.cftc.gov/resource/72hh-3qpy.json", params)
    rows = []
    for item in payload:
        report_date = pd.Timestamp(item["report_date_as_yyyy_mm_dd"])
        rows.append(
            {
                "Market_and_Exchange_Names": item.get("market_and_exchange_names"),
                "Report_Date_as_YYYY-MM-DD": str(report_date.date()),
                "CFTC_Contract_Market_Code": item.get("cftc_contract_market_code"),
                "M_Money_Positions_Long_All": item.get("m_money_positions_long_all"),
                "M_Money_Positions_Short_All": item.get("m_money_positions_short_all"),
                "Prod_Merc_Positions_Long_All": item.get("prod_merc_positions_long"),
                "Prod_Merc_Positions_Short_All": item.get("prod_merc_positions_short"),
                "Open_Interest_All": item.get("open_interest_all"),
                "release_date": str((report_date + pd.to_timedelta(3, unit="D")).date()),
            }
        )
    return pd.DataFrame(rows)


def merge_cftc(existing: pd.DataFrame, fresh: pd.DataFrame) -> pd.DataFrame:
    existing = existing.copy()
    existing["Report_Date_as_YYYY-MM-DD"] = existing["Report_Date_as_YYYY-MM-DD"].astype(str)
    fresh_dates = set(fresh["Report_Date_as_YYYY-MM-DD"].astype(str))
    combined = pd.concat(
        [existing.loc[~existing["Report_Date_as_YYYY-MM-DD"].isin(fresh_dates)], fresh],
        ignore_index=True,
        sort=False,
    )
    return combined.sort_values("Report_Date_as_YYYY-MM-DD")


def macro_context() -> pd.DataFrame:
    states = pd.read_parquet(
        PROJECT_ROOT / "data" / "processed" / "offline_final_regime" / "macro_state_scores.parquet"
    )
    frozen = pd.read_csv(PROJECT_ROOT / "analysis" / "snapshots" / "frozen_monthly_regimes_2009_2025.csv")
    frozen["date"] = pd.to_datetime(frozen["date"])
    states["date"] = pd.to_datetime(states["Date"], errors="coerce")
    context = pd.merge_asof(
        frozen.sort_values("date"),
        states[["date", "Growth_Momentum"]].sort_values("date"),
        on="date",
        direction="backward",
        tolerance=pd.to_timedelta(35, unit="D"),
    )
    return context[["date", "regime", "Growth_Momentum"]].dropna(subset=["date"]).sort_values("date")


def build_interactions(panels: dict[str, pd.DataFrame]) -> pd.DataFrame:
    storage = panels["storage"].copy().sort_values("release_date")
    storage["storage_bucket"], _ = assign_historical_quantiles(
        storage["storage_surplus_5y_bcf"], storage["release_date"], 5
    )
    interactions: list[pd.DataFrame] = []
    for name, right, column, buckets in (
        ("Storage × Weather", panels["weather"], "temperature_anomaly_f", 3),
        ("Storage × Production", panels["production"], "dry_gas_production_3m_change", 3),
        ("Storage × LNG", panels["lng"], "lng_exports_3m_change", 3),
    ):
        context = right[["release_date", column]].dropna().sort_values("release_date").copy()
        context[column + "_bucket"], _ = assign_historical_quantiles(
            context[column], context["release_date"], buckets
        )
        merged = pd.merge_asof(
            storage.sort_values("release_date"), context.sort_values("release_date"),
            on="release_date", direction="backward"
        )
        interactions.append(
            summarize_interaction(merged, name, ["storage_bucket", column + "_bucket"])
        )

    weather = panels["weather"].copy()
    weather["season_phase"] = weather["period"].dt.month.map(season_phase)
    weather["weather_bucket"], _ = assign_historical_quantiles(
        weather["temperature_anomaly_f"], weather["release_date"], 3
    )
    interactions.append(
        summarize_interaction(weather, "Season × Weather", ["season_phase", "weather_bucket"])
    )

    macro = macro_context().rename(columns={"date": "macro_date"})
    macro["growth_bucket"], _ = assign_historical_quantiles(
        macro["Growth_Momentum"], macro["macro_date"], 3
    )
    merged_macro = pd.merge_asof(
        storage.sort_values("release_date"), macro.sort_values("macro_date"),
        left_on="release_date", right_on="macro_date", direction="backward"
    )
    interactions.append(
        summarize_interaction(merged_macro, "Prompt 1 Macro Regime × Storage", ["regime", "storage_bucket"])
    )
    interactions.append(
        summarize_interaction(merged_macro, "Growth Momentum × Storage", ["growth_bucket", "storage_bucket"])
    )
    return pd.concat(interactions, ignore_index=True)


def freshness(observation_date: Any, stale_days: int) -> str:
    date = pd.Timestamp(observation_date)
    age = int((COLLECTION_DATE.normalize() - date.normalize()).days)
    return "current" if age <= stale_days else "stale"


def build_snapshot(
    panels: dict[str, pd.DataFrame],
    current_weather: pd.DataFrame,
    enso: pd.DataFrame,
    gulf: pd.DataFrame,
    seasonality: pd.DataFrame,
    spot: pd.DataFrame,
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []

    def add(block: str, metric: str, value: Any, unit: str, observation_date: Any,
            source: str, stale_days: int, status: str = "available", notes: str = "") -> None:
        rows.append(
            {
                "block": block, "metric": metric, "value": value, "unit": unit,
                "observation_date": str(pd.Timestamp(observation_date).date()),
                "collection_date": str(COLLECTION_DATE.date()), "source": source,
                "freshness": freshness(observation_date, stale_days), "status": status, "notes": notes,
            }
        )

    storage = panels["storage"].sort_values("date").iloc[-1]
    add("storage", "working_gas", storage.storage_bcf, "Bcf", storage.date, "EIA", 14)
    add("storage", "vs_5y_average", storage.storage_surplus_5y_bcf, "Bcf", storage.date, "EIA", 14, notes=str(storage.storage_balance_state))
    add("storage", "surplus_change_4w", storage.surplus_change_4w, "Bcf", storage.date, "EIA", 14, notes=str(storage.storage_change_state))

    production = panels["production"].sort_values("period").iloc[-1]
    add("production", "dry_gas_production", production.dry_gas_production, "Bcf/day", production.observation_period_end, "EIA", 100, notes="Monthly average")
    add("production", "3m_change", production.dry_gas_production_3m_change, "Bcf/day", production.observation_period_end, "EIA", 100)
    lng = panels["lng"].sort_values("period").iloc[-1]
    add("lng", "lng_exports", lng.lng_exports, "Bcf/day", lng.observation_period_end, "EIA", 100, notes="Aggregate monthly exports")
    add("lng", "3m_change", lng.lng_exports_3m_change, "Bcf/day", lng.observation_period_end, "EIA", 100)

    forecast_rows = current_weather.loc[current_weather["forecast_horizon"].eq("next_7_days")]
    for region, group in forecast_rows.groupby("region"):
        mean_temp = pd.to_numeric(group["forecast_temperature_f"], errors="coerce").mean()
        implication = "heating-demand-relevant" if mean_temp < 60 else "cooling-demand-relevant" if mean_temp > 70 else "limited degree-day pressure"
        add("weather", f"7d_mean_temperature_{region}", mean_temp, "F", COLLECTION_DATE, "NOAA/NWS", 2, notes=implication)
    add("weather", "8_14d_outlook", np.nan, "state", COLLECTION_DATE, "NOAA/CPC", 2, status="PARTIAL", notes="Structured probability extraction deferred to Prompt 3")

    enso_row = enso.iloc[0]
    add("enso", "current_state", enso_row.enso_state, "state", enso_row.publication_date, "NOAA/CPC", 45, notes=str(enso_row.official_outlook))
    gulf_row = gulf.iloc[0]
    add("gulf_event_risk", "active_tropical_alerts", gulf_row.active_alert_count, "count", gulf_row.observation_date, "NOAA/NWS", 2, notes=str(gulf_row.gulf_tropical_risk_status))

    cftc = panels["cftc"].sort_values("as_of_date").iloc[-1]
    add("cftc", "managed_money_net", cftc.managed_money_net, "contracts", cftc.as_of_date, "CFTC", 14)
    add("cftc", "managed_money_net_percentile", cftc.managed_money_net_percentile, "historical_percentile", cftc.as_of_date, "CFTC", 14)
    add("cftc", "managed_money_net_4w_change", cftc.managed_money_net_4w_change, "contracts", cftc.as_of_date, "CFTC", 14)

    current_month = int(COLLECTION_DATE.month)
    month_stats = seasonality.loc[
        seasonality["bucket_type"].eq("calendar_month")
        & seasonality["bucket"].astype(str).eq(str(current_month))
        & seasonality["horizon_days"].eq(20)
    ].iloc[0]
    add("seasonality", "current_phase", season_phase(current_month), "state", COLLECTION_DATE, "Prompt 1 NG target history", 1)
    add("seasonality", "current_month_historical_median_20d", month_stats.median_forward_return, "return", COLLECTION_DATE, "Prompt 1 NG target history", 1, notes=f"N={month_stats.n}; descriptive dispersion in seasonality output")

    latest_spot = spot.sort_values("date").iloc[-1]
    add("curve", "henry_hub_spot", latest_spot.value, "$/MMBtu", latest_spot.date, "EIA", 10)
    add("curve", "current_curve", np.nan, "state", COLLECTION_DATE, "EIA historical C1-C4", 1, status="PARTIAL", notes="EIA curve history ends 2024-04-05; fresh curve deferred to Prompt 3")
    add("global_lng_context", "external_demand_context", np.nan, "state", COLLECTION_DATE, "No reliable compact official series acquired", 1, status="PARTIAL", notes="Fresh Europe/Asia and TTF/JKM context deferred to Prompt 3; no proxy fabricated")
    snapshot = pd.DataFrame(rows)
    validate_snapshot(snapshot)
    return snapshot


def create_figures(
    panels: dict[str, pd.DataFrame],
    evidence: pd.DataFrame,
    seasonality: pd.DataFrame,
    interactions: pd.DataFrame,
    snapshot: pd.DataFrame,
) -> None:
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    plt.style.use("seaborn-v0_8-whitegrid")

    storage = panels["storage"]
    fig, ax = plt.subplots(figsize=(10, 4.5))
    ax.plot(storage["date"], storage["storage_bcf"], label="Storage")
    ax.plot(storage["date"], storage["five_year_average"], label="Trailing 5Y same-week average")
    ax.set(title="Lower 48 Working Gas", ylabel="Bcf")
    ax.legend()
    fig.tight_layout(); fig.savefig(FIGURE_DIR / "01_storage_vs_5y_average.png", dpi=150); plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 4.5))
    ax.axhline(0, color="black", linewidth=0.8)
    ax.plot(storage["date"], storage["storage_surplus_5y_bcf"])
    ax.set(title="Storage Surplus / Deficit vs Trailing 5Y Average", ylabel="Bcf")
    fig.tight_layout(); fig.savefig(FIGURE_DIR / "02_storage_surplus_deficit.png", dpi=150); plt.close(fig)

    for number, panel_name, column, title, ylabel, filename in (
        (3, "production", "dry_gas_production", "U.S. Dry Gas Production", "Bcf/day", "03_production_history.png"),
        (4, "lng", "lng_exports", "U.S. LNG Exports", "Bcf/day", "04_lng_exports_history.png"),
    ):
        frame = panels[panel_name]
        fig, ax = plt.subplots(figsize=(10, 4.5))
        ax.plot(frame["period"], frame[column])
        ax.set(title=title, ylabel=ylabel)
        fig.tight_layout(); fig.savefig(FIGURE_DIR / filename, dpi=150); plt.close(fig)

    weather = panels["weather"]
    fig, ax = plt.subplots(figsize=(10, 4.5))
    ax.axhline(0, color="black", linewidth=0.8)
    ax.bar(weather["period"], weather["temperature_anomaly_f"], width=20)
    ax.set(title="Realized CONUS Monthly Temperature Anomaly", ylabel="°F vs 1991-2020")
    fig.tight_layout(); fig.savefig(FIGURE_DIR / "05_weather_anomaly.png", dpi=150); plt.close(fig)

    cftc = panels["cftc"]
    fig, ax = plt.subplots(figsize=(10, 4.5))
    ax.axhline(0, color="black", linewidth=0.8)
    ax.plot(cftc["as_of_date"], cftc["managed_money_net"])
    ax.set(title="CFTC Managed Money Net — NYMEX Natural Gas", ylabel="Contracts")
    fig.tight_layout(); fig.savefig(FIGURE_DIR / "06_cftc_managed_money_net.png", dpi=150); plt.close(fig)

    monthly = seasonality.loc[
        seasonality["bucket_type"].eq("calendar_month") & seasonality["horizon_days"].eq(20)
    ].copy()
    monthly["bucket_numeric"] = pd.to_numeric(monthly["bucket"])
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.bar(monthly["bucket_numeric"], monthly["median_forward_return"])
    ax.set(title="Median NG +20D Return by Calendar Month", xlabel="Month", ylabel="Median return")
    fig.tight_layout(); fig.savefig(FIGURE_DIR / "07_seasonal_forward_returns.png", dpi=150); plt.close(fig)

    heat = evidence.set_index(["variable", "transformation"])[["spearman_5d", "spearman_10d", "spearman_20d"]]
    fig, ax = plt.subplots(figsize=(8, max(5, 0.35 * len(heat))))
    image = ax.imshow(heat.to_numpy(dtype=float), aspect="auto", cmap="coolwarm", vmin=-0.25, vmax=0.25)
    ax.set_yticks(range(len(heat)), [f"{a} | {b}" for a, b in heat.index], fontsize=7)
    ax.set_xticks(range(3), ["+5D", "+10D", "+20D"])
    ax.set_title("Prompt 2 Spearman Relationship Heatmap")
    fig.colorbar(image, ax=ax, label="Spearman rho")
    fig.tight_layout(); fig.savefig(FIGURE_DIR / "08_evidence_heatmap.png", dpi=150); plt.close(fig)

    interaction = interactions.loc[
        interactions["interaction"].eq("Storage × Weather")
        & interactions["horizon_days"].eq(20)
        & interactions["sample_status"].eq("adequate")
    ]
    if not interaction.empty:
        fig, ax = plt.subplots(figsize=(10, 5))
        ax.barh(interaction["cell_definition"], interaction["median_forward_return"])
        ax.set(title="Storage × Weather: Median NG +20D Return", xlabel="Median return")
        fig.tight_layout(); fig.savefig(FIGURE_DIR / "09_storage_weather_interaction.png", dpi=150); plt.close(fig)

    display = snapshot.loc[snapshot["metric"].isin([
        "vs_5y_average", "3m_change", "managed_money_net_percentile",
        "current_month_historical_median_20d"
    ])].copy()
    display["display_value"] = [
        f"{float(value):.1%}" if unit in {"historical_percentile", "return"}
        else f"{float(value):.2f} {unit}"
        for value, unit in zip(display["value"], display["unit"])
    ]
    fig, ax = plt.subplots(figsize=(10, 2.8 + 0.35 * len(display)))
    ax.axis("off")
    table = ax.table(
        cellText=display[["block", "metric", "display_value", "freshness"]].astype(str).values,
        colLabels=["Block", "Metric", "Value", "Freshness"], loc="center"
    )
    table.auto_set_font_size(False); table.set_fontsize(8); table.scale(1, 1.4)
    ax.set_title("Current NG Fundamentals Snapshot (descriptive, no trade label)")
    fig.tight_layout(); fig.savefig(FIGURE_DIR / "10_current_fundamental_dashboard.png", dpi=150); plt.close(fig)


def fmt(value: Any, digits: int = 2) -> str:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return str(value)
    return f"{numeric:.{digits}f}" if np.isfinite(numeric) else "unavailable"


def write_report(
    evidence: pd.DataFrame,
    interactions: pd.DataFrame,
    snapshot: pd.DataFrame,
    panels: dict[str, pd.DataFrame],
) -> None:
    ranked = evidence.assign(abs_rho20=evidence["spearman_20d"].abs()).sort_values("abs_rho20", ascending=False)
    strongest = ranked.head(6)
    evidence_lines = "\n".join(
        f"- {row.variable} ({row.transformation}): status `{row.evidence_status}`, "
        f"rho +20D={fmt(row.spearman_20d, 3)}, q={fmt(row.q_20d, 3)}, N={int(row.n)}; {row.bucket_monotonicity}."
        for row in strongest.itertuples(index=False)
    )
    weak_lines = "\n".join(
        f"- {row.variable} ({row.transformation}): {row.interpretation}"
        for row in evidence.loc[evidence["evidence_status"].eq("weak")].head(8).itertuples(index=False)
    ) or "- None classified weak."
    adequate = interactions.loc[interactions["sample_status"].eq("adequate")].copy()
    adequate["abs_diff"] = adequate["median_difference"].abs()
    interaction_lines = "\n".join(
        f"- {row.interaction}, {row.cell_definition}, +{int(row.horizon_days)}D: N={int(row.n)}, "
        f"median={row.median_forward_return:.2%}, difference vs unconditional={row.median_difference:.2%}."
        for row in adequate.sort_values("abs_diff", ascending=False).head(8).itertuples(index=False)
    ) or "- No interaction cell met the predefined minimum N."

    def snapshot_line(block: str, metric: str) -> str:
        row = snapshot.loc[snapshot["block"].eq(block) & snapshot["metric"].eq(metric)].iloc[0]
        return f"{fmt(row.value)} {row.unit} (observation {row.observation_date}, {row.freshness}; {row.notes})"

    storage = panels["storage"]
    weather = panels["weather"]
    report = f"""# Prompt 2 — Natural Gas Fundamentals, Weather, Positioning, and Seasonality

## 1. Objective

Build a compact NG-specific physical and contextual evidence layer for Prompt 3. This report is descriptive and does not issue the final trade recommendation.

## 2. Prompt 1 continuity

Prompt 1 commit `dd02e2a8b9d0a4fe9521d794a8ae96e0f08d6cdb`, `handoff_prompt1.json`, and `ng_evidence_table.csv` are upstream inputs. The frozen Macro Regime was consumed without refit or relabeling. Historical tests end on 2025-12-31; 2026 observations are current/OOS context only.

## 3. Data sources

- EIA v2 and repository-versioned EIA data: Lower 48 storage, dry production, LNG exports, Henry Hub spot, and historical C1-C4.
- NOAA NCEI: realized CONUS monthly average temperature and 1991-2020 anomaly.
- NOAA/NWS: current seven-day point forecasts for five consuming-region proxies and current Gulf-state alerts.
- NOAA/CPC: current ENSO Diagnostic Discussion.
- CFTC Public Reporting: Disaggregated Futures Only, Natural Gas NYMEX 023651.
- Prompt 1 Yahoo NG continuous futures auxiliary target panel; it is not authoritative CME settlement history.

## 4. Storage

The panel has {len(storage):,} weekly observations from {storage.date.min().date()} through {storage.date.max().date()}. Surplus is storage minus the trailing same-week five-year average; negative four-week surplus change means tightening and positive means loosening. Current state: {snapshot_line('storage', 'working_gas')}; versus five-year average: {snapshot_line('storage', 'vs_5y_average')}; four-week change: {snapshot_line('storage', 'surplus_change_4w')}.

## 5. Production

Monthly dry production is converted from total MMcf to average Bcf/day without daily pseudo-replication. Current state: {snapshot_line('production', 'dry_gas_production')}; three-month change: {snapshot_line('production', '3m_change')}.

## 6. LNG

Monthly U.S. LNG exports remain aggregate, not terminal-level. Current state: {snapshot_line('lng', 'lng_exports')}; three-month change: {snapshot_line('lng', '3m_change')}.

## 7. Global LNG context

PARTIAL. No reliable compact official historical Europe/Asia or TTF/JKM series was acquired without expanding scope. No substitute was fabricated. Prompt 3 should collect fresh external LNG demand, terminal, and price intelligence.

## 8. Weather

Historical weather contains {len(weather):,} realized monthly CONUS observations through {weather.period.max().date()}. The area-weighted temperature anomaly is official; HDD/CDD fields are documented proxies derived from the monthly national mean, not official population-weighted degree days and not historical forecasts. Current weather is a separate five-city NWS seven-day forecast dataset. Structured 8-14 day probabilities remain PARTIAL.

## 9. ENSO / climate context

Current state: {snapshot_line('enso', 'current_state')}. This is seasonal climate context only, not a standalone signal.

## 10. Atlantic / Gulf event risk

Current state: {snapshot_line('gulf_event_risk', 'active_tropical_alerts')}. The alert screen is event context, not a historical hurricane model.

## 11. CFTC

Current Managed Money net: {snapshot_line('cftc', 'managed_money_net')}; historical percentile: {snapshot_line('cftc', 'managed_money_net_percentile')}; four-week change: {snapshot_line('cftc', 'managed_money_net_4w_change')}. Positioning is treated as crowding/risk context rather than a mechanical directional signal.

## 12. Seasonality

Current phase: {snapshot_line('seasonality', 'current_phase')}. October +20D historical median: {snapshot_line('seasonality', 'current_month_historical_median_20d')}. Full N, tails, positive rate, and path-extrema medians are in `ng_seasonality.csv`; wide dispersion should not be hidden by averages.

## 13. Curve

Henry Hub spot: {snapshot_line('curve', 'henry_hub_spot')}. Historical C1-C4 spreads are supported only through 2024-04-05. The current curve is PARTIAL and explicitly deferred to Prompt 3.

## 14. Interaction analysis

{interaction_lines}

Interaction cells below N=20 are marked descriptive/insufficient. Cross-frequency interactions use one storage release as the observation unit.

## 15. Most usable fundamental relationships

{evidence_lines}

Classification considers sample size, FDR, horizon consistency, bucket shape, materiality, and split-sample direction. Statistical significance is not equated with economic importance.

## 16. Weak / unstable relationships

{weak_lines}

## 17. Current NG-specific state

See `ng_current_fundamental_snapshot.csv`. Every row includes observation date, collection date, source, and freshness. The snapshot remains descriptive and has no aggregate trade label.

## 18. Important limitations

- Monthly production/LNG release dates are approximated as the end of the second following month.
- Storage five-year averages are trailing same-ISO-week calculations from available repository history, not EIA's separately published five-year average product.
- Historical weather is realized and area-weighted; it is not a historical forecast-vintage backtest.
- Forward returns use Prompt 1's Yahoo continuous futures auxiliary series and can contain roll artifacts.
- Overlapping forward-return horizons create dependence; findings are association, not causation.
- Current curve, structured 8-14 day weather, and global LNG context remain partial.

## 19. What Prompt 3 must investigate next

Refresh the latest EIA storage release and consensus, production/STEO, LNG terminal outages and ramp-ups, weather and HDD/CDD forecast revisions, ENSO changes, Gulf risks, Europe/Asia LNG and TTF/JKM context, analyst outlooks, the live Henry Hub curve, options volatility/skew, major news, and observed price reactions.
"""
    REPORT_PATH.write_text(report, encoding="utf-8")


def write_handoff(
    evidence: pd.DataFrame,
    interactions: pd.DataFrame,
    snapshot: pd.DataFrame,
    panels: dict[str, pd.DataFrame],
    enso: pd.DataFrame,
    gulf: pd.DataFrame,
) -> None:
    ranked = evidence.assign(abs_rho20=evidence["spearman_20d"].abs()).sort_values("abs_rho20", ascending=False)
    strongest = ranked.head(6)[
        ["block", "variable", "transformation", "spearman_20d", "q_20d", "evidence_status", "interpretation"]
    ].replace({np.nan: None}).to_dict("records")
    weak = evidence.loc[evidence["evidence_status"].eq("weak"), [
        "block", "variable", "transformation", "interpretation"
    ]].head(10).to_dict("records")
    important = interactions.loc[
        interactions["sample_status"].eq("adequate")
    ].assign(abs_diff=lambda frame: frame["median_difference"].abs()).sort_values("abs_diff", ascending=False).head(8)
    important_records = important.drop(columns="abs_diff").replace({np.nan: None}).to_dict("records")

    def block_rows(block: str) -> list[dict[str, Any]]:
        return snapshot.loc[snapshot["block"].eq(block)].replace({np.nan: None}).to_dict("records")

    handoff = {
        "project": "CME Financial Market Analysis — Natural Gas research",
        "phase": "Prompt 2 of 3 — NG fundamentals, weather, positioning, and seasonality",
        "branch": "NG-Analysis",
        "base_commit": "dd02e2a8b9d0a4fe9521d794a8ae96e0f08d6cdb",
        "final_commit": None,
        "prompt1_handoff_reference": "analysis/ng/handoff_prompt1.json",
        "completed_modules": ["storage", "production", "U.S. LNG exports", "historical realized weather proxy", "current 7-day weather", "ENSO context", "Gulf alert screen", "CFTC positioning", "seasonality", "historical curve", "relationships", "limited interactions", "current snapshot"],
        "partial_modules": ["global LNG context", "current Henry Hub curve", "structured 8-14 day weather", "official population-weighted historical HDD/CDD"],
        "blocked_modules": [],
        "data_sources": ["EIA v2", "repository EIA extracts", "NOAA NCEI", "NOAA/NWS API", "NOAA/CPC", "CFTC Public Reporting", "Prompt 1 NG targets and frozen macro outputs"],
        "freshness_dates": {
            "storage": str(panels["storage"]["date"].max().date()),
            "production": str(panels["production"]["observation_period_end"].max().date()),
            "lng": str(panels["lng"]["observation_period_end"].max().date()),
            "weather_historical": str(panels["weather"]["observation_period_end"].max().date()),
            "weather_current_collection": str(COLLECTION_DATE.date()),
            "cftc": str(panels["cftc"]["as_of_date"].max().date()),
            "curve_historical": str(panels["curve"]["date"].max().date()),
        },
        "historical_sample": "2009-11-01 through 2025-12-31; forward paths ending after cutoff excluded",
        "current_snapshot_date": str(COLLECTION_DATE.date()),
        "strongest_fundamental_evidence": strongest,
        "weak_evidence": weak,
        "important_interactions": important_records,
        "current_storage_state": block_rows("storage"),
        "current_production_state": block_rows("production"),
        "current_lng_state": block_rows("lng"),
        "current_global_lng_context": block_rows("global_lng_context"),
        "current_weather_state": block_rows("weather"),
        "current_enso_state": enso.replace({np.nan: None}).to_dict("records"),
        "current_atlantic_gulf_event_risk": gulf.replace({np.nan: None}).to_dict("records"),
        "current_cftc_state": block_rows("cftc"),
        "current_seasonality_state": block_rows("seasonality"),
        "curve_status": block_rows("curve"),
        "key_limitations": [
            "Realized monthly area-weighted temperature proxy is not a forecast-vintage or official population-weighted HDD/CDD history.",
            "Monthly production and LNG availability dates are approximated.",
            "EIA historical futures C1-C4 stop on 2024-04-05; no current curve was fabricated.",
            "Global LNG context is partial; no TTF/JKM or Europe/Asia substitute was fabricated.",
            "Prompt 1 Yahoo continuous NG targets are auxiliary, not authoritative CME settlements.",
        ],
        "PROMPT 3 CURRENT INTELLIGENCE TODO": [
            "latest EIA storage release and consensus", "latest production outlook", "latest EIA STEO",
            "LNG terminal outages/ramp-ups", "latest weather forecast revisions",
            "newest HDD/CDD forecast revisions", "current ENSO updates if materially changed",
            "Atlantic/Gulf storm risk if relevant", "current Europe/Asia LNG conditions",
            "TTF/JKM or appropriate global LNG pricing context", "analyst / bank NG outlooks",
            "current Henry Hub futures curve", "options implied volatility / skew if available",
            "current major NG news", "actual market reaction to recent fundamental/weather information",
        ],
    }
    HANDOFF_PATH.write_text(json.dumps(handoff, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")


def main() -> None:
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    targets = pd.read_csv(PROJECT_ROOT / "analysis" / "results" / "ng" / "part1" / "ng_target_panel.csv")

    storage_fresh = fetch_eia_series("natural-gas/stor/wkly", "NW2_EPG0_SWO_R48_BCF", "weekly", "2026-01-01")
    production_fresh = fetch_eia_series("natural-gas/prod/sum", "N9070US2", "monthly", "2026-01")
    lng_fresh = fetch_eia_series("natural-gas/move/expc", "N9133US2", "monthly", "2026-01")
    spot_fresh = fetch_eia_series("natural-gas/pri/fut", "RNGWHHD", "daily", "2026-01-01")
    storage_raw = refresh_existing(PROJECT_ROOT / "data/raw/eia/NG.NW2_EPG0_SWO_R48_BCF.W.csv", storage_fresh)
    production_raw = refresh_existing(PROJECT_ROOT / "data/raw/eia/NG.N9070US2.M.csv", production_fresh)
    lng_raw = refresh_existing(PROJECT_ROOT / "data/raw/eia/NG.N9133US2.M.csv", lng_fresh)
    spot_raw = refresh_existing(PROJECT_ROOT / "data/raw/eia/NG.RNGWHHD.D.csv", spot_fresh)

    weather_raw = fetch_noaa_monthly_weather()
    current_weather = fetch_current_weather()
    enso = fetch_enso()
    gulf = fetch_gulf_risk()
    cftc_existing = pd.read_csv(PROJECT_ROOT / "data/raw/cftc/disaggregated/NG_023651.csv", encoding="utf-8-sig", low_memory=False)
    cftc_raw = merge_cftc(cftc_existing, fetch_latest_cftc())

    panels: dict[str, pd.DataFrame] = {
        "storage": build_storage_panel(storage_raw, targets),
        "production": build_monthly_flow_panel(production_raw, targets, "dry_gas_production", "EIA U.S. Dry Natural Gas Production N9070US2"),
        "lng": build_monthly_flow_panel(lng_raw, targets, "lng_exports", "EIA Liquefied U.S. Natural Gas Exports N9133US2"),
        "weather": build_weather_panel(weather_raw, targets),
        "cftc": build_cftc_panel(cftc_raw, targets),
        "curve": build_curve_panel(
            {
                contract: pd.read_csv(PROJECT_ROOT / f"data/raw/eia/NG.RNGC{index}.D.csv", encoding="utf-8-sig")
                for index, contract in enumerate(("c1", "c2", "c3", "c4"), start=1)
            },
            targets,
        ),
    }
    validate_no_pseudo_replication(panels)
    validate_weather_separation(panels["weather"], current_weather)

    seasonality = build_seasonality(targets)
    specs = default_specs()
    relationships = run_relationships(panels, specs)
    buckets = run_bucket_analysis(panels, specs)
    interactions = build_interactions(panels)
    evidence = build_evidence_table(relationships, buckets, panels, specs)

    spot_panel = spot_raw[["date", "value"]].copy()
    spot_panel["date"] = pd.to_datetime(spot_panel["date"], errors="coerce")
    spot_panel["value"] = pd.to_numeric(spot_panel["value"], errors="coerce")
    spot_panel = spot_panel.dropna()
    snapshot = build_snapshot(panels, current_weather, enso, gulf, seasonality, spot_panel)

    outputs = {
        "ng_storage_panel.csv": panels["storage"],
        "ng_production_panel.csv": panels["production"],
        "ng_lng_panel.csv": panels["lng"],
        "ng_weather_historical.csv": panels["weather"],
        "ng_weather_current.csv": current_weather,
        "ng_cftc_panel.csv": panels["cftc"],
        "ng_seasonality.csv": seasonality,
        "ng_curve_panel.csv": panels["curve"],
        "ng_fundamental_relationships.csv": relationships,
        "ng_fundamental_bucket_analysis.csv": buckets,
        "ng_interaction_analysis.csv": interactions,
        "ng_current_fundamental_snapshot.csv": snapshot,
        "ng_fundamental_evidence_table.csv": evidence,
        "ng_enso_current.csv": enso,
        "ng_gulf_event_risk_current.csv": gulf,
    }
    for filename, frame in outputs.items():
        frame.to_csv(RESULT_DIR / filename, index=False)

    create_figures(panels, evidence, seasonality, interactions, snapshot)
    write_report(evidence, interactions, snapshot, panels)
    write_handoff(evidence, interactions, snapshot, panels, enso, gulf)

    print(f"output_dir={RESULT_DIR}")
    print(f"storage_freshness={panels['storage']['date'].max().date()}")
    print(f"production_freshness={panels['production']['observation_period_end'].max().date()}")
    print(f"lng_freshness={panels['lng']['observation_period_end'].max().date()}")
    print(f"cftc_freshness={panels['cftc']['as_of_date'].max().date()}")
    print(f"evidence_rows={len(evidence)}")
    print(f"interaction_rows={len(interactions)}")


if __name__ == "__main__":
    main()
