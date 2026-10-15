# NQ Part 3 Pass 1 — Market-Driver Data Audit

## Scope

This pass builds governed market-driver, cross-asset, positioning, event, and live-data interfaces. It performs no predictive study, scenario analysis, score, recommendation, or trade plan.

## Point-in-time policy

Completed market observations from date T are first eligible on the next NQ session. CFTC availability uses `release_date`, never Tuesday `as_of_date`. Weekly series without defensible publication metadata are `PIT_UNCLEAR` and excluded from later formal inference until resolved.

## Cross-asset governance

GC, SI, HG, CL, NG, ES, RTY, ZN, ZT, and DXY are preregistered candidate inputs. Yahoo continuous histories are auxiliary and cannot support official settlement, exact roll, exact futures P&L, or official realtime claims.

## Breadth

Historical NDX breadth remains `DEFERRED_SURVIVORSHIP_RISK`. Current proxy breadth is a current-dashboard-only schema and cannot be applied backward.

## Events and consensus

The existing deterministic Part 2 earnings event table is preserved. Official macro event schemas are ready, but their historical/current collection is not implemented by this runner. Consensus remains null unless an approved structured provider supplies a PIT-available value; surprise is not calculated otherwise.

## Provider state

BLS: `PARSER_READY_NOT_TESTED_THIS_RUN`. Census: `PARSER_READY_NOT_TESTED_THIS_RUN`. These official response parsers fail explicitly on unsupported envelopes, and an audit-only run does not claim unobserved connectivity.

## Live-ready architecture

Fast-market schema v2 includes event and receipt timestamps, bid/ask, volume, delay, freshness, and entitlement fields. Realtime status requires entitlement and timestamp evidence. Finnhub remains UNKNOWN, Yahoo AUXILIARY polling, and CQG INTERFACE_ONLY.

## Refresh design

The provider-neutral contract supports FAST MARKET, SLOW DATA, and dependency-driven STATE/MODEL loops. `--refresh-current` loads `.env` through the secret-safe provider utility, exercises FRED/Yahoo and minimal BLS/Census/Finnhub health paths, and writes only to `data/update_cache/nq/part3/`. The final design does not require a manual refresh button.

## Handoff

Historical research ready: `true`. Current operational status: `AVAILABLE_WITH_STALE_COMPONENTS`. Ready for Part 3 Pass 2: `true`. Predictive research performed: `false`.
