"""Display calculations: no interpolation, future rows, or mixed-date ratios."""
from __future__ import annotations

from datetime import date, timedelta
import numpy as np
import pandas as pd

from src.dashboard.common import read_json, read_table
from src.dashboard.data import seed_source, source_health


def ratio_series(numerator: pd.DataFrame, denominator: pd.DataFrame, *, raw=False) -> pd.DataFrame:
    def shape(frame, name):
        column = "raw_close" if raw and "raw_close" in frame else "value"
        return frame[["date", column]].rename(columns={column: name}).dropna()
    if numerator.empty or denominator.empty:
        return pd.DataFrame(columns=["date", "value", "numerator", "denominator"])
    frame = shape(numerator, "numerator").merge(shape(denominator, "denominator"), on="date", how="inner", validate="one_to_one")
    frame = frame.loc[frame.denominator != 0].copy()
    frame["value"] = frame.numerator / frame.denominator
    return frame.sort_values("date").reset_index(drop=True)


def snapshot(frame: pd.DataFrame, item: dict, as_of: date, *, minimum=180, max_gap=4) -> dict:
    frame = frame.copy()
    frame["date"] = pd.to_datetime(frame["date"])
    values = frame.loc[(frame.date <= pd.Timestamp(as_of)) & frame.value.notna()].sort_values("date")
    result = {"value": np.nan, "date": None, "daily": np.nan, "weekly": np.nan, "weekly_pct": np.nan,
              "daily_base": None, "weekly_base": None, "percentile": np.nan, "stress_percentile": np.nan,
              "percentile_n": 0, "sparkline": []}
    if values.empty:
        return result
    latest = values.iloc[-1]
    result.update(value=float(latest.value), date=latest.date)

    def change(previous):
        diff = float(latest.value - previous.value)
        if item["change"] == "bp":
            return diff * 100
        if item["change"] == "percent":
            # Percent change across zero/negative prices is not economically comparable.
            return (float(latest.value / previous.value) - 1) * 100 if previous.value > 0 and latest.value > 0 else np.nan
        return diff

    if item.get("frequency", "D") == "D":
        previous = values.loc[values.date < latest.date]
        if not previous.empty and (latest.date - previous.iloc[-1].date).days <= max_gap:
            result.update(daily=change(previous.iloc[-1]), daily_base=previous.iloc[-1].date)
        target = pd.Timestamp(latest.date.to_pydatetime() - timedelta(days=7))
        previous = values.loc[values.date <= target]
        if not previous.empty and (target - previous.iloc[-1].date).days <= max_gap:
            row = previous.iloc[-1]
            result.update(weekly=change(row), weekly_base=row.date)
            result["weekly_pct"] = (latest.value / row.value - 1) * 100 if row.value > 0 and latest.value > 0 else np.nan
    window = values.loc[values.date > latest.date - pd.DateOffset(years=1)]
    result["percentile_n"] = len(window)
    result["sparkline"] = window.value.astype(float).tolist()
    if len(window) >= minimum and item.get("frequency", "D") == "D":
        p = ((window.value < latest.value).sum() + 0.5 * (window.value == latest.value).sum()) / len(window) * 100
        result["percentile"] = p
        if item.get("stress"):
            result["stress_percentile"] = p if item["stress"] == "high" else 100 - p
    return result


def load_bundle(config: dict, run_id: str | None = None, *, raw_ratios=False) -> tuple[dict, dict, dict]:
    cache = config["cache_root"]
    pointer = read_json(cache / "latest.json", {})
    run_id = run_id or pointer.get("run_id")
    run_dir = cache / "runs" / run_id if run_id else None
    status = read_table(run_dir / "status") if run_dir else pd.DataFrame()
    statuses = status.set_index("series_id").to_dict("index") if not status.empty else {}
    series, definitions = {}, dict(config["sources"])
    for key, item in config["sources"].items():
        frame = read_table(run_dir / "series" / key) if run_dir else pd.DataFrame()
        if frame.empty and config.get("mode") != "viewer":
            frame = seed_source(config, item)
        frame["date"] = pd.to_datetime(frame["date"])
        series[key] = frame
        statuses.setdefault(key, {"status": "not_refreshed", "message": "저장 자료 열람; 현재 갱신 확인 전", "provider": item["provider"], "collected_at": "", "source_url": ""})
    for key, item in config["ratios"].items():
        series[key] = ratio_series(series[item["numerator"]], series[item["denominator"]], raw=raw_ratios)
        definitions[key] = {**item, "provider": "derived", "frequency": "D"}
        component_status = [statuses[c]["status"] for c in (item["numerator"], item["denominator"])]
        statuses[key] = {"status": "ok" if all(s == "ok" for s in component_status) else "component_issue",
            "message": " / ".join(f"{c}: {statuses[c]['status']}" for c in (item["numerator"], item["denominator"])),
            "provider": " + ".join(dict.fromkeys(statuses[c]["provider"] for c in (item["numerator"], item["denominator"]))),
            "collected_at": min(str(statuses[c].get("collected_at", "")) for c in (item["numerator"], item["denominator"])),
            "source_url": ""}
    return series, definitions, statuses


def overview(config: dict, series: dict, definitions: dict, statuses: dict, as_of: date) -> tuple[pd.DataFrame, dict]:
    rows, details = [], {}
    for key, item in definitions.items():
        metric = snapshot(series[key], item, as_of, minimum=config["percentile_min_daily_observations"], max_gap=config["weekly_comparison_max_gap_days"])
        health, message = source_health(series[key], item, as_of)
        state = statuses[key]["status"]
        if state == "ok":
            state = health
        metric.update(status=state, message=message or statuses[key].get("message", ""))
        details[key] = metric
        unit = "bp" if item["change"] == "bp" else ("%" if item["change"] == "percent" else item["unit"])
        rows.append({"id": key, "지표": item["name"], "현재값": metric["value"], "단위": item["unit"],
            "일간 변화": metric["daily"], "주간 변화": metric["weekly"], "변화 단위": unit,
            "1년 백분위": metric["percentile"], "1년 추이": metric["sparkline"],
            "기준일": metric["date"].strftime("%Y-%m-%d") if metric["date"] is not None else "—",
            "상태": state, "출처": statuses[key]["provider"], "분류": item["group"]})
    return pd.DataFrame(rows), details


def yield_curve(series: dict, definitions: dict, as_of: date) -> pd.DataFrame:
    selected = {key: item for key, item in definitions.items() if "maturity" in item}
    if not selected:
        return pd.DataFrame()
    frames = [series[key].set_index("date").value.rename(key) for key in selected]
    common = pd.concat(frames, axis=1, join="inner").dropna()
    rows = []
    for label, offset in (("선택일", 0), ("1주 전", 7), ("1개월 전", 30)):
        cutoff = pd.Timestamp(as_of - timedelta(days=offset))
        subset = common.loc[common.index <= cutoff]
        if subset.empty or (cutoff - subset.index[-1]).days > 7:
            continue
        row = subset.iloc[-1]
        for key, item in selected.items():
            rows.append({"기간": label, "date": subset.index[-1], "만기(년)": item["maturity"], "금리(%)": row[key]})
    return pd.DataFrame(rows)
