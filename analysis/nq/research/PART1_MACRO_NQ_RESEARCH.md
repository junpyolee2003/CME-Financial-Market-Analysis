# NQ Part 1 — Macro Regime × NQ Historical Relationship

> **PROVISIONAL / NON-AUTHORITATIVE.** Every result uses Yahoo `NQ=F` auxiliary data. This is descriptive state-conditioned research, not a strategy backtest or trading recommendation.

## 1. Objective

Describe how subsequent NQ close-to-close returns varied across immutable frozen Macro Regime labels without changing or refitting the macro baseline.

## 2. Data & methodology

- Price source: `Yahoo NQ=F`; role `auxiliary`; authoritative `false`.
- Research anchors: `2009-11-01` through `2025-12-31`; every 2026 outcome is excluded.
- Horizons: 1, 3, 5, 10 and 20 trading days; 5D/10D are preregistered primary tactical horizons.
- Inference: one-regime-versus-complement OLS with horizon-minus-one HAC lags; BH-FDR is applied across 20 regime × horizon tests.
- Bootstrap: 2000 deterministic resamples for mean, median and positive-rate intervals.
- Path risk uses EOD closes inside each forward window; it does not imply intraday execution.

## 3. Important limitations

Yahoo's continuous series does not provide authoritative contract rolls, settlement, expiration, or exact production P/L. Frozen labels are in-sample macro classifications, not walk-forward trading signals. Overlapping forward windows can induce dependence; HAC mitigates but does not eliminate all specification risk.

## 4. Regime-conditioned return distributions

- Disinflationary_Slowdown at 5D: mean 0.0093, median 0.0093, positive rate 0.657, volatility 0.0234, ES10 -0.0369 (n=67; provisional).
- High_Inflation_Slowdown at 5D: mean 0.0021, median 0.0055, positive rate 0.628, volatility 0.0328, ES10 -0.0610 (n=43; provisional).
- Overheating_Late_Expansion at 5D: mean -0.0066, median 0.0055, positive rate 0.583, volatility 0.0277, ES10 -0.0545 (n=12; provisional).
- Reflation_Recovery at 5D: mean 0.0024, median 0.0047, positive rate 0.577, volatility 0.0292, ES10 -0.0530 (n=71; provisional).
- Disinflationary_Slowdown at 10D: mean 0.0116, median 0.0152, positive rate 0.642, volatility 0.0401, ES10 -0.0603 (n=67; provisional).
- High_Inflation_Slowdown at 10D: mean 0.0120, median 0.0125, positive rate 0.605, volatility 0.0382, ES10 -0.0527 (n=43; provisional).
- Overheating_Late_Expansion at 10D: mean -0.0155, median -0.0095, positive rate 0.417, volatility 0.0385, ES10 -0.0743 (n=12; provisional).
- Reflation_Recovery at 10D: mean 0.0076, median 0.0122, positive rate 0.648, volatility 0.0347, ES10 -0.0548 (n=71; provisional).

No regime is ranked from mean return alone; the accompanying CSV retains dispersion, quantiles, downside tails, bootstrap intervals, and unconditional differences.

## 5. Downside and tail behavior

`regime_distribution_summary.csv` reports p05/p10, expected shortfall, worst outcomes, upside/downside tails and asymmetry. `regime_forward_return_observations.csv` reports provisional close-path MAE/MFE.

## 6. Statistical inference + FDR

Reliable tests passing BH-FDR at 5%: 0 of 20. LOW_SAMPLE rows remain visible and are never presented as reliable significance.

## 7. Regime transitions

The transition table contains 10 overall horizon/status comparisons plus sparse from/to pairs. Pair rows below n=20 are marked LOW_SAMPLE.

## 8. Time stability

Five-year windows with 12-month steps produced 20 regime/horizon stability summaries; 9 are limited or directionally unstable under the preregistered rule.

## 9. Roll sensitivity

Material roll-filter changes under preregistered thresholds: 2 table rows. Suspect flags identify diagnostics, not confirmed roll events.

## 10. Continuous macro-state results

`DEFERRED_UNAVAILABLE`: historical state-score artifacts exist only as unversioned processed outputs outside the frozen snapshot. Consuming or rebuilding them here could silently refit or alter provenance, so no continuous-state statistics are reported.

## 11. Provisional findings

The CSV outputs document historical conditional associations and their uncertainty. They are suitable for hypothesis documentation, not production futures evidence.

## 12. What Part 1 does NOT establish

It does not establish causality, a directional forecast, optimal regime ranking, trade P/L, Sharpe, CAGR, entry/exit rules, position sizing, or a Long/Short policy.

## 13. Requirements for authoritative rerun

Provide source-supplied individual NQ contracts with OHLC, official settlement, volume, open interest and expiration dates, reconstruct the governed continuous series, then rerun with `--price-mode authoritative_contracts`. The pipeline will not fall back to Yahoo.
