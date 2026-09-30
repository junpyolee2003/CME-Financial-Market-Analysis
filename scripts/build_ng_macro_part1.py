"""Build Prompt 1: fast historical Macro -> Natural Gas evidence layer."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.analysis.ng_macro import (
    FORWARD_HORIZONS,
    HISTORICAL_END,
    HISTORICAL_START,
    ROLL_SAMPLES,
    VariableSpec,
    attach_frozen_regime,
    attach_targets,
    build_regime_observations,
    build_variable_specs,
    historical_only,
    prepare_daily_macro,
    prepare_monthly_macro,
    prepare_ng_target_panel,
    run_bucket_analysis,
    run_regressions,
    run_relationships,
    run_roll_sensitivity,
    run_rolling_stability,
    summarize_regime_distributions,
    validate_evidence_output,
    validate_historical_cutoff,
)


RESULT_DIR = PROJECT_ROOT / "analysis" / "results" / "ng" / "part1"
FIGURE_DIR = RESULT_DIR / "figures"
REPORT_PATH = PROJECT_ROOT / "analysis" / "ng" / "PART1_MACRO_NG_RESEARCH.md"
HANDOFF_PATH = PROJECT_ROOT / "analysis" / "ng" / "handoff_prompt1.json"
VALIDATION_PATH = PROJECT_ROOT / "analysis" / "ng" / "PART1_VALIDATION_SUMMARY.md"
BASELINE_PATH = PROJECT_ROOT / "config" / "regime_baseline_v2.yaml"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git(*arguments: str) -> str:
    completed = subprocess.run(
        ["git", *arguments],
        cwd=PROJECT_ROOT,
        check=True,
        text=True,
        capture_output=True,
    )
    return completed.stdout.strip()


def _suspect_dates(path: Path) -> set[pd.Timestamp]:
    frame = pd.read_csv(path)
    selected = frame.loc[frame["ticker"].eq("NG=F"), "date"]
    return set(pd.to_datetime(selected, errors="coerce").dropna())


def _safe_float(value: Any) -> float | None:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    return numeric if np.isfinite(numeric) else None


def _bucket_monotonicity(bucket: pd.DataFrame, variable: str, transformation: str) -> str:
    selected = bucket.loc[
        bucket["variable"].eq(variable) & bucket["transformation"].eq(transformation)
    ]
    effects: list[float] = []
    for _, group in selected.groupby("horizon_days"):
        if len(group) < 3:
            continue
        effects.append(group["bucket"].corr(group["median_forward_return"], method="spearman"))
    effects = [value for value in effects if pd.notna(value)]
    if len(effects) >= 2 and sum(value >= 0.70 for value in effects) >= 2:
        return "broadly_increasing"
    if len(effects) >= 2 and sum(value <= -0.70 for value in effects) >= 2:
        return "broadly_decreasing"
    return "mixed_or_non_monotonic" if effects else "not_evaluated"


def build_evidence_table(
    relationships: pd.DataFrame,
    regressions: pd.DataFrame,
    buckets: pd.DataFrame,
    rolling: pd.DataFrame,
    roll: pd.DataFrame,
    specs: list[VariableSpec],
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    rolling_summary = (
        rolling.sort_values("window_end")
        .drop_duplicates(["variable", "transformation", "horizon_days"], keep="last")
        if not rolling.empty
        else rolling
    )
    for spec in specs:
        key = relationships.loc[
            relationships["variable"].eq(spec.variable)
            & relationships["transformation"].eq(spec.transformation)
        ].set_index("horizon_days")
        roll_key = roll.loc[
            roll["variable"].eq(spec.variable)
            & roll["transformation"].eq(spec.transformation)
            & roll["sample"].ne("ALL")
        ]
        roll_robustness = (
            "sign_flip_under_filter"
            if roll_key["direction_vs_all"].eq("flipped").any()
            else "stable_direction"
        )
        stability_key = rolling_summary.loc[
            rolling_summary["variable"].eq(spec.variable)
            & rolling_summary["transformation"].eq(spec.transformation)
        ]
        stability = (
            float(stability_key["same_sign_percentage"].median())
            if not stability_key.empty
            else np.nan
        )
        bucket_label = _bucket_monotonicity(buckets, spec.variable, spec.transformation)

        rhos = [key.at[h, "spearman_rho"] if h in key.index else np.nan for h in FORWARD_HORIZONS]
        q_values = [key.at[h, "spearman_q_value"] if h in key.index else np.nan for h in FORWARD_HORIZONS]
        p_values = [key.at[h, "spearman_p_value"] if h in key.index else np.nan for h in FORWARD_HORIZONS]
        effects = [key.at[h, "effect_per_1sd"] if h in key.index else np.nan for h in FORWARD_HORIZONS]
        sample_sizes = [int(key.at[h, "N"]) if h in key.index else 0 for h in FORWARD_HORIZONS]
        valid_rhos = np.array([value for value in rhos if pd.notna(value) and value != 0.0])
        consistent = bool(len(valid_rhos) >= 2 and np.all(np.sign(valid_rhos) == np.sign(np.median(valid_rhos))))
        fdr_count = sum(pd.notna(value) and value <= 0.10 for value in q_values)
        raw_count = sum(pd.notna(value) and value <= 0.05 for value in p_values)
        relative_effects = []
        for horizon in FORWARD_HORIZONS:
            if horizon in key.index:
                target_std = key.at[horizon, "target_standard_deviation"]
                effect = key.at[horizon, "effect_per_1sd"]
                if pd.notna(target_std) and target_std > 0 and pd.notna(effect):
                    relative_effects.append(abs(effect) / target_std)
        material = bool(relative_effects and np.median(relative_effects) >= 0.10)
        sufficient = min(sample_sizes) >= (100 if spec.frequency == "daily" else 60)
        stability_ok = (
            pd.notna(stability) and stability >= 0.70
            if spec.rolling_stability
            else bucket_label in {"broadly_increasing", "broadly_decreasing"}
        )
        if not sufficient:
            status = "insufficient_sample"
        elif (
            material
            and consistent
            and fdr_count >= 2
            and stability_ok
            and roll_robustness == "stable_direction"
        ):
            status = "relatively_robust"
        elif (
            material
            and consistent
            and (fdr_count >= 1 or raw_count >= 2)
            and roll_robustness == "stable_direction"
        ):
            status = "usable"
        else:
            status = "weak"

        if fdr_count >= 2:
            statistical = "FDR_supportive_multiple_horizons"
        elif fdr_count == 1 or raw_count >= 1:
            statistical = "limited_or_single_horizon_support"
        else:
            statistical = "weak"
        direction = "positive" if np.nanmedian(rhos) > 0 else "negative"
        interpretation = (
            f"Historically {direction} association with NG forward returns; "
            f"classified {status.replace('_', ' ')} after horizon, roll, bucket, and stability checks."
        )
        regression_key = regressions.loc[
            regressions["variable"].eq(spec.variable)
            & regressions["transformation"].eq(spec.transformation)
            & regressions["model"].eq("macro_only")
            & regressions["sample"].eq("overlapping")
        ]
        regression_effect = regression_key["coefficient_per_1sd"].median() if not regression_key.empty else np.nan
        rows.append(
            {
                "variable": spec.variable,
                "economic_block": spec.economic_block,
                "transformation": spec.transformation,
                "analysis_type": "continuous_relationship",
                "effect_5d": effects[0],
                "effect_10d": effects[1],
                "effect_20d": effects[2],
                "n_5d": sample_sizes[0],
                "n_10d": sample_sizes[1],
                "n_20d": sample_sizes[2],
                "spearman_5d": rhos[0],
                "spearman_10d": rhos[1],
                "spearman_20d": rhos[2],
                "q_5d": q_values[0],
                "q_10d": q_values[1],
                "q_20d": q_values[2],
                "regression_effect": regression_effect,
                "rolling_sign_stability": stability,
                "bucket_monotonicity": bucket_label,
                "roll_robustness": roll_robustness,
                "statistical_significance": statistical,
                "economic_materiality": "material" if material else "small_or_unclear",
                "evidence_status": status,
                "interpretation": interpretation,
                "limitations": (
                    "Revised/ex-post macro history; Yahoo continuous NG auxiliary series; "
                    "monthly-state repetition avoided by monthly sampling; association is not causation."
                ),
            }
        )
    evidence = pd.DataFrame(rows)
    validate_evidence_output(evidence)
    return evidence.sort_values(["evidence_status", "economic_block", "variable", "transformation"]).reset_index(drop=True)


def _format_percent(value: Any) -> str:
    numeric = _safe_float(value)
    return "n/a" if numeric is None else f"{numeric:.2%}"


def build_current_context(
    monthly_macro: pd.DataFrame,
    daily_macro: pd.DataFrame,
    current_regime: pd.DataFrame,
    evidence: pd.DataFrame,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    monthly_latest = monthly_macro.loc[monthly_macro["date"].dt.year.eq(2026)].sort_values("date").iloc[-1]
    daily_latest = daily_macro.loc[daily_macro["date"].dt.year.eq(2026)].sort_values("date").iloc[-1]
    regime_latest = current_regime.sort_values("Date").iloc[-1]
    mapping = [
        ("Growth_Momentum", "level", monthly_latest["Growth_Momentum"]),
        ("Inflation_Momentum", "level", monthly_latest["Inflation_Momentum"]),
        ("DXY", "20D_return", daily_latest["DXY_return_20d"]),
        ("US 10Y real yield", "level", daily_latest["US_10Y_real_yield_level"]),
        ("VIX", "level", daily_latest["VIX_level"]),
        ("MOVE", "level", daily_latest["MOVE_level"]),
        ("2s10s", "level", daily_latest["curve_2s10s_level"]),
        ("Nasdaq100 Futures", "20D_return", daily_latest["NQ_return_20d"]),
        ("Copper Futures", "20D_return", daily_latest["Copper_return_20d"]),
    ]
    rows: list[dict[str, Any]] = []
    for variable, transformation, value in mapping:
        match = evidence.loc[
            evidence["variable"].eq(variable) & evidence["transformation"].eq(transformation)
        ]
        if match.empty:
            continue
        record = match.iloc[0]
        median_rho = float(np.nanmedian([record["spearman_5d"], record["spearman_10d"], record["spearman_20d"]]))
        rows.append(
            {
                "variable": variable,
                "transformation": transformation,
                "current_value": _safe_float(value),
                "historical_association": "positive" if median_rho > 0 else "negative",
                "evidence_status": record["evidence_status"],
                "roll_robustness": record["roll_robustness"],
            }
        )
    summary = {
        "as_of_date": str(pd.Timestamp(regime_latest["Date"]).date()),
        "macro_regime": regime_latest["Final_Regime"],
        "data_status": regime_latest["Data_Status"],
        "growth_momentum": _safe_float(monthly_latest["Growth_Momentum"]),
        "inflation_momentum": _safe_float(monthly_latest["Inflation_Momentum"]),
        "growth_inflation_clock": monthly_latest["Growth_Inflation_Clock"],
        "dxy_20d_return": _safe_float(daily_latest["DXY_return_20d"]),
        "real_yield_level": _safe_float(daily_latest["US_10Y_real_yield_level"]),
        "vix_level": _safe_float(daily_latest["VIX_level"]),
        "move_level": _safe_float(daily_latest["MOVE_level"]),
        "curve_2s10s_level": _safe_float(daily_latest["curve_2s10s_level"]),
        "nq_20d_return": _safe_float(daily_latest["NQ_return_20d"]),
        "copper_20d_return": _safe_float(daily_latest["Copper_return_20d"]),
    }
    return summary, rows


def create_figures(
    regime_obs: pd.DataFrame,
    regime_summary: pd.DataFrame,
    buckets: pd.DataFrame,
    rolling: pd.DataFrame,
    evidence: pd.DataFrame,
) -> None:
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    plt.style.use("seaborn-v0_8-whitegrid")

    selected = regime_obs.loc[regime_obs["horizon_days"].eq(20)].dropna(subset=["forward_return"])
    labels = sorted(selected["regime"].unique())
    fig, ax = plt.subplots(figsize=(11, 6))
    ax.boxplot([selected.loc[selected["regime"].eq(label), "forward_return"] for label in labels], tick_labels=labels, showfliers=False)
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_title("NG 20D Forward Returns by Frozen Macro Regime\n2009-11 to 2025-12 | ALL | historical conditional / ex-post")
    ax.set_ylabel("Forward return")
    ax.tick_params(axis="x", rotation=18)
    fig.tight_layout()
    fig.savefig(FIGURE_DIR / "01_ng_forward_returns_by_regime.png", dpi=150)
    plt.close(fig)

    summary = regime_summary.loc[(regime_summary["sample"].eq("ALL")) & regime_summary["horizon_days"].eq(20)].copy()
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    axes[0].bar(summary["regime"], summary["median_forward_return"])
    axes[1].bar(summary["regime"], summary["positive_rate"])
    axes[0].set_title("Median NG +20D return")
    axes[1].set_title("Positive-rate NG +20D")
    for ax in axes:
        ax.tick_params(axis="x", rotation=22)
    fig.suptitle("Frozen Regime Comparison | 2009-11 to 2025-12 | ALL")
    fig.tight_layout()
    fig.savefig(FIGURE_DIR / "02_regime_median_positive_rate.png", dpi=150)
    plt.close(fig)

    figure_groups = [
        ("Growth_Momentum", "level", "03_growth_momentum_buckets.png"),
        ("Inflation_Momentum", "level", "04_inflation_momentum_buckets.png"),
        ("DXY", "20D_return", "05_dxy_buckets.png"),
        ("US 10Y real yield", "level", "06_real_yield_buckets.png"),
    ]
    for variable, transformation, filename in figure_groups:
        group = buckets.loc[
            buckets["variable"].eq(variable) & buckets["transformation"].eq(transformation)
        ]
        fig, ax = plt.subplots(figsize=(8, 5))
        for horizon, horizon_group in group.groupby("horizon_days"):
            ax.plot(horizon_group["bucket"], horizon_group["median_forward_return"], marker="o", label=f"+{horizon}D")
        ax.axhline(0, color="black", linewidth=0.8)
        ax.set_title(f"{variable} buckets vs NG forward returns\n2009-11 to 2025-12 | ALL")
        ax.set_xlabel("Historical quantile bucket (low to high)")
        ax.set_ylabel("Median forward return")
        ax.legend()
        fig.tight_layout()
        fig.savefig(FIGURE_DIR / filename, dpi=150)
        plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    for ax, variable in zip(axes, ("VIX", "MOVE")):
        group = buckets.loc[buckets["variable"].eq(variable) & buckets["transformation"].eq("level")]
        for horizon, horizon_group in group.groupby("horizon_days"):
            ax.plot(horizon_group["bucket"], horizon_group["median_forward_return"], marker="o", label=f"+{horizon}D")
        ax.axhline(0, color="black", linewidth=0.8)
        ax.set_title(f"{variable} bucket")
        ax.set_xlabel("Low to high quintile")
        ax.legend()
    fig.suptitle("VIX / MOVE buckets vs NG returns | 2009-11 to 2025-12 | ALL")
    fig.tight_layout()
    fig.savefig(FIGURE_DIR / "07_vix_move_buckets.png", dpi=150)
    plt.close(fig)

    if not rolling.empty:
        summary_roll = rolling.sort_values("window_end").drop_duplicates(["variable", "transformation", "horizon_days"], keep="last")
        summary_roll = summary_roll.assign(abs_full_effect=summary_roll["full_sample_spearman"].abs())
        chosen = summary_roll.sort_values(
            ["same_sign_percentage", "abs_full_effect"], ascending=[False, False]
        ).iloc[0]
        group = rolling.loc[
            rolling["variable"].eq(chosen["variable"])
            & rolling["transformation"].eq(chosen["transformation"])
            & rolling["horizon_days"].eq(chosen["horizon_days"])
        ]
        fig, ax = plt.subplots(figsize=(10, 5))
        ax.plot(group["window_end"], group["rolling_spearman"], label="3Y rolling Spearman")
        ax.axhline(chosen["full_sample_spearman"], color="tab:red", linestyle="--", label="full sample")
        ax.axhline(0, color="black", linewidth=0.8)
        ax.set_title(f"Rolling stability: {chosen['variable']} {chosen['transformation']} -> NG +{int(chosen['horizon_days'])}D\n2009-11 to 2025-12 | ALL")
        ax.legend()
        fig.tight_layout()
        fig.savefig(FIGURE_DIR / "08_strongest_stable_relationship_rolling.png", dpi=150)
        plt.close(fig)

    heat = evidence.pivot_table(index=["variable", "transformation"], values=["spearman_5d", "spearman_10d", "spearman_20d"], aggfunc="first")
    heat = heat.reindex(columns=["spearman_5d", "spearman_10d", "spearman_20d"])
    fig_height = max(8, 0.28 * len(heat))
    fig, ax = plt.subplots(figsize=(8, fig_height))
    image = ax.imshow(heat.to_numpy(), aspect="auto", cmap="coolwarm", vmin=-0.35, vmax=0.35)
    ax.set_xticks(range(3), ["+5D", "+10D", "+20D"])
    ax.set_yticks(range(len(heat)), [f"{a} | {b}" for a, b in heat.index], fontsize=7)
    ax.set_title("Macro -> NG Spearman evidence heatmap\n2009-11 to 2025-12 | ALL")
    fig.colorbar(image, ax=ax, label="Spearman rho")
    fig.tight_layout()
    fig.savefig(FIGURE_DIR / "09_evidence_heatmap.png", dpi=150)
    plt.close(fig)


def write_report(
    regime_summary: pd.DataFrame,
    evidence: pd.DataFrame,
    current_summary: dict[str, Any],
    current_mapping: list[dict[str, Any]],
) -> None:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    usable = (
        evidence.loc[evidence["evidence_status"].isin(["relatively_robust", "usable"])]
        .drop_duplicates("variable", keep="first")
    )
    weak = evidence.loc[evidence["evidence_status"].eq("weak")]
    regime_20 = regime_summary.loc[
        regime_summary["sample"].eq("ALL") & regime_summary["horizon_days"].eq(20)
    ].sort_values("median_forward_return", ascending=False)

    def evidence_lines(frame: pd.DataFrame, limit: int = 10) -> str:
        if frame.empty:
            return "- No relationship met this classification under the predefined rules."
        lines = []
        for row in frame.head(limit).itertuples(index=False):
            lines.append(
                f"- {row.variable} ({row.transformation}): {row.evidence_status}; "
                f"rho 5D/10D/20D = {row.spearman_5d:.3f}/{row.spearman_10d:.3f}/{row.spearman_20d:.3f}; "
                f"roll={row.roll_robustness}."
            )
        return "\n".join(lines)

    regime_lines = "\n".join(
        f"- {row.regime}: N={row.N}, median +20D={row.median_forward_return:.2%}, positive rate={row.positive_rate:.1%}."
        for row in regime_20.itertuples(index=False)
    )
    context_lines = "\n".join(
        f"- {row['variable']} ({row['transformation']}): current={row['current_value']}, "
        f"historical association={row['historical_association']}, evidence={row['evidence_status']}, roll={row['roll_robustness']}."
        for row in current_mapping
    )
    text = f"""# Part 1 — Macro → Natural Gas Historical Evidence

## 1. Objective

Identify compact, economically interpretable historical macro relationships with Natural Gas returns for downstream fundamentals and scenario work. This report does not make a Long/Short recommendation.

## 2. Data & Method

- Historical selection sample: 2009-11 through 2025-12. Forward paths ending after 2025-12 are excluded from estimation.
- 2026: out-of-sample current context only.
- NG source: Yahoo continuous Natural Gas futures auxiliary historical research series; not authoritative CME settlement history.
- Frozen baseline: `macro_regime_v2_2026-09-23`; no refit or relabeling.
- Continuous evidence: headline Spearman correlations, supporting Pearson correlations, Benjamini-Hochberg FDR, compact predefined lags, quintile buckets, OLS with HAC/Newey-West (`maxlags = horizon - 1`), non-overlapping sensitivity, three-year rolling stability, and existing roll-suspect filters.
- Interpretation: historical conditional / ex-post relationship evidence, not a historically tradable real-time signal.

## 3. Important limitations

Revised/ex-post macro history is used without a full vintage or consensus reconstruction. Release timing is monthly/as-of where available, older observations can be missing, roll metadata is limited, and continuous futures can contain roll artifacts. Results are associations rather than causal estimates.

## 4. Macro Regime × NG

{regime_lines}

## 5. Growth variables

See `ng_evidence_table.csv`; Growth Momentum, PMIs, claims, unemployment, and real GDP are sampled at monthly observation dates to avoid treating repeated monthly values as independent daily releases.

## 6. Inflation variables

Inflation Momentum is evaluated at monthly frequency with level and one-month change. No 2026 observation participates in relationship selection.

## 7. Rates / real yields / curve

US 2Y, US 10Y, 10Y real yield, and 2s10s use predefined level/change transforms only. Overlapping-return regressions use HAC errors.

## 8. USD

DXY is evaluated as level, 5D return, and 20D return with 0D/5D/20D limited lag checks.

## 9. Risk / volatility

VIX and MOVE use level, 5D change, and 20D change. Rolling sign stability is descriptive, not a recommendation.

## 10. Cross-asset signals

Nasdaq100 and Copper use 5D/20D returns; Gold, Wheat, and SKEW are optional low-cost extensions. No NG-derived feature is used as an explanatory macro variable.

## 11. Most usable historical relationships

{evidence_lines(usable)}

## 12. Weak / unstable relationships

{evidence_lines(weak, 12)}

## 13. What Prompt 2 should investigate next

Interact the most usable macro states with EIA storage, production, LNG exports, Henry Hub, HDD/CDD, weather, CFTC positioning, and seasonality. Treat macro evidence as context and test whether fundamentals strengthen, neutralize, or reverse it.

## 14. OUT-OF-SAMPLE CURRENT CONTEXT — 2026

- As of: {current_summary['as_of_date']} ({current_summary['data_status']})
- Current frozen Final Regime: {current_summary['macro_regime']}
- Growth × Inflation clock: {current_summary['growth_inflation_clock']}

{context_lines}

These mappings apply the pre-2026 evidence table without retuning thresholds, transforms, lags, or classifications.
"""
    REPORT_PATH.write_text(text, encoding="utf-8")


def write_handoff(
    base_commit: str,
    evidence: pd.DataFrame,
    current_summary: dict[str, Any],
    generated_files: list[str],
) -> None:
    HANDOFF_PATH.parent.mkdir(parents=True, exist_ok=True)
    usable = (
        evidence.loc[evidence["evidence_status"].isin(["relatively_robust", "usable"])]
        .drop_duplicates("variable", keep="first")
    )
    weak = evidence.loc[evidence["evidence_status"].eq("weak")]
    unstable = evidence.loc[evidence["roll_robustness"].eq("sign_flip_under_filter")]
    payload = {
        "project": "CME Financial Market Analysis — Natural Gas research",
        "phase": "Prompt 1 of 3 — Macro -> NG historical evidence",
        "branch": "NG-Analysis",
        "base_commit": base_commit,
        "final_commit": None,
        "frozen_baseline_id": "macro_regime_v2_2026-09-23",
        "historical_sample": "2009-11-01 through 2025-12-31; forward paths ending after cutoff excluded",
        "OOS_period": "2026 current context only",
        "completed_modules": [
            "NG target panel", "frozen regime distributions", "continuous relationships",
            "limited lags", "quantile buckets", "HAC regressions", "FDR",
            "rolling stability", "roll sensitivity", "evidence classification", "2026 OOS mapping",
        ],
        "partial_modules": [],
        "generated_files": generated_files,
        "strongest_usable_relationships": usable[["variable", "transformation", "evidence_status", "interpretation"]].to_dict("records"),
        "weak_relationships": weak[["variable", "transformation", "interpretation"]].to_dict("records"),
        "unstable_relationships": unstable[["variable", "transformation", "roll_robustness"]].to_dict("records"),
        "current_2026_macro_context": current_summary,
        "important_limitations": [
            "Historical macro data are revised/ex-post rather than full ALFRED point-in-time vintages.",
            "No historical consensus/surprise reconstruction.",
            "NG source is Yahoo continuous futures auxiliary history, not authoritative CME settlements.",
            "Frozen historical regimes are conditional/ex-post evidence, not a real-time tradable backtest.",
            "Limited roll metadata; sign flips are explicitly marked unstable.",
        ],
        "prompt2_required_inputs": [
            "EIA storage", "production", "LNG exports", "Henry Hub", "weather",
            "HDD/CDD", "CFTC", "seasonality",
        ],
        "recommended_variables_for_prompt2_interaction_tests": usable[["variable", "transformation"]].drop_duplicates().to_dict("records"),
    }
    HANDOFF_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    branch = _git("branch", "--show-current")
    upstream = _git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}")
    if branch != "NG-Analysis":
        raise RuntimeError(f"Hard fail: expected NG-Analysis, found {branch}.")
    if upstream != "origin/NG-Analysis":
        raise RuntimeError(f"Hard fail: expected origin/NG-Analysis, found {upstream}.")
    base_commit = _git("rev-parse", "HEAD")
    baseline_hash = _sha256(BASELINE_PATH)

    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    ng_prices = pd.read_csv(PROJECT_ROOT / "data" / "raw" / "yfinance" / "NG_F_continuous_aux.csv")
    meta = PROJECT_ROOT / "data" / "raw" / "yfinance" / "_meta"
    target_panel = prepare_ng_target_panel(
        ng_prices,
        _suspect_dates(meta / "roll_suspects_return.csv"),
        _suspect_dates(meta / "roll_suspects_volume.csv"),
    )
    target_panel.loc[target_panel["date"].ge(HISTORICAL_START)].to_csv(RESULT_DIR / "ng_target_panel.csv", index=False)

    daily_raw = pd.read_parquet(PROJECT_ROOT / "data" / "processed" / "offline_regime_views" / "regime_daily.parquet")
    monthly_raw = pd.read_parquet(PROJECT_ROOT / "data" / "processed" / "offline_regime_views" / "regime_monthly.parquet")
    states = pd.read_parquet(PROJECT_ROOT / "data" / "processed" / "offline_final_regime" / "macro_state_scores.parquet")
    frozen_regimes = pd.read_csv(PROJECT_ROOT / "analysis" / "snapshots" / "frozen_monthly_regimes_2009_2025.csv")
    frozen_regimes["date"] = pd.to_datetime(frozen_regimes["date"])
    current_regime = pd.read_parquet(PROJECT_ROOT / "data" / "processed" / "offline_final_regime" / "2026_monthly_macro_regime.parquet")
    current_regime["Date"] = pd.to_datetime(current_regime["Date"])

    daily_macro = prepare_daily_macro(daily_raw)
    monthly_macro = prepare_monthly_macro(monthly_raw, states)
    daily_signals = historical_only(attach_frozen_regime(attach_targets(daily_macro, target_panel), frozen_regimes))
    monthly_signals = historical_only(attach_frozen_regime(attach_targets(monthly_macro, target_panel), frozen_regimes))
    validate_historical_cutoff(daily_signals, monthly_signals)

    specs = build_variable_specs()
    relationships = run_relationships(daily_signals, monthly_signals, specs)
    lag_analysis = run_relationships(daily_signals, monthly_signals, specs, lagged=True)
    buckets = run_bucket_analysis(daily_signals, monthly_signals, specs)
    regressions = run_regressions(daily_signals, monthly_signals, specs)
    rolling = run_rolling_stability(daily_signals, specs)
    roll = run_roll_sensitivity(daily_signals, monthly_signals, specs)

    regime_targets = historical_only(attach_targets(frozen_regimes, target_panel))
    # build_regime_observations performs its own attachment; the first call above
    # validates the cutoff/exit masking used for historical model selection.
    validate_historical_cutoff(regime_targets)
    regime_obs = build_regime_observations(frozen_regimes, target_panel)
    late = pd.to_datetime(regime_obs["exit_date"], errors="coerce").gt(HISTORICAL_END)
    regime_obs.loc[late, ["forward_return", "max_upside", "max_downside"]] = np.nan
    regime_summary = summarize_regime_distributions(regime_obs)

    evidence = build_evidence_table(relationships, regressions, buckets, rolling, roll, specs)
    relationships.to_csv(RESULT_DIR / "ng_macro_relationships.csv", index=False)
    lag_analysis.to_csv(RESULT_DIR / "ng_macro_lag_analysis.csv", index=False)
    buckets.to_csv(RESULT_DIR / "ng_macro_bucket_analysis.csv", index=False)
    regressions.to_csv(RESULT_DIR / "ng_macro_regressions.csv", index=False)
    rolling.to_csv(RESULT_DIR / "ng_relationship_stability.csv", index=False)
    roll.to_csv(RESULT_DIR / "ng_roll_sensitivity.csv", index=False)
    regime_obs.to_csv(RESULT_DIR / "ng_regime_forward_returns.csv", index=False)
    regime_summary.to_csv(RESULT_DIR / "ng_regime_distribution_summary.csv", index=False)
    evidence.to_csv(RESULT_DIR / "ng_evidence_table.csv", index=False)

    current_summary, current_mapping = build_current_context(monthly_macro, daily_macro, current_regime, evidence)
    create_figures(regime_obs, regime_summary, buckets, rolling, evidence)
    generated = [
        str(path.relative_to(PROJECT_ROOT)).replace("\\", "/")
        for path in sorted(RESULT_DIR.rglob("*"))
        if path.is_file()
    ] + [
        str(REPORT_PATH.relative_to(PROJECT_ROOT)).replace("\\", "/"),
        str(HANDOFF_PATH.relative_to(PROJECT_ROOT)).replace("\\", "/"),
        str(VALIDATION_PATH.relative_to(PROJECT_ROOT)).replace("\\", "/"),
    ]
    write_report(regime_summary, evidence, current_summary, current_mapping)
    write_handoff(base_commit, evidence, current_summary, generated)

    if _sha256(BASELINE_PATH) != baseline_hash:
        raise RuntimeError("Hard fail: frozen baseline changed during analysis.")
    validation = f"""# Part 1 Validation Summary

- Branch: `{branch}`
- Upstream: `{upstream}`
- Base commit: `{base_commit}`
- Frozen baseline SHA256 unchanged: `{baseline_hash}`
- Historical signal range: `{daily_signals['date'].min().date()}` to `{daily_signals['date'].max().date()}`
- OOS 2026 excluded from relationship selection: yes
- NG explanatory-variable leakage: none (validated by predefined registry)
- Forward return paths: future valid NG rows, entry day excluded
- Overlapping regression covariance: HAC/Newey-West, maxlags = horizon - 1
- Evidence rows: `{len(evidence)}`
- Figures: `{len(list(FIGURE_DIR.glob('*.png')))}`
- Interpretation: historical conditional / ex-post relationship evidence
"""
    VALIDATION_PATH.write_text(validation, encoding="utf-8")
    print(f"target_rows={len(target_panel)}")
    print(f"historical_daily_rows={len(daily_signals)}")
    print(f"historical_monthly_rows={len(monthly_signals)}")
    print(f"evidence_status={evidence['evidence_status'].value_counts().to_dict()}")
    print(f"current_context={json.dumps(current_summary, ensure_ascii=False)}")
    print(f"output_dir={RESULT_DIR}")


if __name__ == "__main__":
    main()
