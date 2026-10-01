"""Silver integrated research: Part 1 macro history, Part 2 positioning/seasonality/state,
Part 3 actual-contract structure and conditional plan. Reads only the pinned snapshot and
repository inputs; writes CSVs, PNG figures and report_data.json for the PDF renderer."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analysis.conditional_returns import compute_forward_observations
from src.analysis.silver_research import (HISTORICAL_END, HORIZONS, assign_bucket, attach_asof, bh_fdr,
                                          evidence_grade, fibonacci, historical_rows, interaction_cells,
                                          lag_daily, monotonicity, monthly_available, newey_west_ols,
                                          quantile_edges, rolling_spearman, spearman_nonoverlap,
                                          support_resistance, target_panel, technical_indicators,
                                          technical_state, trade_plans, weekly_bars)

plt.rcParams.update({"font.family": "Malgun Gothic", "axes.unicode_minus": False, "figure.dpi": 110,
                     "axes.grid": True, "grid.alpha": 0.3, "axes.spines.top": False, "axes.spines.right": False})
REGIME_KO = {"Disinflationary_Slowdown": "디스인플레이션 둔화", "High_Inflation_Slowdown": "고물가 둔화",
             "Overheating_Late_Expansion": "과열 후기 확장", "Reflation_Recovery": "리플레이션 회복"}
REGIME_ORDER = list(REGIME_KO)


def main() -> int:
    cfg = yaml.safe_load((ROOT / "config/silver_research_v1.yaml").read_text(encoding="utf-8"))
    snap, out = ROOT / cfg["snapshot_dir"], ROOT / cfg["output_dir"]
    fig_dir = out / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((snap / "provenance.json").read_text(encoding="utf-8"))
    for item in manifest["files"]:
        if hashlib.sha256((ROOT / item["path"]).read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError(f"snapshot hash mismatch: {item['path']}")
    csvs: dict[str, pd.DataFrame] = {}
    figures: list[dict] = []

    def save(name: str, frame: pd.DataFrame, part: str, desc: str) -> None:
        frame.to_csv(out / name, index=False, encoding="utf-8-sig", date_format="%Y-%m-%d")
        csvs[name] = frame
        catalog.append({"part": part, "file": name, "rows": len(frame), "cols": frame.shape[1], "desc": desc})

    def figure(name: str, title: str, caption: str, part: str) -> None:
        plt.tight_layout()
        plt.savefig(fig_dir / name, dpi=130)
        plt.close("all")
        figures.append({"file": f"figures/{name}", "title": title, "caption": caption, "part": part})

    catalog: list[dict] = []
    team = lambda name: pd.read_csv(snap / f"team_{name}.csv", encoding="utf-8-sig")

    # ------------------------------------------------------------ targets
    prices = pd.read_csv(snap / "SI_continuous_daily.csv", encoding="utf-8-sig")
    rflags = pd.read_csv(ROOT / cfg["return_flags"])
    vflags = pd.read_csv(ROOT / cfg["volume_flags"])
    panel = target_panel(prices, rflags.loc[rflags.ticker.eq("SI=F"), "date"], vflags.loc[vflags.ticker.eq("SI=F"), "date"])
    panel["drawdown_252"] = panel.Close / panel.Close.rolling(252, min_periods=252).max() - 1

    # ------------------------------------------------------------ daily macro (lagged one session)
    def series(name):
        s = team(name)[["date", "value"]].copy()
        s["date"] = pd.to_datetime(s["date"])
        return s.dropna().sort_values("date").drop_duplicates("date").reset_index(drop=True)

    daily_specs = []

    def add_daily(source, label, transform, column, value_fn):
        s = series(source)
        s["value"] = value_fn(s["value"])
        lagged = lag_daily(s, column, cfg["daily_macro_lag_sessions"])
        lagged = lagged.rename(columns={"date": f"{column}_date"})
        nonlocal_panel[0] = pd.merge_asof(nonlocal_panel[0].sort_values("date"), lagged.sort_values(f"{column}_date"),
                                          left_on="date", right_on=f"{column}_date", direction="backward",
                                          tolerance=pd.Timedelta("7D")).drop(columns=f"{column}_date")
        daily_specs.append({"variable": label, "transform": transform, "column": column, "frequency": "daily",
                            "block": "macro"})

    nonlocal_panel = [panel]
    add_daily("DXY", "DXY", "level", "DXY_level", lambda v: v)
    add_daily("DXY", "DXY", "5D_return", "DXY_ret5", lambda v: v.pct_change(5, fill_method=None))
    add_daily("DXY", "DXY", "20D_return", "DXY_ret20", lambda v: v.pct_change(20, fill_method=None))
    for src, lab in (("DGS2", "US 2Y"), ("DGS10", "US 10Y"), ("REAL10", "US 10Y real yield")):
        add_daily(src, lab, "level", f"{src}_level", lambda v: v)
        add_daily(src, lab, "5D_bp_change", f"{src}_chg5", lambda v: v.diff(5) * 100)
        add_daily(src, lab, "20D_bp_change", f"{src}_chg20", lambda v: v.diff(20) * 100)
    add_daily("CURVE_10_2", "2s10s", "level", "CURVE_level", lambda v: v)
    add_daily("CURVE_10_2", "2s10s", "20D_bp_change", "CURVE_chg20", lambda v: v.diff(20) * 100)
    add_daily("VIX", "VIX", "level", "VIX_level", lambda v: v)
    add_daily("VIX", "VIX", "5D_change", "VIX_chg5", lambda v: v.diff(5))
    add_daily("VIX", "VIX", "20D_change", "VIX_chg20", lambda v: v.diff(20))
    add_daily("SKEW", "SKEW", "level", "SKEW_level", lambda v: v)
    add_daily("NQ", "Nasdaq100 Futures", "5D_return", "NQ_ret5", lambda v: v.pct_change(5, fill_method=None))
    add_daily("NQ", "Nasdaq100 Futures", "20D_return", "NQ_ret20", lambda v: v.pct_change(20, fill_method=None))
    add_daily("HG", "Copper Futures", "5D_return", "HG_ret5", lambda v: v.pct_change(5, fill_method=None))
    add_daily("HG", "Copper Futures", "20D_return", "HG_ret20", lambda v: v.pct_change(20, fill_method=None))
    add_daily("GC", "Gold Futures", "20D_return", "GC_ret20", lambda v: v.pct_change(20, fill_method=None))
    add_daily("ZW", "Wheat Futures", "20D_return", "ZW_ret20", lambda v: v.pct_change(20, fill_method=None))
    add_daily("DFF", "Fed Funds Rate", "level", "DFF_level", lambda v: v)
    add_daily("FWD5Y5Y", "5Y5Y inflation expectation", "level", "FWD5Y5Y_level", lambda v: v)
    panel = nonlocal_panel[0].sort_values("date").reset_index(drop=True)

    # ------------------------------------------------------------ monthly macro (publication lag)
    macro = team("regime_macro.csv") if False else pd.read_csv(snap / "team_regime_macro.csv", encoding="utf-8-sig")
    macro = macro.rename(columns={"AsOf_Date": "date"})
    ism_m = series("ISM_MFG").rename(columns={"value": "ISM_MFG"})
    ism_s = series("ISM_SVC").rename(columns={"value": "ISM_SVC"})
    unrate = series("UNRATE").rename(columns={"value": "UNRATE"})
    icsa = series("ICSA").set_index("date")["value"].rolling(4).mean().resample("ME").last().rename("ICSA_4W").reset_index()
    gdp = series("REAL_GDP")
    gdp["GDP_YoY"] = gdp["value"].pct_change(4, fill_method=None) * 100
    monthly = macro[["date", "Growth_Momentum", "Inflation_Momentum"]].copy()
    for extra in (ism_m, ism_s, unrate, icsa, gdp[["date", "GDP_YoY"]]):
        e = extra.copy()
        e["period"] = pd.to_datetime(e["date"]).dt.to_period("M")
        monthly["period"] = pd.to_datetime(monthly["date"]).dt.to_period("M")
        monthly = monthly.merge(e.drop(columns="date"), on="period", how="outer").drop(columns="period")
        monthly["date"] = monthly["date"].fillna(pd.Series(dtype="datetime64[ns]"))
    # rebuild a clean month index
    parts = [macro[["date", "Growth_Momentum", "Inflation_Momentum"]]]
    for extra, cols in ((ism_m, ["ISM_MFG"]), (ism_s, ["ISM_SVC"]), (unrate, ["UNRATE"]), (icsa, ["ICSA_4W"]),
                        (gdp, ["GDP_YoY"])):
        p = extra[["date", *cols]].copy()
        p["period"] = pd.to_datetime(p["date"]).dt.to_period("M")
        parts.append(p.drop(columns="date").drop_duplicates("period", keep="last").set_index("period"))
    base = parts[0].copy()
    base["period"] = pd.to_datetime(base["date"]).dt.to_period("M")
    base = base.drop(columns="date").drop_duplicates("period", keep="last").set_index("period")
    monthly = base.join(parts[1:], how="outer").sort_index()
    monthly["GDP_YoY"] = monthly["GDP_YoY"].ffill(limit=2)  # quarterly value applies to its quarter
    monthly["Growth_Momentum_1M"] = monthly["Growth_Momentum"].diff()
    monthly["Inflation_Momentum_1M"] = monthly["Inflation_Momentum"].diff()
    monthly["ISM_MFG_d50"] = monthly["ISM_MFG"] - 50
    monthly["ISM_MFG_1M"] = monthly["ISM_MFG"].diff()
    monthly["ISM_SVC_d50"] = monthly["ISM_SVC"] - 50
    monthly["ICSA_1M"] = monthly["ICSA_4W"].diff()
    monthly["UNRATE_3M"] = monthly["UNRATE"].diff(3)
    monthly = monthly.reset_index()
    monthly["date"] = monthly["period"].dt.to_timestamp("M")
    mcols = [c for c in monthly.columns if c not in ("period", "date")]
    avail = monthly_available(monthly[["date", *mcols]], mcols, cfg["monthly_publication_lag_months"])
    panel = attach_asof(panel, avail.drop(columns="period"), "available_from")
    monthly_specs = [
        ("Growth_Momentum", "level", "Growth_Momentum"), ("Growth_Momentum", "1M_change", "Growth_Momentum_1M"),
        ("Inflation_Momentum", "level", "Inflation_Momentum"), ("Inflation_Momentum", "1M_change", "Inflation_Momentum_1M"),
        ("ISM Manufacturing PMI", "level", "ISM_MFG"), ("ISM Manufacturing PMI", "distance_from_50", "ISM_MFG_d50"),
        ("ISM Manufacturing PMI", "1M_change", "ISM_MFG_1M"), ("ISM Services PMI", "distance_from_50", "ISM_SVC_d50"),
        ("Initial Claims 4W MA", "level", "ICSA_4W"), ("Initial Claims 4W MA", "1M_change", "ICSA_1M"),
        ("Unemployment Rate", "level", "UNRATE"), ("Unemployment Rate", "3M_change", "UNRATE_3M"),
        ("Real GDP growth", "YoY", "GDP_YoY"),
    ]
    specs = [{"variable": v, "transform": t, "column": c, "frequency": "monthly", "block": "macro"}
             for v, t, c in monthly_specs] + daily_specs
    panel["month_end"] = panel["date"].dt.to_period("M") != panel["date"].shift(-1).dt.to_period("M")

    # ------------------------------------------------------------ CFTC (usable the session after release)
    cot = pd.read_csv(ROOT / cfg["cot"], encoding="utf-8-sig", dtype={"CFTC_Contract_Market_Code": str})
    cot = cot.loc[cot.release_date_source.ne("unknown_shutdown")].copy()
    for c in ("Open_Interest_All", "M_Money_Positions_Long_All", "M_Money_Positions_Short_All",
              "Prod_Merc_Positions_Long_All", "Prod_Merc_Positions_Short_All", "Swap_Positions_Long_All",
              "Swap__Positions_Short_All"):
        cot[c] = pd.to_numeric(cot[c], errors="coerce")
    cot["as_of_date"] = pd.to_datetime(cot.as_of_date)
    cot["release_date"] = pd.to_datetime(cot.release_date)
    cot = cot.sort_values("as_of_date").reset_index(drop=True)
    oi = cot.Open_Interest_All
    cot["MM_net"] = cot.M_Money_Positions_Long_All - cot.M_Money_Positions_Short_All
    cot["MM_net_oi"] = cot.MM_net / oi * 100
    cot["MM_chg4"] = cot.MM_net_oi.diff(4)
    cot["MM_pct52"] = cot.MM_net_oi.rolling(52, min_periods=52).apply(
        lambda v: (np.sum(v < v[-1]) + .5 * np.sum(v == v[-1])) / len(v) * 100, raw=True)
    cot["PM_net_oi"] = (cot.Prod_Merc_Positions_Long_All - cot.Prod_Merc_Positions_Short_All) / oi * 100
    cot["SD_net_oi"] = (cot.Swap_Positions_Long_All - cot.Swap__Positions_Short_All) / oi * 100
    cot["available_from"] = cot.release_date + pd.Timedelta("1D")
    cot_cols = ["MM_net", "MM_net_oi", "MM_chg4", "MM_pct52", "PM_net_oi", "SD_net_oi"]
    panel = attach_asof(panel, cot[["available_from", "as_of_date", *cot_cols]], "available_from")
    panel["cot_first_session"] = panel["as_of_date"].ne(panel["as_of_date"].shift(1)) & panel["as_of_date"].notna()
    save("si_cftc_panel.csv", cot[["as_of_date", "release_date", "release_date_source", "Open_Interest_All",
                                   "M_Money_Positions_Long_All", "M_Money_Positions_Short_All", *cot_cols]],
         "Part 2", "CFTC Disaggregated 은 포지션 패널")
    part2_specs = [
        {"variable": "Managed Money net", "transform": "% of OI", "column": "MM_net_oi", "frequency": "weekly", "block": "positioning"},
        {"variable": "Managed Money net", "transform": "4W change %OI", "column": "MM_chg4", "frequency": "weekly", "block": "positioning"},
        {"variable": "Managed Money net", "transform": "52-report percentile", "column": "MM_pct52", "frequency": "weekly", "block": "positioning"},
        {"variable": "Producer/Merchant net", "transform": "% of OI", "column": "PM_net_oi", "frequency": "weekly", "block": "positioning"},
        {"variable": "Swap Dealer net", "transform": "% of OI", "column": "SD_net_oi", "frequency": "weekly", "block": "positioning"},
        {"variable": "Silver trend", "transform": "20D return", "column": "ret_20d", "frequency": "daily", "block": "price state"},
        {"variable": "Silver trend", "transform": "60D return", "column": "ret_60d", "frequency": "daily", "block": "price state"},
        {"variable": "Silver volatility", "transform": "HV20 level", "column": "HV20", "frequency": "daily", "block": "price state"},
        {"variable": "Silver volatility", "transform": "HV5/HV20", "column": "HV5_HV20", "frequency": "daily", "block": "price state"},
        {"variable": "Silver drawdown", "transform": "from 252D high", "column": "drawdown_252", "frequency": "daily", "block": "price state"},
    ]
    save("si_target_panel.csv", panel, "Part 1", "은 연속선물 목표 패널과 정렬된 설명변수")

    # ------------------------------------------------------------ relationships (shared engine)
    def observation_mask(spec, h):
        m = historical_rows(panel, h) & panel[spec["column"]].notna()
        if spec["frequency"] == "monthly":
            m &= panel["month_end"]
        elif spec["frequency"] == "weekly":
            m &= panel["cot_first_session"]
        return m

    def relationships(spec_list, tag):
        rows, buckets, rolls = [], [], []
        for spec in spec_list:
            col = spec["column"]
            hist_values = panel.loc[historical_rows(panel, 20) & panel[col].notna(), col]
            edges = quantile_edges(hist_values)
            for h in HORIZONS:
                m = observation_mask(spec, h)
                step = 1 if spec["frequency"] != "daily" else h
                r = spearman_nonoverlap(panel.loc[m, col], panel.loc[m, f"fwd_{h}d"], step)
                clean = m & ~panel[f"roll_suspect_{h}d"]
                r_clean = spearman_nonoverlap(panel.loc[clean, col], panel.loc[clean, f"fwd_{h}d"], step)
                x = panel.loc[m, col]
                z = (x - x.mean()) / x.std(ddof=0)
                lags = max(h - 1, 0) if spec["frequency"] == "daily" else (1 if spec["frequency"] == "weekly" else 1)
                reg = newey_west_ols(panel.loc[m, f"fwd_{h}d"].to_numpy(), z.to_numpy(), lags)
                rows.append({**spec, "horizon": h, "n": r["n"], "n_nonoverlap": r["n_nonoverlap"], "rho": r["rho"],
                             "pearson": r["pearson"], "p": r["p"], "rho_ex_roll": r_clean["rho"],
                             "hac_beta_per_sd": reg["beta"], "hac_t": reg["t"]})
                b = assign_bucket(panel.loc[m, col], edges)
                g = pd.DataFrame({"bucket": b, "y": panel.loc[m, f"fwd_{h}d"]}).dropna().groupby("bucket")["y"]
                for k, grp in g:
                    buckets.append({**spec, "horizon": h, "bucket": int(k), "n": len(grp), "median": grp.median(),
                                    "positive_rate": (grp > 0).mean()})
            m20 = observation_mask(spec, 20)
            roll = rolling_spearman(panel.loc[m20, "date"], panel.loc[m20, col], panel.loc[m20, "fwd_20d"],
                                    min_obs=60 if spec["frequency"] == "daily" else 30)
            if len(roll):
                roll.insert(0, "column", col)
                rolls.append(roll)
        rel = pd.DataFrame(rows)
        rel["q"] = bh_fdr(rel["p"])
        bk = pd.DataFrame(buckets)
        rl = pd.concat(rolls, ignore_index=True) if rolls else pd.DataFrame()
        ev = []
        for spec in spec_list:
            sub = rel.loc[rel.column.eq(spec["column"])].set_index("horizon")
            rho20 = sub.loc[20, "rho"]
            same_roll = np.sign(sub.loc[20, "rho_ex_roll"]) == np.sign(rho20)
            share = np.nan
            if len(rl) and spec["column"] in set(rl.column):
                rr = rl.loc[rl.column.eq(spec["column"]), "rho"]
                share = float((np.sign(rr) == np.sign(rho20)).mean())
            mono = monotonicity(bk.loc[bk.column.eq(spec["column"]) & bk.horizon.eq(20)].set_index("bucket")["median"]) if len(bk) else np.nan
            grade = evidence_grade(sub.loc[20, "q"], sub["q"].min(), bool(same_roll), share if pd.notna(share) else 0)
            ev.append({**spec, "rho_5": sub.loc[5, "rho"], "rho_10": sub.loc[10, "rho"], "rho_20": rho20,
                       "q_20": sub.loc[20, "q"], "q_min": sub["q"].min(), "n_20": sub.loc[20, "n"],
                       "rho_20_ex_roll": sub.loc[20, "rho_ex_roll"], "roll_check": "stable direction" if same_roll else "sign flips",
                       "rolling_same_sign_share": share, "bucket_monotonicity_20": mono, "grade": grade})
        return rel, bk, rl, pd.DataFrame(ev)

    rel1, bk1, rl1, ev1 = relationships(specs, "part1")
    save("si_macro_relationships.csv", rel1, "Part 1", "매크로 변수와 은 5·10·20일 선행수익률 관계")
    save("si_macro_bucket_analysis.csv", bk1, "Part 1", "매크로 분위수 구간 분석")
    save("si_relationship_stability.csv", rl1, "Part 1", "3년 rolling Spearman 안정성")
    save("si_macro_evidence_table.csv", ev1, "Part 1", "매크로 관계 종합 증거표")
    rel2, bk2, rl2, ev2 = relationships(part2_specs, "part2")
    save("si_part2_relationships.csv", rel2, "Part 2", "포지셔닝·가격 상태 변수 관계")
    save("si_part2_bucket_analysis.csv", bk2, "Part 2", "포지셔닝·가격 상태 분위수 구간")
    save("si_part2_evidence_table.csv", ev2, "Part 2", "Part 2 관계 종합 증거표")

    # ------------------------------------------------------------ regime distributions
    regimes = pd.read_csv(ROOT / cfg["regimes"])
    regimes["date"] = pd.to_datetime(regimes["date"])
    obs = []
    hist_prices = prices.loc[pd.to_datetime(prices.date) <= HISTORICAL_END + pd.Timedelta("40D")]
    fo = compute_forward_observations(regimes, hist_prices, asset="SI", ticker="SI=F", horizons=[5, 10, 20])
    fo = fo.loc[fo.exit_date <= HISTORICAL_END]
    save("si_regime_forward_returns.csv", fo, "Part 1", "고정 레짐 월말 신호의 선행수익률 관측치")
    reg_rows = []
    for h in HORIZONS:
        for regime in REGIME_ORDER:
            v = fo.loc[fo.horizon_days.eq(h) & fo.regime.eq(regime), "forward_return"].dropna()
            reg_rows.append({"horizon": h, "regime": regime, "regime_ko": REGIME_KO[regime], "n": len(v),
                             "median": v.median(), "positive_rate": (v > 0).mean(), "p10": v.quantile(.1),
                             "p90": v.quantile(.9), "episodes": fo.loc[fo.horizon_days.eq(h) & fo.regime.eq(regime), "run_id"].nunique()})
    regsum = pd.DataFrame(reg_rows)
    save("si_regime_distribution_summary.csv", regsum, "Part 1", "레짐별 분포 요약")

    # ------------------------------------------------------------ seasonality
    hist20 = panel.loc[historical_rows(panel, 20)].copy()
    hist20["month"] = hist20.date.dt.month
    hist20["year"] = hist20.date.dt.year
    season = hist20.groupby("month")["fwd_20d"].agg(["median", "count"]).reset_index()
    season["positive_rate"] = hist20.groupby("month")["fwd_20d"].apply(lambda s: (s > 0).mean()).values
    save("si_seasonality.csv", season, "Part 2", "달력 월별 20일 선행수익률")
    sens = []
    for mth, label in ((10, "10월"), (11, "11월")):
        sub = hist20.loc[hist20.month.eq(mth)]
        yearly = sub.groupby("year")["fwd_20d"].median()
        sens.append({"month": label, "daily_n": len(sub), "years": sub.year.nunique(), "daily_median": sub.fwd_20d.median(),
                     "year_median": yearly.median(), "positive_year_share": (yearly > 0).mean()})
    seas_sens = pd.DataFrame(sens)
    save("si_seasonality_year_sensitivity.csv", seas_sens, "Part 2", "10·11월 연도 단위 계절성 민감도")

    # ------------------------------------------------------------ interactions (non-overlapping 20D grid)
    grid = panel.loc[historical_rows(panel, 20)].iloc[::20].copy()
    reg_m = regimes.assign(period=regimes.date.dt.to_period("M"))[["period", "regime"]]
    grid["period"] = grid.date.dt.to_period("M")
    grid = grid.merge(reg_m, on="period", how="left")

    def terc(s):
        e = quantile_edges(s, 3)
        return assign_bucket(s, e).map({1: "T1 낮음", 2: "T2 중간", 3: "T3 높음"})
    for col in ("MM_pct52", "Growth_Momentum", "ret_60d", "DXY_ret20", "REAL10_chg20", "HV20", "ret_20d"):
        grid[f"{col}_t"] = terc(grid[col])
    pairs = [("regime", "MM_pct52_t"), ("Growth_Momentum_t", "ret_60d_t"), ("DXY_ret20_t", "REAL10_chg20_t"),
             ("HV20_t", "ret_20d_t"), ("regime", "ret_60d_t")]
    inter = pd.concat([interaction_cells(grid, a, b, "fwd_20d", min_n=cfg["min_interaction_n"],
                                         permutations=cfg["permutation"]["replications"],
                                         bootstrap=cfg["bootstrap"]["replications"], seed=cfg["permutation"]["seed"])
                       for a, b in pairs], ignore_index=True)
    factor_ko = {"regime": "레짐", "MM_pct52_t": "관리자금 백분위", "Growth_Momentum_t": "Growth Momentum",
                 "ret_60d_t": "은 60일 수익률", "DXY_ret20_t": "달러 20일 수익률", "REAL10_chg20_t": "실질금리 20일 변화",
                 "HV20_t": "은 HV20", "ret_20d_t": "은 20일 수익률"}
    inter["factor_a"] = inter.factor_a.map(factor_ko)
    inter["factor_b"] = inter.factor_b.map(factor_ko)
    inter["bucket_a"] = inter.bucket_a.replace(REGIME_KO)
    save("si_interaction_robustness.csv", inter, "Part 2", "상호작용 셀 permutation·bootstrap 강건성")

    # ------------------------------------------------------------ OOS current state
    latest_macro = macro.dropna(subset=["Growth_Momentum"]).iloc[-1]
    last_row = panel.iloc[-1]

    def latest_daily(name, fn):
        s = series(name)
        s["v"] = fn(s["value"])
        r = s.dropna().iloc[-1]
        return float(r["v"]), r["date"].strftime("%Y-%m-%d")
    regime_now = json.loads((snap / "team_regime_summary.json").read_text(encoding="utf-8"))
    ev_lookup = pd.concat([ev1, ev2]).set_index("column")
    oos = []
    for label, col, value, when in [
        ("Growth Momentum", "Growth_Momentum", float(latest_macro.Growth_Momentum), latest_macro.date),
        ("Inflation Momentum", "Inflation_Momentum", float(latest_macro.Inflation_Momentum), latest_macro.date),
        ("DXY 20일 수익률", "DXY_ret20", *latest_daily("DXY", lambda v: v.pct_change(20, fill_method=None))),
        ("미국 10년 실질금리", "REAL10_level", *latest_daily("REAL10", lambda v: v)),
        ("실질금리 20일 변화 bp", "REAL10_chg20", *latest_daily("REAL10", lambda v: v.diff(20) * 100)),
        ("VIX", "VIX_level", *latest_daily("VIX", lambda v: v)),
        ("ISM 제조업 PMI", "ISM_MFG", *latest_daily("ISM_MFG", lambda v: v)),
        ("관리자금 순포지션 %OI", "MM_net_oi", float(cot.MM_net_oi.iloc[-1]), cot.as_of_date.iloc[-1].strftime("%Y-%m-%d")),
        ("관리자금 52보고서 백분위", "MM_pct52", float(cot.MM_pct52.iloc[-1]), cot.as_of_date.iloc[-1].strftime("%Y-%m-%d")),
        ("은 60일 수익률", "ret_60d", float(last_row.ret_60d), last_row.date.strftime("%Y-%m-%d")),
        ("은 HV20", "HV20", float(last_row.HV20), last_row.date.strftime("%Y-%m-%d")),
        ("252일 고점 대비", "drawdown_252", float(last_row.drawdown_252), last_row.date.strftime("%Y-%m-%d")),
    ]:
        e = ev_lookup.loc[col] if col in ev_lookup.index else None
        hist = panel.loc[historical_rows(panel, 20), col].dropna()
        pct = float((hist < value).mean() * 100) if len(hist) else np.nan
        oos.append({"item": label, "column": col, "value": value, "as_of": str(when)[:10], "historical_percentile": pct,
                    "rho_20": float(e["rho_20"]) if e is not None else np.nan,
                    "grade": e["grade"] if e is not None else "n/a"})
    oos = pd.DataFrame(oos)
    save("si_oos_current_state.csv", oos, "Part 1", "2026 OOS 현재 상태와 역사 매핑")

    # ------------------------------------------------------------ Part 3: actual contract
    sc = pd.read_csv(snap / f"{cfg['execution_contract']}_daily.csv", encoding="utf-8-sig")
    daily = technical_indicators(sc)
    weekly = weekly_bars(daily)
    lv = support_resistance(daily)
    fib = fibonacci(daily)
    state = technical_state(daily, weekly, lv)
    long_plan, short_plan = trade_plans(daily, lv)
    save("si_technical_indicators_daily.csv", daily, "Part 3", "SIZ26 일봉 지표")
    save("si_technical_indicators_weekly.csv", weekly, "Part 3", "SIZ26 주봉 지표")
    save("si_support_resistance.csv", pd.DataFrame([lv]), "Part 3", "지지 저항 범위")
    save("si_fibonacci_levels.csv", fib, "Part 3", "252 거래일 Fibonacci")
    save("si_technical_state.csv", pd.DataFrame(state), "Part 3", "기술 상태 분류")
    quotes = pd.read_csv(snap / "curve_quotes.csv", encoding="utf-8-sig")
    month_code = {"F": 1, "G": 2, "H": 3, "J": 4, "K": 5, "M": 6, "N": 7, "Q": 8, "U": 9, "V": 10, "X": 11, "Z": 12}
    quotes["delivery"] = quotes.symbol.map(lambda s: f"20{s[-2:]}-{month_code[s[2]]:02d}")
    quotes["fresh"] = quotes.last_session_date.eq(str(cfg["as_of"])) & quotes.last_session_volume.fillna(0).gt(0)
    quotes["usable"] = quotes.last_session_volume.fillna(0).gt(0)
    active = quotes.set_index("symbol").loc[cfg["execution_contract"]]
    quotes["vs_active"] = quotes.last_price - active.last_price
    save("si_live_futures_curve.csv", quotes, "Part 3", "실제 월물 커브 지연 스냅샷")
    sofr, sofr_date = latest_daily("SOFR", lambda v: v)
    h27 = quotes.set_index("symbol").loc["SIH27"]
    months = 3
    implied_carry = ((h27.last_price / active.last_price) ** (12 / months) - 1) * 100
    lease = sofr - implied_carry
    carry = {"near": cfg["execution_contract"], "far": "SIH27", "near_price": float(active.last_price),
             "far_price": float(h27.last_price), "implied_carry_pct": implied_carry, "sofr_pct": sofr,
             "sofr_date": sofr_date, "implied_lease_pct": lease}

    contracts = cfg["contracts"]
    risk_rows = []
    for plan in (long_plan, short_plan):
        dist = abs(plan.entry - plan.stop)
        for key, spec in contracts.items():
            risk_rows.append({"plan": plan.name, "contract": spec["name"], "multiplier": spec["multiplier"],
                              "tick": spec["tick"], "tick_value": spec["tick_value"], "stop_distance": dist,
                              "risk_per_contract": dist * spec["multiplier"]})
    risk = pd.DataFrame(risk_rows)
    save("si_risk_plan.csv", risk, "Part 3", "계약별 위험 계획")
    plans = pd.DataFrame([{"plan": p.name, "trigger": p.trigger, "entry_low": p.entry_low, "entry_high": p.entry_high,
                           "stop": p.stop, "target1": p.target1, "target2": p.target2, "r1": p.r(p.target1),
                           "r2": p.r(p.target2)} for p in (long_plan, short_plan)])
    save("si_trade_plan.csv", plans, "Part 3", "조건부 거래계획")

    # ------------------------------------------------------------ figures
    hist_fo = fo.loc[fo.horizon_days.eq(20)]
    fig, ax = plt.subplots(figsize=(9, 4.6))
    ax.boxplot([hist_fo.loc[hist_fo.regime.eq(r), "forward_return"].dropna() * 100 for r in REGIME_ORDER],
               tick_labels=[REGIME_KO[r] for r in REGIME_ORDER], showfliers=True)
    ax.axhline(0, color="k", lw=.8)
    ax.set_ylabel("20일 선행수익률 (%)")
    ax.set_title("고정 매크로 레짐별 은 20일 선행수익률 | 2009-11~2025-12 월말 신호")
    figure("p1_regime_box.png", "레짐별 20일 선행수익률 분포", "중앙값과 꼬리 폭을 함께 본다. 과열 후기 확장은 표본이 작다.", "Part 1")
    r20 = regsum.loc[regsum.horizon.eq(20)]
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 3.8))
    axes[0].bar(r20.regime_ko, r20["median"] * 100, color="#2b6cb0"); axes[0].set_title("20일 중앙값 (%)")
    axes[1].bar(r20.regime_ko, r20.positive_rate * 100, color="#2b6cb0"); axes[1].set_title("20일 상승 비율 (%)")
    for a in axes:
        a.tick_params(axis="x", rotation=15)
    figure("p1_regime_bars.png", "레짐별 중앙값과 상승 비율", "레짐 간 차이는 표본 수와 함께 해석한다.", "Part 1")

    def bucket_plot(bk, col, title, fname, caption, part):
        sub = bk.loc[bk.column.eq(col)]
        fig, ax = plt.subplots(figsize=(8.5, 3.8))
        for h, color in zip(HORIZONS, ("#2b6cb0", "#dd6b20", "#2f855a")):
            s = sub.loc[sub.horizon.eq(h)].sort_values("bucket")
            ax.plot(s.bucket, s["median"] * 100, marker="o", color=color, label=f"+{h}D")
        ax.axhline(0, color="k", lw=.8); ax.set_xlabel("역사적 분위수 구간 (낮음→높음)"); ax.set_ylabel("중앙 선행수익률 (%)")
        ax.set_title(title); ax.legend()
        figure(fname, title, caption, part)
    bucket_plot(bk1, "Growth_Momentum", "Growth Momentum 분위수와 은 선행수익률", "p1_growth_bucket.png", "", "Part 1")
    bucket_plot(bk1, "Inflation_Momentum", "Inflation Momentum 분위수와 은 선행수익률", "p1_inflation_bucket.png", "", "Part 1")
    bucket_plot(bk1, "DXY_ret20", "DXY 20일 수익률 분위수와 은 선행수익률", "p1_dxy_bucket.png", "", "Part 1")
    bucket_plot(bk1, "REAL10_level", "미국 10년 실질금리 분위수와 은 선행수익률", "p1_real_bucket.png", "", "Part 1")
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 3.8))
    for ax, col, title in ((axes[0], "VIX_level", "VIX 수준"), (axes[1], "SKEW_level", "SKEW 수준")):
        sub = bk1.loc[bk1.column.eq(col)]
        for h, color in zip(HORIZONS, ("#2b6cb0", "#dd6b20", "#2f855a")):
            s = sub.loc[sub.horizon.eq(h)].sort_values("bucket")
            ax.plot(s.bucket, s["median"] * 100, marker="o", color=color, label=f"+{h}D")
        ax.axhline(0, color="k", lw=.8); ax.set_title(title); ax.legend(fontsize=8)
    figure("p1_vix_skew_bucket.png", "VIX와 SKEW 분위수 분석", "MOVE는 팀 공유 자료에서 제외되어 분석하지 않았다.", "Part 1")
    top = ev1.loc[ev1.grade.ne("weak")].sort_values("q_20")
    top_col = top.column.iloc[0] if len(top) else ev1.sort_values("q_20").column.iloc[0]
    rr = rl1.loc[rl1.column.eq(top_col)]
    fig, ax = plt.subplots(figsize=(9, 3.6))
    ax.plot(rr.window_end, rr.rho, color="#2b6cb0", label="3년 rolling Spearman")
    ax.axhline(float(ev1.set_index("column").loc[top_col, "rho_20"]), ls="--", color="#c53030", label="전체 표본")
    ax.axhline(0, color="k", lw=.8); ax.legend(); ax.set_title(f"rolling 안정성: {top_col} → 은 +20D")
    figure("p1_rolling.png", "선택 관계의 3년 rolling 안정성", "관계의 크기는 시기별로 달라진다.", "Part 1")

    def heatmap(ev, rel, title, fname, caption, part, height):
        labels = [f"{r.variable} | {r.transform}" for r in ev.itertuples()]
        mat = np.array([[rel.loc[rel.column.eq(r.column) & rel.horizon.eq(h), "rho"].iloc[0] for h in HORIZONS]
                        for r in ev.itertuples()])
        fig, ax = plt.subplots(figsize=(8.5, height))
        im = ax.imshow(mat, cmap="coolwarm", vmin=-0.3, vmax=0.3, aspect="auto")
        ax.set_yticks(range(len(labels)), labels, fontsize=7); ax.set_xticks(range(3), [f"+{h}D" for h in HORIZONS])
        ax.grid(False); plt.colorbar(im, ax=ax, label="Spearman rho")
        ax.set_title(title)
        figure(fname, title, caption, part)
    heatmap(ev1, rel1, "Part 1 매크로 → 은 Spearman 증거 히트맵", "p1_heatmap.png",
            "대부분의 변수는 효과가 작거나 horizon별 방향이 다르다.", "Part 1", 10)

    fig, axes = plt.subplots(2, 1, figsize=(9, 5.6), sharex=True)
    c16 = cot.loc[cot.as_of_date.ge("2010-01-01")]
    axes[0].plot(c16.as_of_date, c16.MM_net / 1000, color="#2b6cb0"); axes[0].axhline(0, color="k", lw=.8)
    axes[0].set_ylabel("천 계약"); axes[0].set_title("관리자금 순포지션")
    axes[1].plot(c16.as_of_date, c16.MM_pct52, color="#dd6b20"); axes[1].set_ylabel("백분위")
    axes[1].set_title("순포지션 %OI의 직전 52보고서 백분위")
    figure("p2_cftc_mm.png", "CFTC 관리자금 순포지션", "순매수 상태지만 극단 여부는 백분위로 본다.", "Part 2")
    fig, ax = plt.subplots(figsize=(9, 3.6))
    ax.plot(c16.as_of_date, c16.PM_net_oi, label="Producer/Merchant", color="#c53030")
    ax.plot(c16.as_of_date, c16.SD_net_oi, label="Swap Dealer", color="#2f855a")
    ax.plot(c16.as_of_date, c16.MM_net_oi, label="Managed Money", color="#2b6cb0")
    ax.axhline(0, color="k", lw=.8); ax.set_ylabel("% of OI"); ax.legend(); ax.set_title("참여자별 순포지션 (% of OI)")
    figure("p2_cftc_groups.png", "참여자별 순포지션", "생산·중개와 스왑딜러는 구조적 순매도다.", "Part 2")
    fig, ax = plt.subplots(figsize=(9, 3.6))
    ax.bar(season.month, season["median"] * 100, color="#2b6cb0"); ax.axhline(0, color="k", lw=.8)
    ax.set_xticks(range(1, 13)); ax.set_xlabel("월"); ax.set_ylabel("중앙값 (%)"); ax.set_title("달력 월별 은 20일 선행수익률 중앙값")
    figure("p2_seasonality.png", "달력 월별 20일 선행수익률 중앙값", "중첩 경로와 연도별 변동 때문에 확정 신호로 쓰지 않는다.", "Part 2")
    bucket_plot(bk2, "ret_60d", "은 60일 수익률 분위수와 선행수익률", "p2_momentum_bucket.png", "", "Part 2")
    bucket_plot(bk2, "HV20", "은 HV20 분위수와 선행수익률", "p2_hv_bucket.png", "", "Part 2")
    heatmap(ev2, rel2, "Part 2 관계 히트맵", "p2_heatmap.png", "", "Part 2", 4.6)
    sup = inter.loc[inter.label.ne("insufficient")].copy()
    sup["cell"] = sup.bucket_a.astype(str) + " | " + sup.bucket_b.astype(str)
    sup = sup.sort_values("median")
    fig, ax = plt.subplots(figsize=(9, max(3.5, 0.22 * len(sup))))
    colors = sup.label.map({"supported": "#2f855a", "exploratory": "#dd6b20", "unstable": "#a0aec0"})
    ax.barh(sup.factor_a + " × " + sup.factor_b + ": " + sup.cell, sup["median"] * 100, color=colors)
    ax.axvline(0, color="k", lw=.8); ax.tick_params(axis="y", labelsize=6); ax.set_xlabel("20일 중앙값 (%)")
    ax.set_title("상호작용 셀 (초록 supported, 주황 exploratory, 회색 unstable)")
    figure("p2_interactions.png", "상호작용 셀의 20일 중앙값", "N 20 이상 셀만 표시한다.", "Part 2")

    d250 = daily.tail(260)
    fig, ax = plt.subplots(figsize=(9, 3.8))
    w = weekly.tail(160)
    ax.plot(w.date, w.Close, label="주봉 종가"); ax.plot(w.date, w.MA20, label="MA20"); ax.plot(w.date, w.MA60, label="MA60")
    ax.legend(); ax.set_title("SIZ26 주봉 이동평균 (완료된 주)")
    figure("p3_weekly.png", "실제 월물 주봉 이동평균", "", "Part 3")
    fig, ax = plt.subplots(figsize=(9, 3.8))
    for col in ("Close", "MA5", "MA20", "MA60", "MA120", "MA200"):
        ax.plot(d250.date, d250[col], lw=1.6 if col == "Close" else 1, label="일봉 종가" if col == "Close" else col)
    ax.legend(fontsize=8, ncol=3); ax.set_title("SIZ26 일봉 이동평균 (9월 30일 확정봉까지)")
    figure("p3_daily.png", "실제 월물 일봉 이동평균", "", "Part 3")
    fig, ax = plt.subplots(figsize=(9, 3.4))
    ax.plot(d250.date, d250.MACD, label="MACD"); ax.plot(d250.date, d250.MACD_signal, label="Signal")
    ax.bar(d250.date, d250.MACD_hist, alpha=.4, label="Histogram"); ax.axhline(0, color="k", lw=.8); ax.legend()
    ax.set_title("MACD (12, 26, 9)")
    figure("p3_macd.png", "실제 월물 MACD", "", "Part 3")
    fig, ax = plt.subplots(figsize=(9, 3.2))
    ax.plot(d250.date, d250.RSI14); ax.axhline(70, ls="--", color="#c53030"); ax.axhline(30, ls="--", color="#2f855a")
    ax.set_ylim(0, 100); ax.set_title("RSI(14)")
    figure("p3_rsi.png", "실제 월물 RSI", "", "Part 3")
    fig, ax = plt.subplots(figsize=(9, 3.6))
    ax.plot(d250.date, d250.Close, label="종가"); ax.plot(d250.date, d250.BB_mid, label="20일 평균")
    ax.fill_between(d250.date, d250.BB_low, d250.BB_up, alpha=.2, label="±2σ"); ax.legend(); ax.set_title("Bollinger Band")
    figure("p3_bb.png", "실제 월물 Bollinger Band", "", "Part 3")
    fig, ax = plt.subplots(figsize=(9, 3.2))
    ax.plot(d250.date, d250.ATR14, color="#dd6b20"); ax.set_title("ATR(14)"); ax.set_ylabel("달러/온스")
    figure("p3_atr.png", "실제 월물 ATR", "", "Part 3")
    fig, ax = plt.subplots(figsize=(9, 3.8))
    ax.plot(d250.date, d250.Close, label="종가")
    for key, color, lab in (("range_high_60d", "#c53030", "60일 범위 상단"), ("range_low_60d", "#2f855a", "60일 범위 하단"),
                            ("trendline_60d", "#805ad5", "60일 추세선")):
        ax.axhline(lv[key], ls="--", color=color, label=lab)
    ax.legend(); ax.set_title("지지 저항과 핵심 범위")
    figure("p3_range.png", "지지 저항과 핵심 범위", "", "Part 3")
    fig, ax = plt.subplots(figsize=(9, 3.8))
    ax.plot(d250.date, d250.Close, label="종가")
    for r in fib.itertuples():
        ax.axhline(r.level, ls=":", lw=.9, color="#2b6cb0")
        ax.text(d250.date.iloc[0], r.level, f"{r.retracement*100:.1f}%", fontsize=7, va="bottom")
    ax.set_title("252 거래일 Fibonacci 기준")
    figure("p3_fib.png", "252 거래일 Fibonacci 기준", "", "Part 3")
    usable_q = quotes.loc[quotes.usable].copy()
    fig, ax = plt.subplots(figsize=(9, 3.6))
    ax.plot(usable_q.symbol, usable_q.last_price, marker="o")
    for r in usable_q.itertuples():
        if not r.fresh:
            ax.annotate("9/30", (r.symbol, r.last_price), fontsize=7, xytext=(0, 6), textcoords="offset points")
    ax.set_ylabel("달러/온스"); ax.set_title("실제 월물 커브 (10월 1일 지연 스냅샷)")
    figure("p3_curve.png", "실제 월물 커브", "원월물로 갈수록 가격이 높은 콘탱고 구조다.", "Part 3")

    # ------------------------------------------------------------ report data
    data = {
        "as_of": str(cfg["as_of"]), "quote_captured_kst": cfg["quote_captured_kst"], "execution_contract": cfg["execution_contract"],
        "manifest_captured_utc": manifest["captured_utc"],
        "regime_summary": regsum.to_dict("records"), "evidence_part1": ev1.to_dict("records"),
        "evidence_part2": ev2.to_dict("records"), "oos": oos.to_dict("records"),
        "regime_now": regime_now["latest"], "regime_effective": regime_now["effective_date"],
        "seasonality_sensitivity": seas_sens.to_dict("records"),
        "interaction_counts": inter.label.value_counts().to_dict(), "interactions_top": inter.loc[inter.label.isin(["supported", "exploratory"])].sort_values("perm_p").head(10).to_dict("records"),
        "cot_latest": cot.iloc[-1][["as_of_date", "release_date", "MM_net", "MM_net_oi", "MM_chg4", "MM_pct52", "PM_net_oi", "SD_net_oi", "Open_Interest_All"]].to_dict(),
        "curve": quotes.to_dict("records"), "carry": carry, "levels": lv, "fibonacci": fib.to_dict("records"),
        "technical_state": state, "plans": plans.to_dict("records"), "risk": risk.to_dict("records"),
        "daily_last": daily.iloc[-1][["date", "Close", "MA20", "MA60", "RSI14", "MACD_hist", "ATR14", "BB_width"]].to_dict(),
        "figures": figures, "catalog": catalog, "price_last_continuous": panel.iloc[-1][["date", "Close"]].to_dict(),
    }
    (out / "report_data.json").write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({"csvs": len(catalog), "figures": len(figures)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
