"""Frozen-model verification and causal extensions after the frozen endpoint."""
from __future__ import annotations

import contextlib
from datetime import date
import hashlib
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar
from pandas.tseries.offsets import CustomBusinessDay

from src.dashboard.common import ROOT, read_table, save_json, save_table, utc_now, completed_cutoff
from src.operations.manual_inputs import nth_us_business_day
from src.operations.regime_pipeline import (
    _load_script, build_views, load_config, load_frozen_reference, RegimePipelineError,
)

BUSINESS_DAY = CustomBusinessDay(calendar=USFederalHolidayCalendar())


def calculate(daily: pd.DataFrame, config, target_year: int) -> dict:
    features_module = _load_script("dashboard_features", "build_offline_feature_library.py")
    final = _load_script("dashboard_final", "build_offline_final_regime.py")
    release = _load_script("dashboard_release", "build_offline_release_aware_views.py")
    monthly = release.build_period_snapshot(daily.reset_index(), "M").set_index("AsOf_Date").drop(columns="Period_End")
    features, registry, _, _ = features_module.build_feature_library(daily, monthly)
    _, market, _ = features_module.run_feature_qa(features, registry)
    final.TRAIN_END = pd.Timestamp(config.baseline["sample"]["calibration_end"])
    final.TARGET_YEAR = target_year
    treasury = final.build_treasury_factors(features)
    macro_result = final.build_macro_state(features, treasury["yield_macro_factors"])
    stat_result = final.build_statistical_state(features, treasury["yield_macro_factors"])
    km, model, train, _ = final.build_kmeans(stat_result["statistical_state"])
    regime, _ = final.build_final_regime(features, market, macro_result["macro_state"], km)
    if features.shape[1] != config.raw["model"]["expected_features"] or len(train) != config.raw["model"]["expected_calibration_observations"]:
        raise RegimePipelineError("동결 모델 차원 또는 학습 표본 불일치")
    return {"regime": regime, "macro": macro_result["macro_state"], "train": train,
            "features": features, "statistical": stat_result["statistical_state"], "model": model,
            "treasury": treasury, "macro_result": macro_result, "stat_result": stat_result,
            "final_module": final}


def prepare_baseline(config: dict) -> dict:
    """Reproduce actual numeric expectations, not just the calibration row count."""
    baseline_dir = config["cache_root"] / "baseline"
    baseline_dir.mkdir(parents=True, exist_ok=True)
    ops = load_config(config["regime_config"])
    snapshot = pd.Timestamp(ops.baseline["source"]["snapshot_date"])
    with (baseline_dir / "verification.log").open("w", encoding="utf-8") as log, contextlib.redirect_stdout(log):
        reference = load_frozen_reference(ops)
        calendar = pd.read_parquet(ops.paths["frozen_calendar"])
        aware, daily, _ = build_views(reference, calendar, effective_date=snapshot.date())
        result = calculate(daily, ops, snapshot.year)
        result["final_module"].validate_expected_snapshot(result["regime"], result["macro"])
    for name in ("regime", "macro", "train", "features", "statistical"):
        save_table(result[name].reset_index(), baseline_dir / name)
    save_table(aware, baseline_dir / "input_audit")
    save_table(daily.reset_index(), baseline_dir / "daily")
    # Each bootstrap verifies the pinned expected outputs before publishing success.
    save_json({"status": "verified", "snapshot": str(snapshot.date()), "verified_at": utc_now(),
        "final_regime": result["regime"].iloc[-1]["Final_Regime"],
        "final_confidence": float(result["regime"].iloc[-1]["Final_Confidence"]),
        "calibration_rows": len(result["train"]), "features": result["features"].shape[1],
        "note": "재현 기준선이며 과거 실시간 예측 기록이 아님"}, baseline_dir / "verification.json")
    result.update({"daily": daily, "aware": aware, "ops": ops, "snapshot": snapshot})
    return result


def vintage_value(releases: pd.DataFrame, item: dict, cutoff: pd.Timestamp) -> tuple[float, pd.Timestamp, pd.Timestamp]:
    """Latest reference period using only vintages known on the requested date.

    Reindex by actual months/quarters/weeks before calculating changes, so a
    missing reference month can never turn a 13-month change into a YoY value.
    """
    frame = releases.copy()
    for column in ("date", "realtime_start"):
        frame[column] = pd.to_datetime(frame[column], errors="coerce")
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    frame = frame.loc[(frame.realtime_start <= cutoff) & (frame.date <= cutoff)]
    if "realtime_end" in frame:
        # 9999-12-31 is outside pandas datetime64[ns]; lexicographic ISO is safe.
        frame = frame.loc[frame.realtime_end.astype(str) >= cutoff.strftime("%Y-%m-%d")]
    frame = frame.sort_values(["date", "realtime_start"]).drop_duplicates("date", keep="last")
    if frame.empty:
        raise RegimePipelineError(f"{item['symbol']}: 해당 시점 빈티지 없음")
    freq = item["frequency"]
    if freq == "W":
        series = frame.set_index("date")["value"].asfreq("7D")
    else:
        series = frame.set_index(pd.PeriodIndex(frame.date, freq=freq))["value"]
        series = series.reindex(pd.period_range(series.index.min(), series.index.max(), freq=freq))
    if item.get("transform") == "yoy":
        values = series / series.shift(int(item["periods"])) - 1
    elif item.get("transform") == "ma4":
        values = series.rolling(4, min_periods=4).mean()
    else:
        values = series
    # Do not silently backfill the latest missing transformed observation.
    value = float(values.iloc[-1])
    refdate = frame.date.max()
    if freq == "Q":
        refdate = refdate.to_period("Q").end_time.normalize()
    # The current value may depend on a revised denominator/previous week.
    if item.get("transform") == "yoy":
        relevant = frame.date.dt.to_period(freq).isin([series.index[-1], series.index[-1] - int(item["periods"])])
    elif item.get("transform") == "ma4":
        relevant = frame.date.isin(series.index[-4:])
    else:
        relevant = frame.date == frame.date.max()
    availability = frame.loc[relevant, "realtime_start"].max()
    return value, refdate, availability


def validate_refresh(config: dict, status: pd.DataFrame, vintage_status: pd.DataFrame, as_of: date) -> None:
    required = {k for k, item in config["sources"].items() if item.get("model")}
    if len(required) != 31:
        raise RegimePipelineError(f"모델 입력 설정이 31개가 아님: {len(required)}")
    if status.series_id.duplicated().any() or not required.issubset(set(status.series_id)):
        raise RegimePipelineError("31개 모델 입력 상태 누락/중복")
    chosen = status.loc[status.series_id.isin(required)]
    bad = chosen.loc[(chosen.status != "ok") | (chosen.as_of != str(as_of)), "series_id"].tolist()
    symbols = {v["symbol"] for v in config["sources"].values() if v.get("model") and v.get("frequency", "D") != "D" and v["provider"] == "fred"}
    if vintage_status.empty or not symbols.issubset(set(vintage_status.series_id)):
        raise RegimePipelineError("모델용 ALFRED 빈티지 누락")
    bad_v = vintage_status.loc[vintage_status.series_id.isin(symbols) & ((vintage_status.status != "ok") | (vintage_status.as_of != str(as_of))), "series_id"].tolist()
    if bad or bad_v:
        raise RegimePipelineError(f"갱신 차단: 지표 {bad}; ALFRED {bad_v}")


def extend_daily(config: dict, run_dir: Path, baseline: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    daily = baseline["daily"]
    anchor = read_table(run_dir / "series/NQ").dropna(subset=["value"])
    days = pd.DatetimeIndex(pd.to_datetime(anchor.date)).sort_values()
    days = days[days > baseline["snapshot"]]
    if days.empty:
        raise RegimePipelineError("기준선 이후 완료된 나스닥 일봉 없음")
    extension = pd.DataFrame(index=days, columns=daily.columns, dtype=float)
    audit = []
    for key, item in config["sources"].items():
        target = item.get("model")
        if not target:
            continue
        frame = read_table(run_dir / "series" / key)
        frame["date"] = pd.to_datetime(frame["date"])
        frequency = item.get("frequency", "D")
        if frequency == "D":
            observed = frame.dropna(subset=["value"])[["date", "value"]].copy()
            observed["available"] = observed.date
            if key == "DFF":
                observed["available"] = observed.date.apply(lambda d: d + BUSINESS_DAY)
            joined = pd.merge_asof(pd.DataFrame({"as_of": days}), observed.sort_values("available"), left_on="as_of", right_on="available", direction="backward")
            for row in joined.itertuples():
                extension.loc[row.as_of, target] = row.value
                audit.append({"as_of": row.as_of, "Series": target, "Reference_Date": row.date,
                    "Available_Date_Final": row.available, "Value": row.value, "Source": item["provider"], "method": "EOD"})
        elif item["provider"] == "manual":
            ordinal = 1 if key == "ISM_MFG" else 3
            frame["available"] = frame.date.apply(lambda d: pd.Timestamp(nth_us_business_day(d.to_period("M") + 1, ordinal)))
            for day in days:
                eligible = frame.loc[(frame.available <= day) & frame.value.notna()].sort_values("date")
                if eligible.empty:
                    raise RegimePipelineError(f"{key}: 해당 날짜까지 발표된 값 없음")
                row = eligible.iloc[-1]
                extension.loc[day, target] = row.value
                audit.append({"as_of": day, "Series": target, "Reference_Date": row.date,
                    "Available_Date_Final": row.available, "Value": row.value, "Source": "manual", "method": "ISM business-day convention"})
        else:
            vintages = read_table(run_dir / "vintages" / item["symbol"])
            for day in days:
                value, ref, available = vintage_value(vintages, item, day)
                extension.loc[day, target] = value
                audit.append({"as_of": day, "Series": target, "Reference_Date": ref,
                    "Available_Date_Final": available, "Value": value, "Source": "ALFRED", "method": "vintage <= as_of, same-vintage denominator"})
    if extension.iloc[-1].isna().any() or not np.isfinite(extension.iloc[-1]).all():
        missing = extension.columns[~np.isfinite(extension.iloc[-1])].tolist()
        raise RegimePipelineError(f"최신 모델 입력 결측: {missing}")
    extension.index.name = daily.index.name
    return pd.concat([daily, extension]), pd.DataFrame(audit)


def run_model(config: dict, run_dir: Path, as_of: date, status: pd.DataFrame, vintage_status: pd.DataFrame, *, kind="provisional") -> dict:
    validate_refresh(config, status, vintage_status, as_of)
    baseline = prepare_baseline(config)
    daily, audit = extend_daily(config, run_dir, baseline)
    with (run_dir / "regime_calculation.log").open("w", encoding="utf-8") as log, contextlib.redirect_stdout(log):
        result = calculate(daily, baseline["ops"], daily.index.max().year)
    # Comparing the full pre-calibration feature matrix catches more than row counts.
    end = pd.Timestamp(baseline["ops"].baseline["sample"]["calibration_end"])
    pd.testing.assert_frame_equal(result["features"].loc[:end], baseline["features"].loc[:end], check_exact=False, atol=1e-12, rtol=1e-12)
    pd.testing.assert_frame_equal(result["train"], baseline["train"], check_exact=False, atol=1e-10, rtol=1e-10)
    regime = result["regime"].copy()
    effective = regime.index.max()
    regime["Data_Status"] = "Completed_Month"
    if completed_cutoff(as_of) < effective.to_period("M").end_time.date():
        regime.loc[effective, "Data_Status"] = "Partial_Month_Snapshot"
    for name, frame in {"history": regime, "macro": result["macro"], "daily": daily}.items():
        save_table(frame.reset_index(), run_dir / "regime" / name)
    save_table(audit, run_dir / "regime/input_audit")
    save_table(regime.tail(1).reset_index(), run_dir / "regime/recorded_signal")
    joblib.dump({k: result[k] for k in ("model", "treasury", "macro_result", "stat_result")}, run_dir / "regime/fitted_state.joblib")
    summary = {"status": "ok", "effective_date": str(effective.date()), "requested_as_of": str(as_of),
        "recorded_at": utc_now(), "kind": kind, "run_id": run_dir.name,
        "baseline_id": baseline["ops"].baseline["baseline_id"], "baseline_verified": True,
        "calibration_rows": len(result["train"]), "training_unchanged": True,
        "calibration_sha256": hashlib.sha256(pd.util.hash_pandas_object(result["train"], index=True).values.tobytes()).hexdigest(),
        "latest": regime.iloc[-1].to_dict(),
        "history_note": "월별 재구성은 실시간 사전기록이 아님. recorded_signal만 이번 실행 당시 기록."}
    save_json(summary, run_dir / "regime/summary.json")
    return summary
