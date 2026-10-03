# Part 6A — Modeling and Market-Event Validation Foundation

As of: 2026-10-03T18:00:00+09:00

## Purpose and frozen dependencies

Part 6A freezes feature, target, PIT, split, benchmark, and event-study contracts without selecting a feature or competing a model. Parts 0–5, `macro_regime_v2_2026-09-23`, and NQ Parts 1–4 remain read-only. NQ Part 3 and Part 4 global-FDR significant counts remain zero.

## Candidate universe and correction-pass distinction

The registry contains 73 candidates across NQ, GC, SI, CL, and NG. Registration, historical-data availability, and Part 6B executability are now separate fields. No candidate is retained for a final model. The correction materializes NQ 13, GC 9, SI 9, CL 12, NG 5 executable feature IDs from tracked sources; feature names without defensible histories remain absent from matrices.

## Real PIT feature matrices

Every asset now has a non-price feature matrix. Daily series retain source dates but receive source-specific usable sessions; ALFRED macro values use true first-release dates; CFTC uses `release_date`, never report date; weekly EIA histories use a documented conservative reference-plus-seven-day availability rule because the tracked files lack record-level timestamps; frozen regimes begin only on the next federal business session. All joins are backward as-of and preserve both reference and availability metadata. Missing values are neither globally imputed nor zero-filled.

NQ contains rates, real yield, curve, inflation expectations, credit, VIX, dollar, CFTC, frozen regime, technical, and cross-asset context. GC contains real yield, inflation and expectations, rates, dollar, CFTC, frozen regime, technical, and cross-asset context. SI contains Gold linkage, real yield, dollar, Copper, first-release growth, CFTC, seasonality, technical, and Gold/Silver ratio. CL contains first-release growth, dollar, CFTC, seven EIA weekly fundamentals, technical state, and the EIA front/second spread. NG contains CFTC, conservatively lagged storage, seasonality, technical state, and the EIA front/second spread.

## Gold/Silver ratio and continuous-futures limits

The Silver matrix materializes same-or-earlier aligned `GC=F / SI=F`, its registered historical 5D change, and expanding-prior-only z-score. These remain `RESEARCH_ONLY` and `HISTORICAL_CONTINUOUS_AUXILIARY`; they do not represent actual-contract execution, authoritative curve construction, roll cost, or exact futures P&L.

## Targets, walk-forward coverage, and benchmarks

5D, 10D, and 20D use trading sessions; 20D remains `MONTHLY_APPROXIMATION_HORIZON`. ME0–ME3 use final observed sessions. All 2026 outcomes and late-2025 targets landing in 2026 remain hidden. Expanding folds retain five-year minimum training and annual validation through 2025. `fold_feature_coverage.csv` records actual non-null training and validation coverage, so later-starting features are not counted in earlier folds. B0/B1 remain training-only sanity benchmarks; no predictive model or feature ranking was run.

## Events and transformation governance

The fourteen-family objective event taxonomy remains unchanged. Scheduled and realized states are separate, result availability is enforced, unknown dates remain null, and political direction is not encoded. Only pre-registered past-only transformations are materialized. Full-sample normalization, future-aware thresholds, global imputation, and arbitrary interpolation remain prohibited.

## Correction-pass portability

Deterministic rerun tests invoke the current interpreter through `sys.executable`, which is portable across Windows and Linux. Generated matrices stay ignored under `data/modeling/part6a`; tracked lineage, coverage, hashes, and audit files reproduce their construction.

## Final source-specific PIT timing audit

An observation date is not automatically a market-knowable date. The versioned source policy therefore treats matrix `observation_time` as a `TRADING_SESSION_DATE_LABEL` and the cutoff as `COMPLETED_SESSION_EOD`; it does not fabricate midnight UTC as a literal publication timestamp. H.15 DGS2/DGS5/DGS10/DFII10 observations become usable on the next US federal business release session, as does DFF under a conservative official-session rule. T10Y2Y and T10YIE use the next session because their same-day FRED update time is ambiguous or post-close. ICE BofA high-yield OAS also waits until the next session because historical dissemination timestamps are absent.

VIX is the explicit exception: its underlying information is the observable Cboe daily close, while FRED/Cboe-compatible files are only the archive, so the completed close is usable on that session. Auxiliary DXY, technical returns, cross-asset closes, commodity curve closes, and the Gold/Silver ratio likewise use `MARKET_CLOSE_SAME_SESSION` while retaining their research-only and non-executable-P&L caveats. ALFRED first releases and CFTC official release dates remain explicit-source policies. EIA remains conservatively delayed seven calendar days and exact record-level publication timestamps remain blocked. The next-session calendar uses US federal holidays; a perfect historical Federal Reserve Board-closure calendar remains a documented limitation. These rules remove artificial same-day knowledge without claiming predictive improvement.

## Blockers and readiness

Gold ETF flow, central-bank buying vintages, Gold/Silver inventories, the China industrial proxy, NG feedgas and historical weather-forecast vintages, licensed futures options, exact EIA publication timestamps, and complete policy-event archives remain blocked. The five real matrices, target locks, PIT joins, and fold-level coverage make the foundation ready for Part 6B, but this is data readiness—not evidence of predictive value. Part 6B must still perform pre-registered OOS/FDR/stability tests and may reject every candidate.
