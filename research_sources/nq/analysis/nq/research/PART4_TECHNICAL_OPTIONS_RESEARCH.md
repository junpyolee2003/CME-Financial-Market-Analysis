# NQ Part 4 — Technical and Options Research

## Scope

This report evaluates historical technical associations from preregistered completed-bar features. It does not create a score, scenario, recommendation, trade plan, monthly forecast, causal claim, alpha claim, or exact futures P&L.

## Technical confirmatory family

The frozen family contains 15 features × 5D/10D/20D = 45 tests. One global BH-FDR family controls confirmatory evidence; within-family q-values are diagnostic only. Completed date-T bars enter at the first NQ close strictly after T. All exits end by 2025-12-31.

The 20D target is labeled `MONTHLY_APPROXIMATION_HORIZON`; it is evidence infrastructure for later integration, not a monthly expected-return or expected-price forecast.

## Findings

Globally FDR-significant primary associations: 0. Stability, roll exclusion, deterministic non-overlap, weekly thinning, and frozen-regime diagnostics remain separate from the global significance rule.

Candlesticks, state transitions, breakout transitions, H&S geometry, confirmed support/resistance, Fibonacci, and trendlines are exploratory or descriptive. Pivot-based structures never enter before confirmation dates.

## Current-state semantics

The tracked source ends at 2026-09-18T00:00:00+00:00; operational status is `STALE_NO_CURRENT_BAR_SOURCE` with freshness `STALE`. It is not labeled live current.

## Futures options

No legally accessible PIT-defensible futures-options history was found. Options empirical research is `DEFERRED_LICENSE_REQUIRED`. The 13-feature future contract remains preregistered for NQ, GC, SI, CL, and NG without ETF/index substitution, synthetic chains, dealer-position assumptions, or fabricated IV/OI/volume/Greeks.

## Handoff

Ready for Part 5 integration: `true`. Ready for Part 6 validation: `true`. Walk-forward/OOS validation remains required before stronger language.
