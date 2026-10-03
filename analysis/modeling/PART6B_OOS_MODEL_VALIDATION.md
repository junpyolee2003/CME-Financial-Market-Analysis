# Part 6B — Walk-Forward OOS Model Validation

Frozen Part 6A base: `2537b4fd00f5c1455336572c958293a28cbeede6`. All model development and validation outcomes end on 2025-12-31; no 2026 outcome or current forecast is used.

## Design

Five historical continuous auxiliary markets (NQ, GC, SI, CL, NG) are evaluated on 5D, 10D, 20D and ME0–ME3 targets with frozen expanding annual outer folds. Every inner split fits its own median imputer, numeric scaler, and regime encoder on inner-train rows only. After tuning, preprocessing is freshly fit on the full outer train and never sees outer validation.

Fixed-session targets receive no month-end control. ME0–ME3 each receive a target-specific known-calendar days-to-destination control derived only from observation time and the deterministic calendar; it is excluded from feature/FDR governance.

B0 zero return, B1 expanding mean and B2 expanding direction base rate are benchmarks. OLS, Ridge and Elastic Net compete for returns; L2 Logistic competes for direction. Part 6B provides candidates only and does not freeze a winner.

## Inference and governance

Incremental continuous tests use squared-error differentials and direction tests use Brier-loss differentials. 5D/10D/20D inference uses Newey–West lags 4/9/19. ME0–ME3 differentials are first aggregated by destination target month. Benjamini–Hochberg correction uses alpha 0.05 separately for primary continuous, primary direction, and secondary 20D families.

CORE_RETAINED requires one row-coherent primary asset/feature/target/task cell with positive genuine OOS value, global-primary q <= 0.05, at least 60% positive eligible folds, adequate coverage, no instability disqualifier, source governance, and no research-only role. Evidence is never mixed across horizons or tasks. 20D alone and research-only sources cannot promote a feature. Negative findings are retained as valid evidence.

## Results

Aggregate model rows: 385. Shortlisted model candidates: 47. Feature decisions: 73; family decisions: 62. Global-primary significant feature counts are any-direction=22 and positive-improvement=4; family counts are any-direction=16 and positive-improvement=2.

- NQ: CONDITIONAL_RETAINED=2, CORE_RETAINED=3, DEFERRED_PROVIDER=2, REJECTED_DATA_QUALITY=3, REJECTED_NO_OOS_VALUE=5, REJECTED_PIT_RISK=0, SECONDARY_CONTEXT=3
- GC: CONDITIONAL_RETAINED=3, CORE_RETAINED=0, DEFERRED_PROVIDER=2, REJECTED_DATA_QUALITY=2, REJECTED_NO_OOS_VALUE=4, REJECTED_PIT_RISK=0, SECONDARY_CONTEXT=2
- SI: CONDITIONAL_RETAINED=2, CORE_RETAINED=0, DEFERRED_PROVIDER=4, REJECTED_DATA_QUALITY=1, REJECTED_NO_OOS_VALUE=1, REJECTED_PIT_RISK=0, SECONDARY_CONTEXT=6
- CL: CONDITIONAL_RETAINED=3, CORE_RETAINED=0, DEFERRED_PROVIDER=0, REJECTED_DATA_QUALITY=3, REJECTED_NO_OOS_VALUE=5, REJECTED_PIT_RISK=0, SECONDARY_CONTEXT=4
- NG: CONDITIONAL_RETAINED=2, CORE_RETAINED=0, DEFERRED_PROVIDER=1, REJECTED_DATA_QUALITY=4, REJECTED_NO_OOS_VALUE=1, REJECTED_PIT_RISK=3, SECONDARY_CONTEXT=2

## Stability, cross-asset and events

Fold, coefficient-sign, fixed-subsample, frozen-regime, missingness and roll limitations are reported in structured outputs. Cross-asset results are descriptive relationships and OOS incremental evidence remains separately identified; none is causal.

Statistically tested tracked event families: MACRO, POSITIONING. Other registered families are explicitly context-only, insufficient-sample, or deferred. Consensus and surprise remain null where no governed history exists. Political mappings are null and non-partisan.

## Limitations and Part 6C handoff

Continuous histories are `HISTORICAL_CONTINUOUS_AUXILIARY` and `NOT_VALID_FOR_EXACT_FUTURES_PNL`; no exact roll map is fabricated. Options remain `DEFERRED_LICENSE_REQUIRED`. NQ Part 3 and Part 4 global FDR significant counts remain zero. Part 6C may select and calibrate from the shortlist, but this report contains no current probabilities, monthly expected values, price targets, or trading recommendation.
