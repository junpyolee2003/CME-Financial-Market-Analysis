# Part 6C — Final Model Freeze, Calibration and Dashboard Contract

Part 6A `2537b4fd00f5c1455336572c958293a28cbeede6` and Part 6B `1a6bec2690779a6cb4465f01c04dcb35bf7ec627` are immutable upstream lineage. Part 6C consumes their frozen matrices, shortlist, aggregate losses, OOS predictions, evidence tables, cross-asset results, and event studies; it does not rerun Part 6B model competition, feature tests, or FDR research.

## Deterministic selection and fit

Each asset/target/task selects the lowest frozen shortlisted aggregate loss with exact-tie ordering CORE_ONLY, ALL_EXECUTABLE, then OLS, Ridge, Elastic Net and lexical ID. Empty shortlists use the better frozen B0/B1 continuous benchmark or B2 direction base rate. Fallbacks are explicitly non-predictive. CL has no validated predictive shortlist and remains entirely on governed benchmark fallbacks.

The freeze contains 28 selected predictive components and 42 benchmark fallbacks. Only the selected family receives one compact leakage-safe expanding inner-CV fit on all eligible pre-2026 development data. Feature evidence labels explain the package but are not mandatory feature selection.

## Calibration and distributions

Continuous distributions shift all selected-component pre-2026 OOS residuals without a Gaussian assumption. Quantiles are p05/p10/p25/p50/p75/p90/p95. A fixed chronological 70/30 split reports 50/80/90 interval coverage as a POST_SELECTION_CALIBRATION_DIAGNOSTIC. Direction candidates compare identity, Platt and isotonic calibration by evaluation Brier; B2 uses identity only.

ME0–ME3 Bull/Base/Bear values are descriptive HISTORICAL_RETURN_TERCILE_STATE_PROBABILITIES using target-specific pre-2026 return terciles. They are not political, event-causal, or trading scenarios. Unsupported event probabilities remain null.

## 2026 feature-only inference and freshness

All choices are frozen before using 2026 rows. Those rows contain features only, never outcomes, and are used only with pre-2026 fitted components. Forecast timestamps identify the latest available matrix row and do not imply real-time freshness: NQ=2026-09-18T00:00:00+00:00, GC=2026-09-18T00:00:00+00:00, SI=2026-09-18T00:00:00+00:00, CL=2026-09-18T00:00:00+00:00, NG=2026-09-18T00:00:00+00:00.

Fixed horizons have no calendar control; ME0–ME3 use only their matching known-calendar control. Exact future CME target sessions are unverified and remain null. Exact futures prices are not synthesized from Yahoo, ETFs, or proxies; price fields remain null with REFERENCE_PRICE_PROVIDER_REQUIRED until a governed provider supplies an actual quote.

## Frozen packages and handoff

The five asset packages may mix predictive and fallback components. `cross_asset_model_v1` is a DESCRIPTIVE_VALIDATED_RESEARCH_PACKAGE linked to frozen Part 6B outputs and is not a new directional predictor. Structured snapshot, calibration, distribution, market-state, provenance, evidence and limitation fields are ready for Part 7 and the later Part 8 dashboard. No proprietary score, position sizing, entry/stop/target, or trade recommendation is produced.

Limitations include use of historical continuous auxiliary series, post-selection diagnostics that are not an untouched test set, stale-by-design feature snapshots, nullable exact target sessions, and unavailable governed exact futures reference prices.
