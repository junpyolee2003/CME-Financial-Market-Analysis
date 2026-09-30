# Part 1 — Macro → Natural Gas Historical Evidence

## 1. Objective

Identify compact, economically interpretable historical macro relationships with Natural Gas returns for downstream fundamentals and scenario work. This report does not make a Long/Short recommendation.

## 2. Data & Method

- Historical selection sample: 2009-11 through 2025-12. Forward paths ending after 2025-12 are excluded from estimation.
- 2026: out-of-sample current context only.
- NG source: Yahoo continuous Natural Gas futures auxiliary historical research series; not authoritative CME settlement history.
- Frozen baseline: `macro_regime_v2_2026-09-23`; no refit or relabeling.
- Continuous evidence: headline Spearman correlations, supporting Pearson correlations, Benjamini-Hochberg FDR, compact predefined lags, quintile buckets, OLS with HAC/Newey-West (`maxlags = horizon - 1`), non-overlapping sensitivity, three-year rolling stability, and existing roll-suspect filters.
- Interpretation: historical conditional / ex-post relationship evidence, not a historically tradable real-time signal.

## 3. Important limitations

Revised/ex-post macro history is used without a full vintage or consensus reconstruction. Release timing is monthly/as-of where available, older observations can be missing, roll metadata is limited, and continuous futures can contain roll artifacts. Results are associations rather than causal estimates.

## 4. Macro Regime × NG

- Overheating_Late_Expansion: N=12, median +20D=16.06%, positive rate=66.7%.
- Reflation_Recovery: N=71, median +20D=1.91%, positive rate=59.2%.
- Disinflationary_Slowdown: N=67, median +20D=-1.64%, positive rate=38.8%.
- High_Inflation_Slowdown: N=43, median +20D=-4.21%, positive rate=44.2%.

## 5. Growth variables

See `ng_evidence_table.csv`; Growth Momentum, PMIs, claims, unemployment, and real GDP are sampled at monthly observation dates to avoid treating repeated monthly values as independent daily releases.

## 6. Inflation variables

Inflation Momentum is evaluated at monthly frequency with level and one-month change. No 2026 observation participates in relationship selection.

## 7. Rates / real yields / curve

US 2Y, US 10Y, 10Y real yield, and 2s10s use predefined level/change transforms only. Overlapping-return regressions use HAC errors.

## 8. USD

DXY is evaluated as level, 5D return, and 20D return with 0D/5D/20D limited lag checks.

## 9. Risk / volatility

VIX and MOVE use level, 5D change, and 20D change. Rolling sign stability is descriptive, not a recommendation.

## 10. Cross-asset signals

Nasdaq100 and Copper use 5D/20D returns; Gold, Wheat, and SKEW are optional low-cost extensions. No NG-derived feature is used as an explanatory macro variable.

## 11. Most usable historical relationships

- Growth_Momentum (level): usable; rho 5D/10D/20D = 0.086/0.127/0.168; roll=stable_direction.
- ISM Manufacturing PMI (distance_from_50): usable; rho 5D/10D/20D = 0.014/0.114/0.162; roll=stable_direction.

## 12. Weak / unstable relationships

- Copper Futures (20D_return): weak; rho 5D/10D/20D = -0.021/-0.030/-0.049; roll=stable_direction.
- Copper Futures (5D_return): weak; rho 5D/10D/20D = 0.032/0.049/0.002; roll=sign_flip_under_filter.
- Gold (20D_return): weak; rho 5D/10D/20D = -0.010/0.016/0.071; roll=stable_direction.
- Nasdaq100 Futures (20D_return): weak; rho 5D/10D/20D = -0.003/-0.025/-0.045; roll=sign_flip_under_filter.
- Nasdaq100 Futures (5D_return): weak; rho 5D/10D/20D = 0.010/0.002/-0.001; roll=sign_flip_under_filter.
- Wheat (20D_return): weak; rho 5D/10D/20D = -0.030/-0.032/-0.060; roll=stable_direction.
- Growth_Momentum (1M_change): weak; rho 5D/10D/20D = 0.074/0.078/0.029; roll=stable_direction.
- ISM Manufacturing PMI (1M_change): weak; rho 5D/10D/20D = 0.053/0.134/0.131; roll=stable_direction.
- ISM Services PMI (1M_change): weak; rho 5D/10D/20D = 0.113/0.034/0.071; roll=stable_direction.
- ISM Services PMI (distance_from_50): weak; rho 5D/10D/20D = -0.021/0.004/0.112; roll=stable_direction.
- ISM Services PMI (level): weak; rho 5D/10D/20D = -0.021/0.004/0.112; roll=stable_direction.
- Initial Claims 4W MA (1M_change): weak; rho 5D/10D/20D = -0.086/-0.133/-0.097; roll=stable_direction.

## 13. What Prompt 2 should investigate next

Interact the most usable macro states with EIA storage, production, LNG exports, Henry Hub, HDD/CDD, weather, CFTC positioning, and seasonality. Treat macro evidence as context and test whether fundamentals strengthen, neutralize, or reverse it.

## 14. OUT-OF-SAMPLE CURRENT CONTEXT — 2026

- As of: 2026-09-23 (Partial_Month_Snapshot)
- Current frozen Final Regime: High_Inflation_Slowdown
- Growth × Inflation clock: growth_up_inflation_down

- Growth_Momentum (level): current=0.2879213121705485, historical association=positive, evidence=usable, roll=stable_direction.
- Inflation_Momentum (level): current=-0.46353512655529344, historical association=positive, evidence=weak, roll=stable_direction.
- DXY (20D_return): current=0.018166242751419315, historical association=positive, evidence=weak, roll=stable_direction.
- US 10Y real yield (level): current=2.62, historical association=negative, evidence=weak, roll=stable_direction.
- VIX (level): current=14.87, historical association=negative, evidence=weak, roll=stable_direction.
- MOVE (level): current=78.5609, historical association=negative, evidence=weak, roll=stable_direction.
- 2s10s (level): current=0.25, historical association=negative, evidence=weak, roll=stable_direction.
- Nasdaq100 Futures (20D_return): current=0.059902482345205676, historical association=negative, evidence=weak, roll=sign_flip_under_filter.
- Copper Futures (20D_return): current=0.01669274778955998, historical association=negative, evidence=weak, roll=stable_direction.

These mappings apply the pre-2026 evidence table without retuning thresholds, transforms, lags, or classifications.
