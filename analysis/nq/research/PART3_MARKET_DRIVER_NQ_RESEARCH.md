# NQ Part 3 — Market-Driver × NQ Relationship Research

## Scope

This report studies historical associations between preregistered PIT-governed market drivers and subsequent NQ returns. It is not causal identification, a trading strategy, a score, a scenario, or an exact futures P&L study.

## Frozen confirmatory family

The family was frozen at 24 planned features × 5D/10D horizons. 21 features were available; ambiguous CFTC definitions were marked `PRIMARY_UNAVAILABLE` rather than substituted. One global BH-FDR correction governs primary significance.

## Timing and normalization

Completed date-T information enters only at the first NQ close strictly after T. Continuous features use expanding strictly-prior median/MAD normalization, IQR fallback, a relative scale floor, and ±10 clipping. No 2026 price or outcome enters inference.

## Statistical method

Each primary relationship uses univariate OLS with Newey-West/HAC covariance and `maxlags = horizon_days`. Numerical p-values are floored at machine tiny. Within-family q-values are diagnostics only; global q-values determine confirmatory support.

## Primary findings

No primary relationship passed the global BH-FDR threshold.
Nominal p-values alone are not treated as support.

## Cross-asset research

GC, SI, HG, CL, NG, ES, RTY, ZN, ZT, and DXY are first-class explanatory inputs. Rolling co-movement, exploratory lead/lag, divergence, roll sensitivity, regime conditioning, and fixed-control shared-factor sensitivity are reported separately. No association is described as causal impact.

## Liquidity, breadth, and source limits

RRPONTSYD is the only formal primary liquidity input. WALCL, WTREGEN, WRBWFRBL, NFCI, STLFSI4, and conventional net liquidity remain deferred for unresolved publication timing. Historical NDX breadth remains `DEFERRED_SURVIVORSHIP_RISK`. Yahoo continuous futures remain auxiliary and cannot support exact roll, settlement, realtime, or P&L claims.

## Event research

Event research status: `DEFERRED_RELEASE_TIMESTAMP_UNAVAILABLE`. Official value series were not converted into event histories without defensible release availability. Existing Part 2 earnings infrastructure remains unchanged; consensus and surprise are never fabricated.

## Handoff

Ready for Part 4: `true`. Ready for Part 5 integration: `true`. Statistical significance is not required for research completion.
