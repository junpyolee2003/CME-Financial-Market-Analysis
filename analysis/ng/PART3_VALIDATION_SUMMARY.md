# Prompt 3 Validation Summary

## Continuity

- Branch: `NG-Analysis`
- Main baseline: `669ad77f2d136cd1efe9f98fe9e353af3c642961`
- Prompt 1 commit: `dd02e2a8b9d0a4fe9521d794a8ae96e0f08d6cdb`
- Prompt 2 commit: `327284f7fe851c83dbce86d2c1c650e01ec782ca`
- Prompt 3 analysis commit: `1e74af55037762dce5a625fa8f969603cc929663`
- Analysis timestamp: `2026-10-01T07:53:06.704248+00:00`
- Upstream Prompt 1/2 outputs modified: no

## Historical/OOS policy

- Historical threshold and model-selection window: `2009-11-01` through `2025-12-31`.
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

- Required Part 3 CSVs: 18/18; total machine-readable Part 3 files: 29.
- Report-ready figures: 13.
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
