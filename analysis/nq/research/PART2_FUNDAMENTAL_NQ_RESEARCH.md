# NQ Part 2 — Fundamental × NQ Relationship Research

## 1. Objective

Evaluate descriptive/predictive associations between PIT-safe company filing features and subsequent NQ returns. This is not a causal or trading study.

## 2. Current-proxy-cohort limitation

The population is `CURRENT_PROXY_COHORT`. It is not historical NDX membership. QQQ weights are never applied backward; survivorship status is `DEFERRED_SURVIVORSHIP_RISK`.

## 3. SEC PIT methodology

`accepted_at` controls availability when present; `filing_date` is the fallback. `period_end` never controls information availability. Each economic identity keeps only its first-known observation. Later identical disclosures and later revisions/restatements are excluded from primary events and retained in `fundamental_revision_audit.csv`.

## 4. Feature construction

Nine verified SEC features use comparable fiscal periods. Pooled inference uses prior-only within-ticker robust z-scores: median center, 1.4826×MAD scale, IQR/1.349 fallback, a numerical relative floor, and a fixed ±10 inference cap. Center, scale, method, unclipped value, and clipping status are recorded. Full-sample tail summaries are diagnostic only.

## 5. Conservative signal timing

The entry reference is the first available NQ trading close strictly after the filing information date.

## 6. NQ price-source limitation

Yahoo `NQ=F` is `CONTINUOUS_AUXILIARY`, valid for relationship research but not exact futures P&L, roll cost, settlement, expiry, slippage, or execution claims.

## 7. Sample and 2026 exclusion

Research sample: 2009-11-01 through 2025-12-31; 2026 outcomes included: `false`.

## 8. Statistical framework

Primary inference is univariate OLS with two-way clustered covariance by ticker and signal calendar month. IID standard errors are never substituted. Numerical p-values are floored at machine tiny and reported with `neg_log10_p_value`; coefficients are also reported in basis points.

## 9. FDR results

No empirical relationship results were generated in this runtime because the populated local SEC input is unavailable. BH-FDR is applied once across the nine-feature × five-horizon family (maximum 45 tests).

## 10. Quintile diagnostics

Quintiles are descriptive and safely report insufficient variation when duplicate edges prevent five bins.

## 11. Same-date sensitivity

Company signals are collapsed to an unweighted event-day median. This is not an index aggregate. Primary 5D/10D rows report whether event-day and company-event coefficient signs agree.

## 12. Roll sensitivity

Primary 5D/10D results compare all observations with two suspect-date exclusions. Suspect dates are not asserted to be confirmed rolls.

## 13. Time stability

Rolling 60-month windows advance in 12-month steps and require sufficient samples and at least three valid windows before stable direction can be reported.

## 14. Alpha Vantage limitation

Alpha enrichment status: `DEFERRED_RATE_LIMITED`. This pass makes no Alpha network calls and excludes current-only estimates from historical inference.

## 15. Findings

No empirical relationship results were generated in this runtime because the populated local SEC input is unavailable.

## 16. What Part 2 does not establish

No causality, historical NDX aggregate, exact futures P&L, score, optimized weights, directional recommendation, or trading rule is established. `shares_outstanding_growth` remains in the 45-test family but is explicitly split-sensitive and must not be interpreted as pure dilution.

## 17. Handoff to Part 3 / Part 5

Previous Pass 2 results invalidated for data integrity: `true`. Ready for Part 3: `false`. Ready for later Part 5 evidence integration: `false`. Statistical significance is not a completion requirement.
