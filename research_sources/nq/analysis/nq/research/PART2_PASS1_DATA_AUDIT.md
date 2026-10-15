# NQ Part 2 Pass 1 — Data Audit

## 1. Objective

Acquire, normalize, validate, and audit the data that Part 2 Pass 2 may use. No predictive relationship study, score, scenario, or trading signal is produced.

## 2. Providers tested

- SEC: `OK`
- Alpha Vantage: `OK`
- Finnhub: `OK`
- FRED: `OK`
- EIA: `OK`
- BEA: `OK`
- BLS: `SCHEMA_CHANGED`
- Census: `SCHEMA_CHANGED`
- EODHD: `OK`
- Nasdaq: `PROXY_QQQ_CURRENT`
- Yahoo: `AUXILIARY`

## 3. Current NDX universe

Current constituents acquired: 100. Official weight coverage: 0.0%.

## 4. SEC coverage

Company coverage: 98.0%. Mapping and companyfacts collection fail closed when the current universe or SEC_USER_AGENT is unavailable.

## 5. Earnings / estimates coverage

Alpha Vantage symbol coverage: 0; remaining queue: 100.

## 6. Point-in-time audit

SEC accepted_at is preferred and filing_date is the fallback. Unresolved availability is not backtest-allowed. Estimate fields remain UNCLEAR_PIT unless their historical vintage is validated.

## 7. Earnings calendar

Normalized earnings events: 90. Date-only announcements remain DATE_ONLY; no time is invented.

## 8. Economic calendar backbone

Status: `SCHEMA_READY_COLLECTION_DEFERRED`. Consensus is null when an approved provider is unavailable.

## 9. Live data capability

Finnhub: `UNKNOWN`. Yahoo NQ: `AUXILIARY` and always AUXILIARY.

## 10. Survivorship limitations

Historical membership: `DEFERRED_SURVIVORSHIP_RISK`. Current constituents cannot be used for historical index aggregation.

## 11. Feature availability matrix

Usable PIT: revenue_yoy, eps_yoy, operating_income_yoy, operating_margin, operating_margin_change, net_margin, free_cash_flow, free_cash_flow_yoy, shares_outstanding_growth. Current-only: None validated in this run. Deferred/unavailable: trailing_pe, forward_pe, earnings_yield, earnings_yield_minus_real_yield.

## 12. API/rate-limit constraints

Missing credentials and network-policy denials are recorded in provider health. Alpha Vantage uses a persistent queue and a default 20-request daily budget.

## 13. What Pass 2 may safely analyze

Only features marked USABLE_PIT with sufficient company and point-in-time membership coverage. No such index-wide study is authorized by this run.

## 14. Deferred items

Historical NDX membership/weights, unverified estimate vintages, official schedule downloads blocked by runtime policy, Finnhub entitlement testing, and exact futures execution/P&L remain deferred.

## 15. Pass 2 readiness

`true` — Company-level PIT studies may proceed; historical NDX aggregate research remains blocked.
