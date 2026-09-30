"""Generate an offline, reproducible silver macro first pass from pinned inputs."""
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

from src.analysis.conditional_returns import compute_forward_observations, summarize_roll_sensitivity
from src.analysis.silver import (dated_values, daily_price_diagnostics, episode_uncertainty, temporal_sensitivity,
                                 cot_position_context, macro_change_correlations, contract_trace)
from src.analysis.silver_report import build_report

NAMES = {"All": "전체", "Reflation_Recovery": "회복·리플레이션", "Disinflationary_Slowdown": "물가 안정·성장 둔화",
         "High_Inflation_Slowdown": "고물가·성장 둔화", "Overheating_Late_Expansion": "과열·확장 후반"}
COLORS = {"Reflation_Recovery": "#38bdf8", "Disinflationary_Slowdown": "#4ade80",
          "High_Inflation_Slowdown": "#fb7185", "Overheating_Late_Expansion": "#fbbf24"}
ORDER = ["Reflation_Recovery", "Disinflationary_Slowdown", "High_Inflation_Slowdown", "Overheating_Late_Expansion"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/silver_analysis_v1.yaml")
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

    def before_as_of(frame, column="date"):
        # The as-of date's own US session is unfinished; it is never used.
        return frame.loc[pd.to_datetime(frame[column]).lt(as_of)].copy()

    def closes(frame):
        return frame[["date", "Close"]].rename(columns={"Close": "value"})

    manifest = json.loads((snap / "provenance.json").read_text(encoding="utf-8"))
    for item in manifest["files"]:
        if hashlib.sha256((ROOT / item["snapshot_path"]).read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError(f"Pinned snapshot hash mismatch: {item['series']}")

    # 1-2. Frozen-regime distributions on the stored SI=F history (same source as the other frozen assets).
    regimes = read(cfg["regimes"], "frozen_monthly_regimes")
    regimes["date"] = pd.to_datetime(regimes.date, errors="raise")
    frozen = before_as_of(read(cfg["frozen_prices"], "SI_frozen_raw", "USD/troy oz"))
    return_flags = read(cfg["return_flags"], "return_flags")
    volume_flags = read(cfg["volume_flags"], "volume_flags")
    return_dates = set(pd.to_datetime(return_flags.loc[return_flags.ticker.eq("SI=F"), "date"]))
    volume_dates = set(pd.to_datetime(volume_flags.loc[volume_flags.ticker.eq("SI=F"), "date"]))
    obs = compute_forward_observations(regimes, frozen, asset="SI", ticker="SI=F", horizons=cfg["horizons"],
                                       return_suspect_dates=return_dates, volume_suspect_dates=volume_dates)
    save(obs, "regime_observations")
    boot = cfg["bootstrap"]
    uncertainty = episode_uncertainty(obs, **{k: boot[k] for k in ("replications", "seed", "confidence_level", "minimum_episodes")})
    save(uncertainty, "regime_distributions")
    sensitivity = summarize_roll_sensitivity(obs)
    save(sensitivity, "roll_sensitivity")
    temporal = temporal_sensitivity(obs)
    save(temporal, "temporal_sensitivity")
    regime_now = json.loads((snap / "regime_summary.json").read_text(encoding="utf-8"))["latest"]["Final_Regime"]
    current = obs.loc[obs.regime.eq(regime_now)].assign(year=lambda x: x.signal_date.dt.year)
    by_year = current.groupby(["horizon_days", "year"], as_index=False).forward_return.agg(
        n="count", median="median", positive_rate=lambda s: (s > 0).mean())
    excluding_last = current.loc[current.year.ne(current.year.max())].groupby("horizon_days", as_index=False).forward_return.agg(
        n="count", median="median", positive_rate=lambda s: (s > 0).mean()).assign(year=f"{current.year.min()}–{current.year.max() - 1}")
    by_year = pd.concat([by_year.astype({"year": str}), excluding_last], ignore_index=True)
    save(by_year, "current_regime_by_year")
    flags = pd.concat([return_flags.loc[return_flags.ticker.eq("SI=F")].assign(flag_type="absolute_return_top_0_1_percent"),
                       volume_flags.loc[volume_flags.ticker.eq("SI=F")].assign(flag_type="volume_transition")],
                      ignore_index=True, sort=False)
    save(flags, "roll_flag_dates")

    # 3. Pinned current prices: continuous series versus dated contracts.
    live = before_as_of(read((snap / "SI.csv").relative_to(ROOT), "SI_continuous_snapshot", "USD/troy oz"))
    contracts = {k: before_as_of(read((snap / f"{k}.csv").relative_to(ROOT), f"{k}_snapshot", "USD/troy oz"))
                 for k in cfg["snapshot"]["contracts"].values()}
    daily = daily_price_diagnostics(closes(live))
    daily["return_roll_suspect"] = daily.date.isin(return_dates)
    daily["volume_roll_suspect"] = daily.date.isin(volume_dates)
    save(daily, "daily_price_diagnostics")
    quote = daily.iloc[-1]
    overlap = dated_values(frozen, "Close").merge(dated_values(live, "Close"), on="date", suffixes=("_frozen", "_current"),
                                                 validate="one_to_one")
    revised_prices = int((overlap.value_frozen - overlap.value_current).abs().gt(1e-8).sum())
    active_name = cfg["snapshot"]["active_contract"]
    active = daily_price_diagnostics(closes(contracts[active_name]))
    active_quote = active.iloc[-1]
    trace = contract_trace(live.loc[pd.to_datetime(live.date).ge(contracts[active_name].date.min())], contracts)
    by_date = {k: v.assign(date=lambda x: pd.to_datetime(x.date)).set_index("date") for k, v in contracts.items()}
    for name, frame in by_date.items():
        trace[f"{name}_close"] = trace.date.map(frame.Close)
        trace[f"{name}_volume"] = trace.date.map(frame.Volume)
    near, far = cfg["snapshot"]["deferred_pair"]
    trace[f"{far}_minus_{near}"] = trace[f"{far}_close"] - trace[f"{near}_close"]
    trace[f"{far}_minus_continuous"] = trace[f"{far}_close"] - trace.Close
    save(trace, "continuous_contract_trace")
    for name, frame in contracts.items():
        repeated = frame.Volume.eq(frame.Volume.shift(1)) & frame.Volume.gt(0)
        trace.attrs[f"{name}_repeated_volume_days"] = int(repeated.sum())

    # 6. Price location and volatility of the continuous series, history 2009-11-30..2025-12-31 as reference.
    history = daily.loc[daily.date.between("2009-11-30", "2025-12-31")]
    def history_percentile(column):
        values, latest = history[column].dropna(), quote[column]
        return float((np.sum(values < latest) + .5 * np.sum(values == latest)) / len(values))
    location = pd.DataFrame([{
        "date": quote.date, "close": quote.value, "volatility_20d_annualized": quote.volatility_20d_annualized,
        "volatility_percentile_2009_2025": history_percentile("volatility_20d_annualized"),
        "trailing_return_20d": quote.trailing_return_20d, "high_252obs": quote.high_252obs,
        "drawdown_from_252obs_high": quote.drawdown_from_252obs_high,
        "drawdown_percentile_2009_2025": history_percentile("drawdown_from_252obs_high"),
        "high_252obs_date": daily.tail(252).loc[daily.tail(252).value.idxmax(), "date"],
    }])
    save(location, "price_location")
    yearly = daily.loc[daily.date.ge("2025-01-01")].copy()
    monthly = yearly.set_index("date").value.resample("ME").last().to_frame("month_end_close")
    monthly["monthly_return"] = monthly.month_end_close.pct_change(fill_method=None)
    save(monthly.reset_index(), "monthly_closes_2025_2026")

    # 4. COT.
    cot_raw = read((snap / "SI_cot_disaggregated.csv").relative_to(ROOT), "CFTC_SI_disaggregated_futures_only", "contracts")
    cot = cot_position_context(cot_raw, str(as_of.date()), window=cfg["cot"]["percentile_window"],
                               min_observations=cfg["cot"]["percentile_min_observations"], contract_code=cfg["cot"]["contract_code"])
    save(cot, "managed_money_positions")
    unknown_reports = int(cot_raw.release_date_source.eq("unknown_shutdown").sum())
    appended_reports = int(cot_raw.release_date_source.eq("rule_snapshot_append").sum())

    # 5. Same-date change associations with dollar, real yield and credit.
    macro_cfg = cfg["macro_correlations"]
    macros = {name: before_as_of(read((snap / f"{name}.csv").relative_to(ROOT), name, "index" if name == "DXY" else "percent"))
              for name in macro_cfg["transforms"]}
    correlations = macro_change_correlations(daily, macros, macro_cfg["transforms"],
                                            start=str(macro_cfg["start"]), training_end=str(macro_cfg["training_end"]))
    save(correlations, "macro_change_correlations")
    macro_latest = {name: dated_values(frame).dropna().iloc[-1] for name, frame in macros.items()}

    audit_rows = []
    for path, (key, units, original_hash) in used.items():
        if hashlib.sha256(path.read_bytes()).hexdigest() != original_hash:
            raise ValueError("Analysis input changed during execution")
        f = pd.read_csv(path, encoding="utf-8-sig")
        date_column = next((c for c in ("date", "as_of_date", "signal_date") if c in f), None)
        dates = pd.to_datetime(f[date_column], errors="coerce") if date_column else pd.Series([], dtype="datetime64[ns]")
        audit_rows.append({"series": key, "file_path": path.relative_to(ROOT).as_posix(), "sha256": original_hash,
                           "rows": len(f), "units": units, "start_date": dates.min(), "end_date": dates.max(),
                           "invalid_dates": int(dates.isna().sum()), "duplicate_dates": int(dates.duplicated().sum()) if date_column else 0,
                           "date_column": date_column or "none", "read_only_input": True})
    save(pd.DataFrame(audit_rows), "input_audit")
    regime_summary = json.loads((snap / "regime_summary.json").read_text(encoding="utf-8"))

    write_charts(outdir, cfg, as_of, regimes, daily, uncertainty, cot, correlations, trace, active_name, near, far)
    context = dict(cfg=cfg, as_of=as_of, names=NAMES, obs=obs, uncertainty=uncertainty, sensitivity=sensitivity,
                   temporal=temporal, by_year=by_year, daily=daily, quote=quote, active=active, active_quote=active_quote,
                   active_name=active_name, near=near, far=far, revised_prices=revised_prices, overlap=overlap,
                   trace=trace, location=location.iloc[0], monthly=monthly, cot=cot, unknown_reports=unknown_reports,
                   appended_reports=appended_reports, correlations=correlations, macro_latest=macro_latest,
                   regime_summary=regime_summary, manifest=manifest, input_files=len(used))
    (ROOT / cfg["report"]).write_text(build_report(**context), encoding="utf-8")

    strict = sensitivity.loc[sensitivity["sample"].eq("exclude_return_or_volume_suspects")]
    cot_latest = cot.iloc[-1]
    results = {
        "analysis_id": cfg["analysis_id"], "as_of": str(as_of.date()), "network_requests_in_this_script": 0,
        "snapshot_network_collection": manifest["network_collection_performed"], "input_files": len(used),
        "monthly_signals": len(regimes), "monthly_horizon_observations": len(obs), "model_refit": False,
        "price_date": str(quote.date.date()), "continuous_price": float(quote.value), "active_contract": active_name,
        "active_price": float(active_quote.value), "recent_active_3d": float(active_quote.trailing_return_3d),
        "recent_active_5d": float(active_quote.trailing_return_5d), "recent_active_10d": float(active_quote.trailing_return_10d),
        "latest_saved_regime": regime_summary["latest"]["Final_Regime"], "regime_date": regime_summary["effective_date"],
        "cot_as_of": str(cot_latest.as_of_date.date()), "cot_release": str(cot_latest.release_date.date()),
        "cot_net": int(cot_latest.managed_money_net), "cot_net_oi": float(cot_latest.managed_money_net_oi),
        "cot_percentile_52": float(cot_latest.net_oi_trailing_52_report_percentile),
        "maximum_roll_median_change_pp": float(100 * strict.median_change_vs_all.abs().max()),
        "maximum_roll_positive_rate_change_pp": float(100 * strict.positive_rate_change_vs_all.abs().max()),
        "report": cfg["report"], "charts": cfg["output_dir"] + "/silver_overview.html",
    }
    (outdir / "summary.json").write_text(json.dumps(results, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


def write_charts(outdir, cfg, as_of, regimes, daily, uncertainty, cot, correlations, trace, active_name, near, far):
    figures = []
    fig = go.Figure(go.Scatter(x=daily.date, y=daily.value, name="Yahoo SI=F Close", line=dict(color="#cbd5e1", width=1.3)))
    for label in ORDER:
        fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", marker=dict(size=10, color=COLORS[label]), name=NAMES[label]))
    for _, run in regimes.groupby("run_id", sort=True):
        fig.add_vrect(x0=run.date.min().to_period("M").start_time, x1=run.date.max().to_period("M").end_time,
                      fillcolor=COLORS[run.iloc[0].regime], opacity=.10, line_width=0)
    fig.update_layout(title="은 연속선물: 해당 월의 사후 레짐 분류 (2026년은 학습 밖)", yaxis_title="USD / troy oz",
                      xaxis=dict(rangeslider=dict(visible=True)), height=460)
    figures.append(fig)

    fig = make_subplots(rows=1, cols=3, subplot_titles=[f"{h}거래일" for h in cfg["horizons"]], shared_yaxes=True)
    for j, horizon in enumerate(cfg["horizons"], 1):
        group = uncertainty.loc[uncertainty.horizon_days.eq(horizon) & uncertainty.regime.ne("All")].set_index("regime").loc[ORDER].reset_index()
        labels = [f"{NAMES[r.regime]} (n={r.n_valid}, 구간={r.n_episodes})" for r in group.itertuples(index=False)]
        fig.add_trace(go.Scatter(x=100 * group["median"], y=labels, mode="markers", name=f"{horizon}일 중앙값",
            marker=dict(size=11, color=[COLORS[r] for r in ORDER]), error_x=dict(type="data", symmetric=False, color="#cbd5e1", thickness=2, width=4,
            array=100 * (group.p90 - group["median"]), arrayminus=100 * (group["median"] - group.p10)),
            customdata=np.column_stack([100 * group.p10, 100 * group.p90, 100 * group.positive_rate]),
            hovertemplate="%{y}<br>중앙값 %{x:.2f}%<br>p10 %{customdata[0]:.2f}% / p90 %{customdata[1]:.2f}%<br>상승 비율 %{customdata[2]:.1f}%<extra></extra>"), row=1, col=j)
        fig.add_vline(x=0, line_dash="dot", row=1, col=j)
        fig.update_xaxes(title_text="수익률 (%)", row=1, col=j)
    fig.update_layout(title="월말 이후 은 분포: 점=중앙값, 선=p10–p90 (예측 신뢰구간 아님)", showlegend=False, height=450, margin=dict(l=280))
    figures.append(fig)

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Scatter(x=trace.date, y=trace.Close, name="SI=F 연속선물", line=dict(color="#cbd5e1")))
    fig.add_trace(go.Scatter(x=trace.date, y=trace[f"{active_name}_close"], name=f"{active_name} (12월물)", line=dict(color="#38bdf8")))
    fig.add_trace(go.Bar(x=trace.date, y=trace.Volume, name="SI=F 거래량", marker_color="#fb7185", opacity=.55), secondary_y=True)
    fig.add_trace(go.Bar(x=trace.date, y=trace[f"{active_name}_volume"], name=f"{active_name} 거래량", marker_color="#4ade80", opacity=.35), secondary_y=True)
    fig.update_yaxes(title_text="USD / troy oz", secondary_y=False)
    fig.update_yaxes(title_text="계약 (로그)", type="log", secondary_y=True)
    fig.update_layout(title="최근 연속선물과 거래 활발 월물 · 연속선물은 만기 근월물을 따라감", height=420, barmode="overlay")
    figures.append(fig)

    position = cot.loc[cot.as_of_date.ge("2016-01-01")]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=.12)
    for column, name, color in [("managed_money_net", "Managed Money", "#38bdf8"), ("producer_net", "Producer/Merchant", "#fb7185"),
                                ("swap_net", "Swap Dealer", "#4ade80")]:
        fig.add_trace(go.Scatter(x=position.as_of_date, y=position[column] / 1000, name=name, line=dict(color=color)), row=1, col=1)
    fig.add_trace(go.Scatter(x=position.as_of_date, y=100 * position.net_oi_trailing_52_report_percentile,
                             name="MM 순포지션/OI 52보고서 백분위", line=dict(color="#fbbf24")), row=2, col=1)
    fig.add_hline(y=80, line_dash="dot", row=2, col=1)
    fig.add_hline(y=20, line_dash="dot", row=2, col=1)
    fig.update_yaxes(title_text="천 계약 (순)", row=1, col=1)
    fig.update_yaxes(title_text="백분위", range=[0, 100], row=2, col=1)
    fig.update_layout(title="CFTC Silver Futures Only · 기준일과 발표일 구분 (미확인 발표일 제외)", height=540)
    figures.append(fig)

    fig = go.Figure()
    for period, name in [("2009_2025", "2009–2025 (신용은 2023부터)"), ("2026_to_snapshot", "2026년 관측 구간")]:
        c = correlations.loc[correlations.period.eq(period) & correlations["sample"].eq("exclude_return_suspects")]
        fig.add_trace(go.Bar(x=c.series, y=c.spearman, name=name, text=[f"n={n}" for n in c.n_pairs], textposition="auto"))
    fig.update_layout(title="은 일간 수익률과 같은 날짜 변화의 Spearman 상관 (선행 신호 아님)", barmode="group", height=380, yaxis_title="상관계수")
    figures.append(fig)

    recent = daily.loc[daily.date.ge("2020-01-01")]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=.12)
    fig.add_trace(go.Scatter(x=recent.date, y=100 * recent.volatility_20d_annualized, name="20거래일 연율 변동성", line=dict(color="#fb7185")), row=1, col=1)
    fig.add_trace(go.Scatter(x=recent.date, y=100 * recent.drawdown_from_252obs_high, name="직전 252관측 고점 대비", line=dict(color="#38bdf8")), row=2, col=1)
    fig.update_yaxes(title_text="%", row=1, col=1)
    fig.update_yaxes(title_text="%", row=2, col=1)
    fig.update_layout(title="은 연속선물의 변동성과 고점 대비 위치 (롤 영향 포함 가능)", height=520)
    figures.append(fig)

    blocks = []
    for i, fig in enumerate(figures):
        fig.update_layout(template="plotly_dark", paper_bgcolor="#0f172a", plot_bgcolor="#0f172a",
                          font=dict(family="Malgun Gothic, Arial", size=12), margin=dict(t=80, b=40))
        blocks.append(fig.to_html(full_html=False, include_plotlyjs=True if i == 0 else False, div_id=f"silver-figure-{i}"))
    html_document = ("<!doctype html><html lang='ko'><meta charset='utf-8'><title>은 매크로 1차 분석</title>"
        "<style>body{background:#0f172a;color:#e2e8f0;font-family:'Malgun Gothic',Arial;margin:24px;}section{margin:24px 0;border:1px solid #334155;border-radius:8px;padding:12px;}h1{font-size:24px;}p{line-height:1.7}</style>"
        f"<h1>은 매크로 1차 분석 · {as_of:%Y-%m-%d}</h1><p>저장된 자료 기준: 가격 {daily.date.iloc[-1]:%Y-%m-%d}, COT 기준 {cot.as_of_date.iloc[-1]:%Y-%m-%d} / 발표 {cot.release_date.iloc[-1]:%Y-%m-%d}.<br>"
        "레짐 분포는 2009–2025의 표본 내 기술적 비교입니다. 선물 롤·비용·증거금 수익률을 반영한 전략 백테스트가 아닙니다.<br>"
        "모든 차트는 오프라인에서 작동하며 MOVE/API 키가 포함되지 않습니다.</p>"
        + "".join(f"<section>{b}</section>" for b in blocks) + "</html>")
    (outdir / "silver_overview.html").write_text("\n".join(line.rstrip() for line in html_document.splitlines()) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
