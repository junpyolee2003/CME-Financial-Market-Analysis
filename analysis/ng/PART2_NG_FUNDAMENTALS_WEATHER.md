# Prompt 2 — Natural Gas Fundamentals, Weather, Positioning, and Seasonality

## 1. Objective

Build a compact NG-specific physical and contextual evidence layer for Prompt 3. This report is descriptive and does not issue the final trade recommendation.

## 2. Prompt 1 continuity

Prompt 1 commit `dd02e2a8b9d0a4fe9521d794a8ae96e0f08d6cdb`, `handoff_prompt1.json`, and `ng_evidence_table.csv` are upstream inputs. The frozen Macro Regime was consumed without refit or relabeling. Historical tests end on 2025-12-31; 2026 observations are current/OOS context only.

## 3. Data sources

- EIA v2 and repository-versioned EIA data: Lower 48 storage, dry production, LNG exports, Henry Hub spot, and historical C1-C4.
- NOAA NCEI: realized CONUS monthly average temperature and 1991-2020 anomaly.
- NOAA/NWS: current seven-day point forecasts for five consuming-region proxies and current Gulf-state alerts.
- NOAA/CPC: current ENSO Diagnostic Discussion.
- CFTC Public Reporting: Disaggregated Futures Only, Natural Gas NYMEX 023651.
- Prompt 1 Yahoo NG continuous futures auxiliary target panel; it is not authoritative CME settlement history.

## 4. Storage

The panel has 873 weekly observations from 2010-01-01 through 2026-09-18. Surplus is storage minus the trailing same-week five-year average; negative four-week surplus change means tightening and positive means loosening. Current state: 3351.00 Bcf (observation 2026-09-18, current; ); versus five-year average: 51.40 Bcf (observation 2026-09-18, current; surplus); four-week change: -97.20 Bcf (observation 2026-09-18, current; tightening).

## 5. Production

Monthly dry production is converted from total MMcf to average Bcf/day without daily pseudo-replication. Current state: 113.71 Bcf/day (observation 2026-07-31, current; Monthly average); three-month change: 2.68 Bcf/day (observation 2026-07-31, current; ).

## 6. LNG

Monthly U.S. LNG exports remain aggregate, not terminal-level. Current state: 16.73 Bcf/day (observation 2026-07-31, current; Aggregate monthly exports); three-month change: -1.20 Bcf/day (observation 2026-07-31, current; ).

## 7. Global LNG context

PARTIAL. No reliable compact official historical Europe/Asia or TTF/JKM series was acquired without expanding scope. No substitute was fabricated. Prompt 3 should collect fresh external LNG demand, terminal, and price intelligence.

## 8. Weather

Historical weather contains 212 realized monthly CONUS observations through 2026-08-01. The area-weighted temperature anomaly is official; HDD/CDD fields are documented proxies derived from the monthly national mean, not official population-weighted degree days and not historical forecasts. Current weather is a separate five-city NWS seven-day forecast dataset. Structured 8-14 day probabilities remain PARTIAL.

## 9. ENSO / climate context

Current state: El Niño state (observation 2026-09-10, current; El Niño is strengthening, with a greater than 90% chance of a very strong event during the Northern Hemisphere fall and winter 2026-27.). This is seasonal climate context only, not a standalone signal.

## 10. Atlantic / Gulf event risk

Current state: 0.00 count (observation 2026-10-01, current; no_active_relevant_nws_alerts). The alert screen is event context, not a historical hurricane model.

## 11. CFTC

Current Managed Money net: -65547.00 contracts (observation 2026-09-22, current; ); historical percentile: 0.40 historical_percentile (observation 2026-09-22, current; ); four-week change: 6126.00 contracts (observation 2026-09-22, current; ). Positioning is treated as crowding/risk context rather than a mechanical directional signal.

## 12. Seasonality

Current phase: shoulder_transition state (observation 2026-10-01, current; ). October +20D historical median: 0.05 return (observation 2026-10-01, current; N=351; descriptive dispersion in seasonality output). Full N, tails, positive rate, and path-extrema medians are in `ng_seasonality.csv`; wide dispersion should not be hidden by averages.

## 13. Curve

Henry Hub spot: 3.18 $/MMBtu (observation 2026-09-29, current; ). Historical C1-C4 spreads are supported only through 2024-04-05. The current curve is PARTIAL and explicitly deferred to Prompt 3.

## 14. Interaction analysis

- Storage × LNG, storage_bucket=Q5 | lng_exports_3m_change_bucket=Q1, +20D: N=41, median=6.96%, difference vs unconditional=7.42%.
- Prompt 1 Macro Regime × Storage, regime=Overheating_Late_Expansion | storage_bucket=Q2, +20D: N=41, median=6.91%, difference vs unconditional=7.37%.
- Prompt 1 Macro Regime × Storage, regime=High_Inflation_Slowdown | storage_bucket=Q2, +20D: N=21, median=-7.45%, difference vs unconditional=-6.98%.
- Growth Momentum × Storage, growth_bucket=Q3 | storage_bucket=Q5, +20D: N=30, median=6.32%, difference vs unconditional=6.78%.
- Storage × Weather, storage_bucket=Q5 | temperature_anomaly_f_bucket=Q2, +20D: N=55, median=5.99%, difference vs unconditional=6.45%.
- Prompt 1 Macro Regime × Storage, regime=High_Inflation_Slowdown | storage_bucket=Q3, +20D: N=25, median=5.35%, difference vs unconditional=5.81%.
- Storage × Weather, storage_bucket=Q3 | temperature_anomaly_f_bucket=Q3, +20D: N=49, median=5.32%, difference vs unconditional=5.78%.
- Growth Momentum × Storage, growth_bucket=Q1 | storage_bucket=Q4, +20D: N=42, median=-6.17%, difference vs unconditional=-5.70%.

Interaction cells below N=20 are marked descriptive/insufficient. Cross-frequency interactions use one storage release as the observation unit.

## 15. Most usable fundamental relationships

- C4-C1 spread (dollars_per_mmbtu): status `relatively_robust`, rho +20D=0.268, q=0.000, N=3636; broadly_increasing.
- C2-C1 spread (dollars_per_mmbtu): status `relatively_robust`, rho +20D=0.207, q=0.000, N=3636; broadly_increasing.
- Dry gas production (3M_change_bcf_per_day): status `usable`, rho +20D=-0.158, q=0.056, N=193; mixed_or_non_monotonic.
- Storage surplus vs 5Y (level_bcf): status `weak`, rho +20D=0.130, q=0.001, N=671; broadly_increasing.
- Weekly injection/withdrawal (1W_change_bcf): status `relatively_robust`, rho +20D=0.117, q=0.001, N=829; broadly_increasing.
- U.S. LNG exports (3M_change_bcf_per_day): status `weak`, rho +20D=-0.091, q=0.417, N=193; mixed_or_non_monotonic.

Classification considers sample size, FDR, horizon consistency, bucket shape, materiality, and split-sample direction. Statistical significance is not equated with economic importance.

## 16. Weak / unstable relationships

- Storage surplus vs 5Y (level_bcf): Historically positive association with NG forward returns; no trade label assigned.
- Storage surplus change (4W_change_bcf): Historically negative association with NG forward returns; no trade label assigned.
- Dry gas production (level_bcf_per_day): Historically positive association with NG forward returns; no trade label assigned.
- U.S. LNG exports (level_bcf_per_day): Historically negative association with NG forward returns; no trade label assigned.
- U.S. LNG exports (3M_change_bcf_per_day): Historically negative association with NG forward returns; no trade label assigned.
- CONUS temperature anomaly (level_f): Historically positive association with NG forward returns; no trade label assigned.
- HDD proxy anomaly (monthly_degree_days): Historically negative association with NG forward returns; no trade label assigned.
- CDD proxy anomaly (monthly_degree_days): Historically negative association with NG forward returns; no trade label assigned.

## 17. Current NG-specific state

See `ng_current_fundamental_snapshot.csv`. Every row includes observation date, collection date, source, and freshness. The snapshot remains descriptive and has no aggregate trade label.

## 18. Important limitations

- Monthly production/LNG release dates are approximated as the end of the second following month.
- Storage five-year averages are trailing same-ISO-week calculations from available repository history, not EIA's separately published five-year average product.
- Historical weather is realized and area-weighted; it is not a historical forecast-vintage backtest.
- Forward returns use Prompt 1's Yahoo continuous futures auxiliary series and can contain roll artifacts.
- Overlapping forward-return horizons create dependence; findings are association, not causation.
- Current curve, structured 8-14 day weather, and global LNG context remain partial.

## 19. What Prompt 3 must investigate next

Refresh the latest EIA storage release and consensus, production/STEO, LNG terminal outages and ramp-ups, weather and HDD/CDD forecast revisions, ENSO changes, Gulf risks, Europe/Asia LNG and TTF/JKM context, analyst outlooks, the live Henry Hub curve, options volatility/skew, major news, and observed price reactions.
