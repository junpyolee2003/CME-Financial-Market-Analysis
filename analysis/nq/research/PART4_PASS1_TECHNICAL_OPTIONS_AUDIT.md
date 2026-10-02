# NQ Part 4 Pass 1 — Technical and Futures-Options Audit

## Scope

This pass implements descriptive common engines and an NQ reference state. It performs no predictive research, creates no score, scenario, directional recommendation, or trade plan, and does not use 2026 forward outcomes.

## Common technical engine

Daily and weekly engines completed from Yahoo NQ=F continuous auxiliary bars. Current descriptive states are `RANGE` daily and `TREND_UP` weekly. Continuous-series levels are explicitly not actual-contract execution levels.

Centered swing geometry is unavailable until `confirmation_date`; support/resistance, H&S candidates, Fibonacci anchors, and trendlines use only confirmed pivots. Thresholds are preregistered in `config/technical_engine_v1.yaml` and were not tuned on forward returns.

## Common futures-options engine

The provider-neutral raw-chain schema retains observed timestamps, source roles, delays, freshness, entitlement, quality flags, and nullable IV/OI/Greeks. Derived features are `CANDIDATE_UNVALIDATED`. Dealer GEX, gamma flip, dealer positioning, and max-pain measures are assumption-dependent and excluded by default.

NQ current chain status is `ENTITLEMENT_REQUIRED`. CQG is `INTERFACE_READY_PENDING_ENTITLEMENT`, licensed CME is `INTERFACE_READY_PENDING_LICENSE`, and Yahoo futures options are `UNSUPPORTED`. No chain, IV, OI, volume, or Greeks were fabricated.

## Multi-asset and archive readiness

NQ, GC, SI, CL, and NG futures-options targets are registered without substituting QQQ/NDX, GLD, SLV, USO, or UNG options. Timestamped raw-chain storage is reserved under the gitignored `data/update_cache/options/<ASSET>/` convention.

## Handoff

Ready for Part 4 Pass 2: `true`. Ready for Part 5 integration: `true`. Options research remains conditional on legally accessible, PIT-defensible history.
