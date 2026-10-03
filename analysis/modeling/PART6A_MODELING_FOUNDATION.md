# Part 6A — Modeling and Market-Event Validation Foundation

As of: 2026-10-03T18:00:00+09:00

## Purpose and frozen dependencies

Part 6A freezes feature, target, PIT, split, benchmark, and event-study contracts without selecting a feature or competing a model. Parts 0–5, `macro_regime_v2_2026-09-23`, and NQ Parts 1–4 remain read-only. NQ Part 3 and Part 4 global-FDR significant counts remain zero.

## Candidate universe

The registry covers NQ, GC, SI, CL, and NG with 73 candidates. Gold explicitly includes ETF flow (`DEFERRED_PROVIDER`), central-bank buying (`LOW_FREQUENCY_CONTEXT`), and registered/eligible/total inventory (`DEFERRED_PROVIDER`). Silver explicitly includes the auxiliary Gold/Silver ratio (`RESEARCH_ONLY` with roll sensitivity required), a China/industrial proxy (`DEFERRED_PROVIDER`), and exchange inventory (`DEFERRED_PROVIDER`). No candidate is retained for a final model.

By asset the registry contains NQ 18, GC 13, SI 14, CL 15, and NG 13 candidates. NQ preserves rates, real yield, curve, inflation expectations, liquidity, credit, dollar, volatility, positioning, SEC fundamentals, technical, cross-asset, and event context. GC adds the three audited demand/inventory gaps. SI keeps Gold linkage separate from Copper and the unverified China proxy. CL covers EIA supply, inventory, refining and flow series plus curve, positioning, macro, dollar, technical, event, and OPEC context. NG separates realized observations from unavailable historical forecast vintages and blocks unsafe weather/HDD/CDD features.

## Source, PIT, and release-aware alignment

Reference dates never substitute for trader availability. Backward as-of joins use `available_at`, permit forward-fill only after publication for latest-known-state semantics, preserve missingness, and prohibit release interpolation and full-sample normalization. Allowed transforms are expanding-prior-only or fold-training-only. CFTC uses release date rather than report date; EIA observation periods remain distinct from release availability; SEC uses filing acceptance availability.

The transformation registry stays deliberately small: levels, limited pre-registered changes, expanding-prior-only states, or fold-training-only normalization. Full-sample z-scores, future-aware thresholds, full-sample winsorization, and future-informed clipping are forbidden.

## Targets and timing

5D, 10D, and 20D use trading-session horizons. 20D is only `MONTHLY_APPROXIMATION_HORIZON`. ME0–ME3 use the final valid observed trading session of the destination calendar month. Auxiliary continuous futures are `VALID_FOR_RESEARCH_FORECAST_TARGETS_ONLY` and `NOT_VALID_FOR_EXACT_FUTURES_PNL`. Day-T-close features have earliest executable session T+1. All 2026 target values are suppressed; 2026 rows are feature-only and final-OOS locked.

The EOD contract uses the completed Day T close plus information public by the cutoff. Day T is an explicitly labeled research reference, not executable P&L; Part 7 owns execution assumptions. Late-2025 forward targets whose outcome falls in 2026 are suppressed as well.

## Walk-forward and benchmarks

Expanding folds use at least five calendar years of training and approximately one calendar year of validation, ending with validation year 2025. No 2026 fold exists. B0 zero return and B1 training historical mean are framework sanity checks estimated only on each fold's training sample; they are not model competition.

## Continuous futures and options

Yahoo continuous series remain auxiliary research targets, never exact futures P&L, roll cost, or execution prices. Options modeling for all five assets is `DEFERRED_LICENSE_REQUIRED`; no ETF proxy substitution or options feature was created.

## Market-impact event taxonomy and PIT

Fourteen families cover macro, monetary policy, corporate, energy, positioning, futures structure, elections, legislation, fiscal policy, trade policy, sanctions, executive action, regulation, and geopolitical policy. Election schedules and results are distinct. Results require `result_available_at`. Legislation preserves every documented stage from introduction through implementing rule. `scheduled_at`, `announced_at`, `available_at`, and `effective_at` are distinct; unknown future dates and consensus remain null. Political affiliation is never mapped to direction.

Official-source due diligence is recorded for FEC and election authorities, Congress.gov, the Federal Register, White House publications, Treasury/OFAC, USTR, SEC/CFTC, and relevant agencies. Source-specific gaps remain conditional rather than being filled with inferred timestamps. Event timing, affected assets, and transmission channels are objective context fields; directional effect stays null and Part 6B pending.

## Future Part 6B event studies

Windows T-20D, T-10D, T-5D, T-1D, T, T+1D, T+5D, T+10D, and T+20D are pre-registered for association studies, not causal conclusions. Small election and legislation samples may remain context-only or insufficient-sample; pseudo-precision and probability generation are prohibited.

Cross-asset work is likewise pre-registered, not executed: 20D/60D/120D correlation, regime conditioning, lead/lag, relative strength, divergence, volatility spillover, and partial relationships controlling macro factors. A relationship is never promoted to causality.

## Data-quality governance

The tracked audit records duplicates, sorting, OHLC validity, stale spans, gaps, extreme moves, possible unit changes, calendar mismatch, roll artifacts, missingness clusters, timezone issues, and metadata checks for provider definitions, release dates, and ambiguous event or legislative timing. Suspicious observations are flagged and retained for review; none are silently deleted.

## Source blockers and readiness

Known blockers are the licensed options archive, Gold ETF/central-bank/inventory PIT archives, a defensible China release-vintage proxy, Silver inventory archives, NG historical forecast vintages, actual multi-contract curve histories, and complete official political-policy timestamp archives. The minimally defensible pre-2026 foundation is ready for Part 6B, but predictive power has not been claimed and every blocked family stays excluded until resolved.

Exact limitations are that auxiliary continuous futures cannot supply actual-contract execution or roll P&L; options remain license-blocked; several commodity fundamental archives lack defensible PIT vintages; current SEC proxy cohorts are not historical NDX membership; and sparse political samples may never support predictive use. Part 6B must resolve or exclude these items, apply the pre-registered FDR/stability tests, and may still conclude that no feature adds value.
