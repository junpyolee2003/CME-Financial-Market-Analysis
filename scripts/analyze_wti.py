"""Generate an offline, reproducible first WTI report from pinned public inputs."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analysis.conditional_returns import compute_forward_observations, summarize_distributions, summarize_roll_sensitivity
from src.analysis.wti import (dated_values, daily_price_diagnostics, episode_uncertainty, temporal_sensitivity,
                              seasonal_inventory, cot_position_context, historical_curve, macro_change_correlations)

NAMES = {"All": "전체", "Reflation_Recovery": "회복·리플레이션", "Disinflationary_Slowdown": "물가 안정·성장 둔화",
         "High_Inflation_Slowdown": "고물가·성장 둔화", "Overheating_Late_Expansion": "과열·확장 후반"}
COLORS = {"Reflation_Recovery": "#38bdf8", "Disinflationary_Slowdown": "#4ade80",
          "High_Inflation_Slowdown": "#fb7185", "Overheating_Late_Expansion": "#fbbf24"}
EIA_URL = "https://www.eia.gov/petroleum/supply/weekly/schedule.php"
COT_URL = "https://www.cftc.gov/MarketReports/CommitmentsofTraders/ReleaseSchedule/index.htm"
COT_NOTES = "https://www.cftc.gov/MarketReports/CommitmentsofTraders/DisaggregatedExplanatoryNotes/index.htm"
NEGATIVE_URL = "https://www.eia.gov/TODAYINENERGY/detail.php?id=43495"


def table(frame: pd.DataFrame) -> str:
    def cell(value):
        return "—" if pd.isna(value) else str(value).replace("|", "/").replace("\n", " ")
    return "| " + " | ".join(frame.columns) + " |\n| " + " | ".join("---" for _ in frame.columns) + " |\n" + "\n".join(
        "| " + " | ".join(cell(v) for v in row) + " |" for row in frame.itertuples(index=False, name=None))


def pct(value, digits=2):
    return "—" if pd.isna(value) else f"{100 * value:+.{digits}f}%"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/wti_analysis_v1.yaml")
    args = parser.parse_args()
    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8-sig"))
    as_of = pd.Timestamp(cfg["as_of"])
    outdir, snap = ROOT / cfg["output_dir"], ROOT / cfg["snapshot_dir"]
    outdir.mkdir(parents=True, exist_ok=True)
    used: dict[Path, tuple[str, str, str]] = {}

    def read(path, key, units=""):
        p = ROOT / path
        frame = pd.read_csv(p, encoding="utf-8-sig", dtype={"CFTC_Contract_Market_Code": "string"})
        used[p] = (key, units, hashlib.sha256(p.read_bytes()).hexdigest())
        return frame

    def save(frame, stem):
        frame.to_csv(outdir / f"{stem}.csv", index=False, encoding="utf-8-sig", date_format="%Y-%m-%d")

    snapshot_manifest = json.loads((snap / "provenance.json").read_text(encoding="utf-8"))
    for item in snapshot_manifest["files"]:
        if hashlib.sha256((ROOT / item["snapshot_path"]).read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError("Pinned snapshot hash mismatch")
    regimes = read(cfg["regimes"], "frozen_monthly_regimes")
    regimes["date"] = pd.to_datetime(regimes.date, errors="raise")
    prices = read(cfg["prices"], "CL_frozen_baseline", "USD/barrel")
    prices = prices.loc[pd.to_datetime(prices.date).le(as_of)].copy()
    return_flags = read(cfg["return_flags"], "return_flags")
    volume_flags = read(cfg["volume_flags"], "volume_flags")
    return_dates = set(pd.to_datetime(return_flags.loc[return_flags.ticker.eq("CL=F"), "date"]))
    volume_dates = set(pd.to_datetime(volume_flags.loc[volume_flags.ticker.eq("CL=F"), "date"]))
    obs = compute_forward_observations(regimes, prices, asset="CL", ticker="CL=F", horizons=cfg["horizons"],
        return_suspect_dates=return_dates, volume_suspect_dates=volume_dates)
    negative_dates = set(pd.to_datetime(prices.loc[prices.Close.le(0), "date"]))
    obs["window_has_nonpositive_price"] = [any(row.entry_date <= d <= row.exit_date for d in negative_dates)
                                           for row in obs.itertuples(index=False)]
    save(obs, "regime_observations")
    summary = summarize_distributions(obs)
    previous = read(cfg["baseline_summary"], "previous_conditional_summary")
    previous = previous.loc[previous.asset.eq("CL")].reset_index(drop=True)
    compare = summary.merge(previous, on=["asset", "ticker", "horizon_days", "regime"], suffixes=("", "_previous"), validate="one_to_one")
    numeric_fields = [c for c in summary if pd.api.types.is_numeric_dtype(summary[c]) and c != "horizon_days"]
    deltas = []
    for c in numeric_fields:
        if not np.allclose(compare[c], compare[f"{c}_previous"], atol=1e-12, rtol=1e-10, equal_nan=True):
            raise ValueError(f"Frozen CL result was not reproduced: {c}")
        deltas.append({"metric": c, "maximum_absolute_difference": float((compare[c] - compare[f"{c}_previous"]).abs().max())})
    save(pd.DataFrame(deltas), "baseline_reproduction")
    uncertainty = episode_uncertainty(obs, **{k: cfg["bootstrap"][k] for k in ("replications", "seed", "confidence_level", "minimum_episodes")})
    save(uncertainty, "regime_distributions")
    sensitivity = summarize_roll_sensitivity(obs)
    save(sensitivity, "roll_sensitivity")
    temporal = temporal_sensitivity(obs)
    save(temporal, "temporal_sensitivity")

    latest_prices = read((snap / "CL.csv").relative_to(ROOT), "CL_current_snapshot", "USD/barrel")
    latest_prices = latest_prices.loc[pd.to_datetime(latest_prices.date).le(as_of)]
    daily = daily_price_diagnostics(latest_prices)
    daily["return_roll_suspect"] = daily.date.isin(return_dates)
    daily["volume_roll_suspect"] = daily.date.isin(volume_dates)
    save(daily, "daily_price_diagnostics")
    quote = daily.iloc[-1]
    overlap = dated_values(prices, "Close").merge(dated_values(latest_prices), on="date", suffixes=("_frozen", "_current"), validate="one_to_one")
    revised_prices = int((overlap.value_frozen - overlap.value_current).abs().gt(1e-8).sum())
    daily_invalid = daily.loc[daily.nonpositive_pair, ["date", "value", "daily_return", "dollar_change", "nonpositive_pair"]]
    save(daily_invalid, "nonpositive_price_pairs")
    all_flags = return_flags.loc[return_flags.ticker.eq("CL=F")].copy()
    all_flags["flag_type"] = "absolute_return_top_0_1_percent"
    vol_flags = volume_flags.loc[volume_flags.ticker.eq("CL=F")].copy()
    vol_flags["flag_type"] = "volume_transition"
    save(pd.concat([all_flags, vol_flags], ignore_index=True, sort=False), "roll_flag_dates")

    fundamentals, inventory_history = [], {}
    for key, spec in cfg["eia_weekly"].items():
        f = read(f"data/raw/eia/{spec['series_id']}.csv", key, spec["unit"])
        if set(f.units.dropna().unique()) != {spec["unit"]}:
            raise ValueError(f"Unexpected EIA units: {key}")
        f = f.loc[pd.to_datetime(f.date).le(as_of)]
        history = seasonal_inventory(f) if spec["unit"] == "MBBL" else dated_values(f)
        inventory_history[key] = history
        if spec["unit"] == "MBBL":
            save(history, f"inventory_{key}")
        row = history.iloc[-1]
        gap = int((row.date - history.iloc[-2].date).days)
        change = row.value - history.iloc[-2].value if gap == 7 else np.nan
        fundamentals.append({"series": key, "name": spec["label"], "reference_date": row.date,
                             "source_age_days": (as_of - row.date).days, "units": spec["unit"], "value": row.value,
                             "weekly_change": change, "prior_5y_same_iso_week_mean": row.get("prior_5y_same_iso_week_mean", np.nan),
                             "seasonal_deviation_pct": row.get("deviation_pct", np.nan),
                             "comparison_years": row.get("seasonal_comparison_years", ""),
                             "status": "dated_snapshot_refresh_required" if (as_of - row.date).days > 14 else "dated_snapshot"})
    fundamentals = pd.DataFrame(fundamentals)
    save(fundamentals, "fundamentals_snapshot")

    cot_raw = read(cfg["cot"]["path"], "CFTC_CL_disaggregated_futures_only", "contracts")
    cot = cot_position_context(cot_raw, str(as_of.date()), window=cfg["cot"]["percentile_window"],
                               min_observations=cfg["cot"]["percentile_min_observations"], contract_code=cfg["cot"]["contract_code"])
    save(cot, "managed_money_positions")
    cot_latest = cot.iloc[-1]
    unknown_reports = int(cot_raw.release_date_source.eq("unknown_shutdown").sum())
    curve_frames = {f"M{i}": read(f"data/raw/eia/{sid}.csv", f"EIA_M{i}", "USD/barrel")
                    for i, sid in enumerate(cfg["curve"]["series"], 1)}
    curve = historical_curve(curve_frames)
    save(curve, "historical_curve")
    if curve.date.max() != pd.Timestamp(cfg["curve"]["provided_end"]):
        raise ValueError("Historical curve end differs from verified EIA limit")
    curve_regimes = pd.merge_asof(regimes.sort_values("date"), curve.sort_values("date"), on="date", direction="backward")
    curve_last_dates = pd.Series(curve.date.to_numpy(), index=curve.date)
    curve_regimes["curve_date"] = regimes.date.map(lambda d: curve_last_dates.loc[curve_last_dates.index <= d].iloc[-1])
    curve_regimes["curve_lag_days"] = (curve_regimes.date - curve_regimes.curve_date).dt.days
    curve_regimes = curve_regimes.loc[curve_regimes.curve_lag_days.le(3)]
    curve_context = curve_regimes.groupby("regime", as_index=False).agg(n_months=("date", "size"),
        first_signal=("date", "min"), last_signal=("date", "max"), median_M1_M2=("M1_minus_M2", "median"),
        median_M1_M4=("M1_minus_M4", "median"), backwardation_share=("curve_state", lambda s: s.eq("backwardation").mean()))
    save(curve_context, "historical_curve_by_regime")
    price_comparison = dated_values(prices, "Close").merge(curve[["date", "M1"]], on="date", validate="one_to_one", how="inner")
    price_comparison["yahoo_minus_eia_M1"] = price_comparison.value - price_comparison.M1
    save(price_comparison.loc[price_comparison.yahoo_minus_eia_M1.abs().gt(.02)].sort_values("yahoo_minus_eia_M1"), "price_source_differences")

    macro_cfg = cfg["macro_correlations"]
    macros = {name: read((snap / f"{name}.csv").relative_to(ROOT), name, "index" if name == "DXY" else "percent")
              for name in macro_cfg["transforms"]}
    macros = {name: frame.loc[pd.to_datetime(frame.date).le(as_of)] for name, frame in macros.items()}
    correlations = macro_change_correlations(daily, macros, macro_cfg["transforms"],
                                            start=str(macro_cfg["start"]), training_end=str(macro_cfg["training_end"]))
    save(correlations, "macro_change_correlations")

    audit_rows = []
    for path, (key, units, original_hash) in used.items():
        if hashlib.sha256(path.read_bytes()).hexdigest() != original_hash:
            raise ValueError("Analysis input changed during execution")
        f = pd.read_csv(path, encoding="utf-8-sig")
        date_column = next((c for c in ("date", "as_of_date", "signal_date") if c in f), None)
        dates = pd.to_datetime(f[date_column], errors="coerce") if date_column else pd.Series([], dtype="datetime64[ns]")
        audit_rows.append({"series": key, "file_path": path.relative_to(ROOT).as_posix(), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                           "rows": len(f), "units": units, "start_date": dates.min(), "end_date": dates.max(),
                           "invalid_dates": int(dates.isna().sum()), "duplicate_dates": int(dates.duplicated().sum()) if date_column else 0,
                           "date_column": date_column or "none", "read_only_input": True})
    audit = pd.DataFrame(audit_rows)
    save(audit, "input_audit")
    regime_summary = json.loads((snap / "regime_summary.json").read_text(encoding="utf-8"))
    regime_now = regime_summary["latest"]["Final_Regime"]
    current_profile = uncertainty.loc[uncertainty.regime.eq(regime_now)]

    figures = []
    fig = go.Figure(go.Scatter(x=daily.date, y=daily.value, name="Yahoo CL=F Close", line=dict(color="#38bdf8", width=1.3)))
    for label, color in COLORS.items():
        fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", marker=dict(size=10, color=color), name=NAMES[label]))
    for _, run in regimes.groupby("run_id", sort=True):
        fig.add_vrect(x0=run.date.min().to_period("M").start_time, x1=run.date.max().to_period("M").end_time, fillcolor=COLORS[run.iloc[0].regime], opacity=.10, line_width=0)
    negative = daily.loc[daily.value.le(0)]
    fig.add_trace(go.Scatter(x=negative.date, y=negative.value, mode="markers", marker=dict(color="#fb7185", size=10, symbol="diamond"), name="비양수 원본 보존"))
    fig.update_layout(title="WTI 연속선물: 해당 월의 사후 레짐 분류 (2026년은 학습 밖)", yaxis_title="USD / barrel", xaxis=dict(rangeslider=dict(visible=True)), height=460)
    figures.append(fig)

    fig = make_subplots(rows=1, cols=3, subplot_titles=[f"{h}거래일" for h in cfg["horizons"]], shared_yaxes=True)
    order = ["Reflation_Recovery", "Disinflationary_Slowdown", "High_Inflation_Slowdown", "Overheating_Late_Expansion"]
    for j, horizon in enumerate(cfg["horizons"], 1):
        group = uncertainty.loc[uncertainty.horizon_days.eq(horizon) & uncertainty.regime.ne("All")].set_index("regime").loc[order].reset_index()
        labels = [f"{NAMES[r.regime]} (n={r.n_valid}, 구간={r.n_episodes})" for r in group.itertuples(index=False)]
        fig.add_trace(go.Scatter(x=100 * group["median"], y=labels, mode="markers", name=f"{horizon}일 중앙값",
            marker=dict(size=11, color=[COLORS[r] for r in order]), error_x=dict(type="data", symmetric=False, color="#cbd5e1", thickness=2, width=4,
            array=100*(group.p90-group["median"]), arrayminus=100*(group["median"]-group.p10)),
            customdata=np.column_stack([100*group.p10, 100*group.p90, 100*group.positive_rate]),
            hovertemplate="%{y}<br>중앙값 %{x:.2f}%<br>p10 %{customdata[0]:.2f}% / p90 %{customdata[1]:.2f}%<br>상승 비율 %{customdata[2]:.1f}%<extra></extra>"), row=1, col=j)
        fig.add_vline(x=0, line_dash="dot", row=1, col=j)
        fig.update_xaxes(title_text="수익률 (%)", row=1, col=j)
    fig.update_layout(title="월말 이후 WTI 분포: 점=중앙값, 선=p10–p90 (예측 신뢰구간 아님)", showlegend=False, height=450, margin=dict(l=280))
    figures.append(fig)

    stock = inventory_history["commercial_crude"].loc[lambda x: x.date.ge("2016-01-01")]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=.12)
    fig.add_trace(go.Scatter(x=stock.date, y=stock.value/1000, name="상업용 원유 재고", line=dict(color="#38bdf8")), row=1, col=1)
    fig.add_trace(go.Scatter(x=stock.date, y=stock.prior_5y_same_iso_week_mean/1000, name="직전 5년 같은 ISO주 평균", line=dict(color="#fbbf24")), row=1, col=1)
    fig.add_trace(go.Scatter(x=stock.date, y=100*stock.deviation_pct, name="계절 평균 대비 (%)", line=dict(color="#4ade80")), row=2, col=1)
    fig.add_hline(y=0, line_dash="dot", row=2, col=1)
    fig.update_yaxes(title_text="백만 배럴", row=1, col=1)
    fig.update_yaxes(title_text="편차 (%)", row=2, col=1)
    fig.update_layout(title="미국 상업용 원유 재고 · 데이터 기준일 2026-09-11 (최신 판단용 갱신 필요)", height=560)
    figures.append(fig)

    position = cot.loc[cot.as_of_date.ge("2016-01-01")]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=.12)
    fig.add_trace(go.Scatter(x=position.as_of_date, y=position.managed_money_net/1000, name="Managed Money 순포지션", line=dict(color="#38bdf8")), row=1, col=1)
    fig.add_trace(go.Scatter(x=position.as_of_date, y=100*position.net_oi_trailing_52_report_percentile, name="순포지션/OI의 직전 52보고서 백분위", line=dict(color="#fbbf24")), row=2, col=1)
    fig.add_hline(y=80, line_dash="dot", row=2, col=1)
    fig.add_hline(y=20, line_dash="dot", row=2, col=1)
    fig.update_yaxes(title_text="천 계약", row=1, col=1)
    fig.update_yaxes(title_text="백분위", range=[0,100], row=2, col=1)
    fig.update_layout(title="CFTC WTI Futures Only · 기준일과 발표일은 구분 (미확인 발표일 제외)", height=540)
    figures.append(fig)

    fig = go.Figure()
    for period, name in [("2009_2025", "2009–2025 (신용은 2023부터)"), ("2026_to_snapshot", "2026년 관측 구간")]:
        c = correlations.loc[correlations.period.eq(period) & correlations["sample"].eq("exclude_return_suspects")]
        fig.add_trace(go.Bar(x=c.series, y=c.spearman, name=name, text=[f"n={n}" for n in c.n_pairs], textposition="auto"))
    fig.update_layout(title="WTI 일간 수익률과 같은 날짜 변화의 Spearman 상관 (선행 신호 아님)", barmode="group", height=380, yaxis_title="상관계수")
    figures.append(fig)

    historical = curve.loc[curve.date.ge("2016-01-01")]
    fig = go.Figure()
    for key in ["M1_minus_M2", "M1_minus_M4"]:
        fig.add_trace(go.Scatter(x=historical.date, y=historical[key], name=key))
    fig.add_hline(y=0, line_dash="dot")
    fig.update_layout(title="과거 WTI 커브 · EIA 제공 종료 2024-04-05 · 2026년 커브 판단 불가", height=390, yaxis_title="USD / barrel")
    figures.append(fig)
    blocks = []
    for i, fig in enumerate(figures):
        fig.update_layout(template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#0f172a",
                          font=dict(family="Malgun Gothic, Arial", size=12), margin=dict(t=80, b=40))
        blocks.append(fig.to_html(full_html=False, include_plotlyjs=True if i == 0 else False, div_id=f"wti-figure-{i}"))
    html_document = ("<!doctype html><html lang='ko'><meta charset='utf-8'><title>WTI 1차 분석</title>"
        "<style>body{background:#0f172a;color:#e2e8f0;font-family:'Malgun Gothic',Arial;margin:24px;}section{margin:24px 0;border:1px solid #334155;border-radius:8px;padding:12px;}h1{font-size:24px;}p{line-height:1.7}</style>"
        "<h1>WTI 1차 분석 · 2026-09-29</h1><p>저장된 자료 기준: 가격 2026-09-25, 수급 2026-09-11, COT 기준 2026-09-15 / 발표 2026-09-18.<br>"
        "레짐 분포는 2009–2025의 표본 내 기술적 비교입니다. 선물 롤·비용·증거금 수익률을 반영한 전략 백테스트가 아닙니다.<br>"
        "레짐 44개월/12개월이 각각 단 한 구간이라는 제약을 함께 보세요. 모든 차트는 오프라인에서 작동하며 MOVE/API 키가 포함되지 않습니다.</p>"
        + "".join(f"<section>{b}</section>" for b in blocks) + "</html>")
    (outdir / "wti_overview.html").write_text("\n".join(line.rstrip() for line in html_document.splitlines()) + "\n", encoding="utf-8")

    display = uncertainty[["regime", "horizon_days", "n_valid", "n_episodes", "median", "p10", "p90", "positive_rate"]].copy()
    display["regime"] = display.regime.map(NAMES)
    for c in ["median", "p10", "p90", "positive_rate"]:
        display[c] = display[c].map(pct)
    display.columns = ["레짐", "거래일", "월수", "연속 구간", "중앙값", "p10", "p90", "상승 비율"]
    latest_table = fundamentals[["name", "reference_date", "units", "value", "weekly_change", "seasonal_deviation_pct"]].copy()
    stock_mask = latest_table.units.eq("MBBL")
    production_mask = latest_table.units.eq("MBBL/D")
    scale_mask = stock_mask | production_mask
    latest_table.loc[scale_mask, ["value", "weekly_change"]] /= 1000
    latest_table.loc[stock_mask, "units"] = "백만 배럴"
    latest_table.loc[production_mask, "units"] = "백만 배럴/일"
    latest_table["value"] = latest_table.value.map(lambda v: f"{v:,.3f}")
    latest_table["weekly_change"] = latest_table.weekly_change.map(lambda v: f"{v:+,.3f}")
    latest_table["seasonal_deviation_pct"] = latest_table.seasonal_deviation_pct.map(pct)
    latest_table["reference_date"] = latest_table.reference_date.dt.strftime("%Y-%m-%d")
    latest_table.columns = ["지표", "기준일", "단위", "수준", "전주 변화", "직전 5년 같은 주 대비"]
    robustness = uncertainty.loc[uncertainty.horizon_days.eq(5), ["regime", "n_episodes", "median_ci_low", "median_ci_high", "ci_status"]].copy()
    robustness["regime"] = robustness.regime.map(NAMES)
    for c in ["median_ci_low", "median_ci_high"]:
        robustness[c] = robustness[c].map(pct)
    robustness["ci_status"] = robustness.ci_status.replace({"insufficient_episodes": "한 구간: 산정 불가", "exploratory_episode_bootstrap": "탐색적 구간 재추출"})
    robustness.columns = ["레짐", "연속 구간", "중앙값 CI 하단", "중앙값 CI 상단", "산정 상태"]
    temporal_display = temporal.loc[temporal.horizon_days.eq(5), ["period", "regime", "n_valid", "median", "positive_rate"]].copy()
    temporal_display["regime"] = temporal_display.regime.map(NAMES)
    temporal_display["median"] = temporal_display["median"].map(pct)
    temporal_display["positive_rate"] = temporal_display.positive_rate.map(pct)
    corr_display = correlations.loc[correlations["sample"].eq("exclude_return_suspects"), ["series", "period", "n_pairs", "first_date", "last_date", "pearson", "spearman"]].copy()
    for c in ["pearson", "spearman"]:
        corr_display[c] = corr_display[c].map(lambda x: f"{x:.3f}")
    for c in ["first_date", "last_date"]:
        corr_display[c] = corr_display[c].dt.strftime("%Y-%m-%d")
    strict = sensitivity.loc[sensitivity["sample"].eq("exclude_return_or_volume_suspects")]
    max_roll_median_change = strict.median_change_vs_all.abs().max()
    max_roll_positive_change = strict.positive_rate_change_vs_all.abs().max()
    current_table = display.loc[uncertainty.regime.eq(regime_now)]
    temporal_display.columns = ["기간", "레짐", "월수", "중앙값", "상승 비율"]
    temporal_display["기간"] = temporal_display["기간"].replace({"before_2018": "2018년 이전", "2018_onward": "2018년 이후"})
    curve_display = curve_context.copy()
    curve_display["regime"] = curve_display.regime.map(NAMES)
    for c in ["median_M1_M2", "median_M1_M4"]:
        curve_display[c] = curve_display[c].map(lambda x: f"{x:+.2f}")
    curve_display["backwardation_share"] = curve_display.backwardation_share.map(lambda x: f"{100*x:.1f}%")
    for c in ["first_signal", "last_signal"]:
        curve_display[c] = curve_display[c].dt.strftime("%Y-%m-%d")
    curve_display.columns = ["레짐", "월수", "첫 월말", "마지막 월말", "M1−M2 중앙값 ($)", "M1−M4 중앙값 ($)", "백워데이션 비율"]
    known_release = cot_latest.release_date.strftime("%Y-%m-%d")
    source_difference_count = int(price_comparison.yahoo_minus_eia_M1.abs().gt(.02).sum())
    fundamental_lookup = fundamentals.set_index("series")
    correlation_lookup = correlations.set_index(["series", "period", "sample"])
    temporal_lookup = temporal.set_index(["regime", "horizon_days", "period"])
    report = fr"""# WTI 1차 분석 — 저장된 자료 기준 {as_of:%Y-%m-%d}

WTI에서는 레짐 하나로 방향을 결정하기보다, 수익률 분포와 재고·포지션을 함께 확인할 필요가 있다. 고정 레짐에서 ‘고물가·성장 둔화’의 3·5·10일 중앙값은 모두 음수지만, 상승 비율은 약 41–48%이며 분포가 넓다. ‘과열’의 강한 양수 중앙값은 2021–2022의 단일 구간 12개월에서 나온 결과다. 반복된 경기 국면에서 검증된 매매 우위로 해석할 수 없다.

## 자료와 시점

- 역사적 분포: 기존 고정 K-means 월말 라벨 194개, 2009-11-30–2025-12-31. WTI 종가 시계열은 Yahoo CL=F 연속선물이며 매매 가능한 고정 월물 또는 검증된 정산가 시계열이 아니다.
- 최신 저장 가격: **{quote.date:%Y-%m-%d} ${quote.value:.2f}/배럴**. 최근 3/5/10거래일 실제 변화는 {pct(quote.trailing_return_3d)}, {pct(quote.trailing_return_5d)}, {pct(quote.trailing_return_10d)}. 이 값은 과거 변화이며 전망이 아니다. 최근 20거래일 수익률 표준편차의 연율화는 {100*quote.volatility_20d_annualized:.1f}% (252일 가정).
- EIA 주간 수급: 2026-09-11 기준, 분석일에서 18일 경과. COT 최신 저장분: {cot_latest.as_of_date:%Y-%m-%d} 기준 / {known_release} 발표. **실제 신규 매매 판단 전에 최신 공식 자료로 갱신할 필요가 있다.** 이번 실행은 API를 호출하지 않았다.
- 고정 원본과 운영 가격 스냅샷의 겹치는 날짜에서 수정된 종가: {revised_prices}건. 기존 WTI 15개 레짐×기간 요약 행의 수치가 허용오차 내에서 전부 재현됐다.
- 원본 수집 폴더 `C:\Users\a1shi\projects\CME Investment`의 WTI 가격·원유 재고·COT·EIA M1과 리포 입력의 파일 해시 일치를 확인했다. 모든 분석 입력 SHA-256은 `input_audit.csv`, 운영 스냅샷의 출처는 `analysis/snapshots/wti_first_pass_2026-09-29/provenance.json`에 저장했다. 원본·기존 레짐·사전등록 규칙은 변경하지 않았다.

## 1. 레짐별 3·5·10거래일 분포

{table(display)}

수익률은 신호일 WTI 종가에서 3/5/10번째 다음 WTI 관측일 종가까지의 가격 변화율이다. 같은 기간의 월말 표본 간 창은 겹치지 않지만 서로 다른 horizon은 겹친다. p10–p90은 역사적 표본 분포의 가운데 80% 범위이며 예측 구간이나 최악 손실이 아니다. 레버리지, 증거금, 거래비용, 슬리피지, 월물 교체 손익은 반영하지 않았다.

‘고물가·성장 둔화’ 44개월은 **2022-05–2025-12의 한 구간**, ‘과열’ 12개월은 **2021-05–2022-04의 한 구간**이다. 월별 관측치 수가 독립적인 경기 국면 수를 뜻하지 않는다. 역사적 라벨은 전체 표본에서 추정한 분류이므로 발표시점 기준 walk-forward 성과가 아니다. 현재 최종 레짐에 이 역사적 K-means 분포를 연결하는 것은 같은 이름의 참고 분포일 뿐, 두 엔진을 결합한 최종 레짐 자체의 검증 성과도 아니다.

## 2. 불확실성과 민감도

개별 월을 독립표본처럼 재추출하지 않고 연속 레짐 구간 전체를 재추출했다. 3,000회, seed=20260929의 구간 부트스트랩을 사용했다. 이는 구간의 교환 가능성을 가정한 탐색적 95% 구간이며 유의성 검정이 아니다. 한 구간만 있는 레짐은 구간 간 불확실성을 추정할 수 없어 CI를 비워 뒀다.

5거래일 중앙값의 구간별 재추출 결과:

{table(robustness)}

기간 분할도 확인했다. 아래의 빈 레짐은 해당 기간 표본 자체가 없으므로 성과를 만들어 채우지 않았다.

{table(temporal_display)}

기존 절대 일간 수익률 상위 0.1% 플래그와 거래량 플래그를 고정해 사용했다. 거래량 플래그는 전날 거래량 ≤ 직전 20일 중앙값의 20%, 당일 거래량 ≥ 전날의 5배 조건이다. 확정된 롤이 아니라 휴일·시장 급변도 포함할 수 있으며 수익률 기준은 전체 이력에서 정해져 실시간 필터로 취급할 수 없다. 전체 표본이 사전등록된 주 표본이며 필터는 민감도 검사다.

- 월말×horizon 582개 중 수익률 의심일 포함 창 {int(obs.return_roll_suspect.sum())}개, 거래량 의심일 포함 창 {int(obs.volume_roll_suspect.sum())}개.
- 엄격한 의심일 제외 후 레짐별 중앙값 최대 변화 **{100*max_roll_median_change:.2f}%p**, 상승 비율 최대 변화 **{100*max_roll_positive_change:.2f}%p**.
- 2020-04-20 종가 −37.63은 보존했다. 이날과 다음 날의 일간 비율 수익률은 양수 가격 조건을 충족하지 않아 결측이며 달러 변화는 보존했다. 월말 전방 수익률의 비양수 진입·청산/창 포함은 각각 {int(obs.nonpositive_price.sum())}/{int(obs.window_has_nonpositive_price.sum())}건이다. [EIA 공식 설명]({NEGATIVE_URL})도 당시 근월물 만기·저장 여건의 영향을 구분한다.

## 3. 원유 수급 — 날짜가 지난 스냅샷

{table(latest_table)}

정제가동률의 전주 변화 −1.000은 −1.0%p이며 수준은 96.8%다.

재고의 계절 비교는 각 날짜에 대해 **직전 5개 ISO 연도의 같은 ISO 주** 값 5개 평균이다. 당해 연도·미래 값은 사용하지 않고 5개가 모두 있어야 계산한다. ISO 53주 등 자료 부족은 결측으로 둔다. EIA 공식 보도자료의 5년 평균 정의와 동일하다고 주장하지 않는다. MBBL(천 배럴)을 표에서만 백만 배럴로 환산했으며 원본은 그대로다.

저장된 이번 스냅샷에서는 전국 상업용 원유 재고의 계절 평균 대비 편차는 **{pct(fundamental_lookup.loc["commercial_crude", "seasonal_deviation_pct"])}**, 쿠싱은 **{pct(fundamental_lookup.loc["cushing", "seasonal_deviation_pct"])}**, 휘발유/정제유 재고도 각각 **{pct(fundamental_lookup.loc["gasoline", "seasonal_deviation_pct"])}/{pct(fundamental_lookup.loc["distillate", "seasonal_deviation_pct"])}**다. 전국 원유 재고와 인도 지점·제품 재고가 같은 방향을 가리키지 않는 혼합된 상태다.

재고 감소·계절 평균보다 낮은 재고는 공급 여유를 보는 맥락으로 활용한다. 생산·정제가동률·휘발유/정제유 재고를 함께 읽어야 하며, **재고 변화는 컨센서스 대비 서프라이즈가 아니다.** 예상치 데이터가 없으므로 이벤트 반응 분석이나 서프라이즈 기반 진입 신호는 만들지 않았다. EIA 주간 기준일을 발표일로 사용할 수 없다. 통상 수요일 10:30 ET 발표이고 휴일 예외가 있으며, 이번 분석은 역사적 EIA 발표 캘린더를 복원하지 않아 수급의 전방 수익률 예측력을 평가하지 않았다. [EIA 발표 일정]({EIA_URL})

## 4. COT — Managed Money 포지션

- Disaggregated Futures Only, WTI Contract Market Code **067651**만 사용. Legacy와 합치지 않았다.
- 최신 기준일 {cot_latest.as_of_date:%Y-%m-%d}, 발표일 {known_release}, 발표일 원천 `{cot_latest.release_date_source}`.
- 롱 {int(cot_latest.managed_money_long):,}, 숏 {int(cot_latest.managed_money_short):,}, 순롱 **{int(cot_latest.managed_money_net):,}계약**.
- 순롱/전체 미결제약정 **{100*cot_latest.managed_money_net_oi:.2f}%**, 직전 보고서 대비 순포지션 **{int(cot_latest.weekly_net_change):+,}계약**.
- 순포지션/OI의 직전 52개 이용 가능한 보고서 내 백분위 **{100*cot_latest.net_oi_trailing_52_report_percentile:.1f}**. 최신 값을 포함하며 동률은 중간순위 `(낮은 값 수 + 동률 수/2)/표본수`로 계산한다. 발표일 미확인 보고서 {unknown_reports}개를 제외했으므로 정확히 52주를 의미하지는 않는다.

화요일 기준을 화요일부터 알 수 있었던 신호로 쓰지 않았다. 수집된 `release_date`가 분석일 이하이고 미확인 셧다운 상태가 아닌 행만 포함한다. 기본 발표일은 규칙 계산이고 역사적 예외는 부분 검증이므로 완전한 시점 일치 데이터라고 주장하지 않는다. 이번 계산은 포지션 수준·변화의 기술적 맥락이며 COT를 수익률 예측 모형에 넣지 않았다. 포지션이 높다는 사실만으로 반전 또는 지속을 판단할 수 없다. [CFTC 발표 일정]({COT_URL}), [분류 설명]({COT_NOTES})

## 5. 금리·달러·신용과의 동행 관계

WTI 일간 수익률과 DXY 일간 변화율, 10년 실질금리/하이일드 OAS의 일간 변화(%p)를 비교했다. 양쪽 변화의 시작일과 종료일이 같은 관측만 사용하고 휴일 결측을 직전 값으로 채우지 않았다. 아래는 수익률 급변 의심일을 제외한 민감도 표이며 `all_positive_pairs` 원 표도 CSV에 함께 저장했다.

{table(corr_display)}

대표적으로 달러와 WTI의 Spearman 상관은 2009–2025 **{correlation_lookup.loc[("DXY", "2009_2025", "exclude_return_suspects"), "spearman"]:+.3f}**에서 2026년 관측분 **{correlation_lookup.loc[("DXY", "2026_to_snapshot", "exclude_return_suspects"), "spearman"]:+.3f}**로 부호가 달라졌다. 회복 레짐의 5일 중앙값도 2018년 이전 **{pct(temporal_lookup.loc[("Reflation_Recovery", 5, "before_2018"), "median"])}**, 이후 **{pct(temporal_lookup.loc[("Reflation_Recovery", 5, "2018_onward"), "median"])}**로 바뀐다. ‘달러 상승은 항상 유가 하락’ 또는 ‘회복은 항상 원유 상승’처럼 고정된 관계를 신호로 쓰기는 어렵다.

상관은 같은 날짜의 동행 관계이며 선행 예측력이나 인과 효과를 뜻하지 않는다. 금리·달러의 관계도 표본 구간에 따라 달라질 수 있다. 하이일드 스프레드 원천은 2023년 이후 약 3년뿐이므로 ‘2009_2025’라는 비교 구간 이름과 실제 첫 관측일을 구분해야 한다. 데이터 기간의 차이 때문에 상관계수 크기만으로 변수 순위를 정하지 않는다.

## 6. 선물 커브의 확인 가능 범위

EIA M1–M4는 **2024-04-05에 종료**된다. 양수 `M1−M2`는 근월 가격이 높고 음수는 원월 가격이 높다는 과거 가격구조다. 월물 번호는 고정 인도월이 아니며 달력별 인도월을 복원한 것은 아니다. 현재 2026년 커브를 이 데이터로 추정하거나 채워 넣지 않았다.

{table(curve_display)}

월말 근처 3일 이내 자료만 연결했다. Yahoo CL=F와 EIA M1이 겹치는 {len(price_comparison):,}일 중 차이가 $0.02보다 큰 날은 {source_difference_count:,}일이다. 차이 목록을 저장했지만 한 쪽으로 다른 쪽을 ‘보정’하지 않았다. 현물·EIA M1·Yahoo 연속선물을 같은 거래 상품으로 이어 붙이면 안 된다.

## 7. 현재 저장 레짐과 해석

2026-09-25 기준 운영 결과는 **{regime_now}**, 위험 확인 **{regime_summary['latest']['Risk_Overlay']}**, 최종 confidence **{regime_summary['latest']['Final_Confidence']:.3f}**다. confidence는 엔진 점수/거리 차이를 결합한 값이며 ‘레짐 유지 확률’이나 16.1% 적중률이 아니다. 해당 값은 원래 모델에서 계산된 저장 결과로 MOVE를 다시 수집하거나 재추정하지 않았다. 공유 산출물에는 MOVE 원천 값·API 키가 없다.

같은 이름의 역사적 WTI 참고 분포:

{table(current_table)}

이 표에서 얻는 결론은 **방향은 약한 하방 편향, 분포 폭은 큼**이다. 자동 숏 진입 신호나 계약 수를 정할 근거로 쓰기에는 부족하다. 재고·COT의 최신성, 실제 거래 월물의 커브와 정산가, 발표 전 컨센서스, 거래비용·갭 손실을 갖춰야 실행 가능한 전략으로 검증할 수 있다. 특히 수급 스냅샷의 기준일 지연을 해소하기 전에는 이를 ‘현재 원유 시장’의 완전한 진단으로 읽지 않는다.

## 검증

기존 WTI 15개 요약 행이 모두 재현됐다. 비양수 가격, 동일 기간 변화, COT 발표일, 과거 ISO 주 비교, 한 구간 CI 배제 등 신규 테스트 9개를 포함한 전체 테스트 71개와 하위 테스트 4개가 통과했다. 사전등록·대회 전후 범위 검증도 통과했다. 기존 Streamlit 의존성의 NumPy timedelta 사용과 관련된 경고 14개는 남아 있으며 WTI 계산 실패는 아니다.

## 재현과 파일

의존성은 기존 `requirements-dashboard.txt`(분석 패키지와 Plotly 포함)를 사용한다.

```powershell
.\.venv\Scripts\python.exe .\scripts\analyze_wti.py
```

- [오프라인 인터랙티브 차트](../analysis/results/wti_first_pass/wti_overview.html): 6개 차트, 범위 확대·축소·개별 계열 표시.
- `regime_distributions.csv`, `regime_observations.csv`: 주 분포와 원 관측치, 연속 구간 수/부트스트랩 상태.
- `roll_sensitivity.csv`, `temporal_sensitivity.csv`: 필터·기간 민감도.
- `fundamentals_snapshot.csv`, `inventory_*.csv`, `managed_money_positions.csv`: 시점이 표시된 수급·포지션 맥락.
- `historical_curve.csv`, `historical_curve_by_regime.csv`, `price_source_differences.csv`: 2024년까지의 커브/가격 원천 비교.
- `daily_price_diagnostics.csv`, `nonpositive_price_pairs.csv`, `macro_change_correlations.csv`, `input_audit.csv`: 가격·금융 변수 관계와 입력 출처.

이번 범위는 WTI의 기술적 1차 분석이다. 기존 매크로 모델 재학습, HMM/마르코프 스위칭, 21/63일 수익률, 새로운 사전등록 예측·매매 신호는 만들지 않았다.
"""
    (ROOT / "docs/wti_first_pass.md").write_text(report, encoding="utf-8")
    results = {
        "analysis_id": cfg["analysis_id"], "as_of": str(as_of.date()), "network_requests": 0,
        "baseline_reproduction_passed": True, "input_files": len(used), "monthly_signals": len(regimes),
        "monthly_horizon_observations": len(obs), "model_refit": False,
        "price_date": str(quote.date.date()), "price": float(quote.value),
        "recent_3d": float(quote.trailing_return_3d), "recent_5d": float(quote.trailing_return_5d), "recent_10d": float(quote.trailing_return_10d),
        "latest_saved_regime": regime_now, "regime_date": regime_summary["effective_date"],
        "current_profile": json.loads(current_profile.to_json(orient="records", date_format="iso")),
        "cot_as_of": str(cot_latest.as_of_date.date()), "cot_release": known_release,
        "cot_net": int(cot_latest.managed_money_net), "cot_net_oi": float(cot_latest.managed_money_net_oi),
        "cot_percentile": float(cot_latest.net_oi_trailing_52_report_percentile), "excluded_unknown_cot_reports": unknown_reports,
        "maximum_roll_median_change_pp": float(100*max_roll_median_change), "maximum_roll_positive_rate_change_pp": float(100*max_roll_positive_change),
        "curve_last_date": str(curve.date.max().date()), "report": "docs/wti_first_pass.md",
        "charts": cfg["output_dir"] + "/wti_overview.html"
    }
    (outdir / "summary.json").write_text(json.dumps(results, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({k:v for k,v in results.items() if k != "current_profile"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
