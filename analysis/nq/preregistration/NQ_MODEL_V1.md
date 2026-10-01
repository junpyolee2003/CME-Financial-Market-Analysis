# NQ Model V1 Preregistration — Part 0 Governance Freeze

## Project objective

Build a systematic decision-support model for CME E-mini Nasdaq-100 futures. Part 0 establishes data, release-awareness, reproducibility, and governance only. It does not estimate predictive relationships or generate a market view.

## Frozen upstream dependency

The existing `macro_regime_v2_2026-09-23` baseline is an immutable downstream input. NQ work may consume its published labels and state variables but must not change macro calibration dates, features, PCA, K-means, cluster labels, Economic Engine, combination rules, snapshots, or frozen historical labels.

## Planned research sequence

1. Part 1 — Macro Regime × NQ Relationship
2. Part 2 — Nasdaq-100 Fundamentals
3. Part 3 — Rates / Liquidity / Market Internals / Positioning / Volatility
4. Part 4 — Technical / Chart Model
5. Part 5 — Integrated NQ Model + Scenario Engine
6. Part 6 — Walk-forward Backtest and Model Freeze
7. Part 7 — CME Trading Strategy + Risk Engine
8. Part 8 — Live Operational Pipeline + Final Investment View

Part 0 performs none of those analyses.

## Research targets and timing

Future forward-return horizons are 1, 3, 5, 10, and 20 trading days. The primary tactical horizons are 5D and 10D; 1D and 3D primarily support later entry/timing research.

For end-of-day research:

- Feature timestamp: completed Day T close.
- Earliest strategy execution: Day T+1 tradable session.
- A Day T close-derived feature may never execute retrospectively at the same Day T close.
- Intraday modeling is outside NQ Model v1 scope.

No target return or directional statistic is calculated in Part 0.

## Historical research and OOS policy

- Research/model-development outcomes end on `2025-12-31`.
- The year 2026 is live/out-of-sample evaluation only.
- 2026 outcomes may not select features, transformations, thresholds, weights, model variants, roll methods, or trading rules.
- If future data history makes this split impossible, a dated preregistration revision must be committed before results are examined. The sample may not change silently.

## Future statistical governance

Later Parts may evaluate Pearson, Spearman, quantile/quintile comparisons, HAC/Newey-West regression, rolling stability, regime-conditional tests, Benjamini-Hochberg FDR, economic rationale, and OOS stability. No feature will be selected solely because an in-sample p-value is attractive. These tests are not run in Part 0.

## Data and survivorship governance

- Authoritative individual NQ contracts require actual contract symbols, OHLC, settlement, volume, open interest, and source-supplied expiration dates.
- Yahoo `NQ=F` is auxiliary only and prohibited for exact production P/L, transaction backtests, roll-cost estimation, or authoritative roll analysis.
- Contract-roll events must remain traceable. Raw prices are preserved and contract-switch gaps are never silently treated as market returns.
- Macro/economic data use their documented `release_date` or `available_at`; historical joins are backward as-of joins.
- Current Nasdaq-100 constituents cannot be applied retroactively. Historical breadth and concentration require point-in-time membership/weight histories.
- Missing settlement, expiration, constituent, fundamental, breadth, or policy-expectation data are not imputed with unrelated proxies.

## Continuous futures methods

The contract engine supports, without selecting among them:

- roll: `volume_roll`, `open_interest_roll`, `fixed_days_before_expiry`;
- adjustment: `unadjusted`, `difference_adjusted`, `ratio_adjusted`.

Part 0 does not optimize a roll or adjustment method. A later research revision must preregister the comparison and guard against selection on strategy results.

## Model freeze policy

After Part 6 validation, the selected model will be frozen as `nq_model_v1`. Live operations must not automatically retrain or retune it because performance deteriorates. A redesigned system must be versioned independently, such as `nq_model_v2`, with separate research and validation.

## Part 0 hard boundary

Part 0 produces no directional forecast, bullish/bearish recommendation, return research, predictive technical/fundamental study, composite score, machine-learning model, feature/weight optimization, scenarios, strategy backtest, long/short signal, stop/target rule, position sizing, or CME investment conclusion.
