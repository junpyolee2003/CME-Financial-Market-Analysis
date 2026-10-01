# Natural Gas Current Market Strategy — Prompt 3

**Analysis as of:** 2026-10-01T07:53:06.704248+00:00
**Execution contract:** `NGX26.NYM` (November 2026), latest observed close **2.972 USD/MMBtu**. The contract is selected from actual listed maturities with positive reported volume; the continuous `NG=F` series is used only as an auxiliary continuity/reference series.

## Executive conclusion

**Directional bias: Neutral / Mixed. Confidence: Low. Current action: NO TRADE.**

The market is inside the objective prior-60-session range of **2.896–3.399**. Curve and some balance signals are constructive, but weather is regionally mixed, technical momentum is decelerating, the daily trend is range, and options/global-LNG intelligence is incomplete. The framework therefore requires price confirmation rather than forcing a directional call.

## Upstream audit

Prompt 1 and Prompt 2 artifacts were consumed unchanged. All historical remapping uses the fixed **2009-11-01 through 2025-12-31** reference; 2026 is OOS/current context only. The audit records 12 supported items and 1 usable-with-caution items. Curve evidence was re-run after Prompt 1 return/volume roll exclusions. Interaction cells were re-tested with N≥20, permutation tests, BH-FDR, and bootstrap intervals. Seasonality reports both daily-start counts and distinct years because overlapping forward paths are not independent episodes.

## Current macro prior

The frozen OOS snapshot remains **High_Inflation_Slowdown** with positive Growth Momentum. Prompt 1 found Growth Momentum usable as context, but generic macro variables had limited direct NG predictive power; this layer does not override physical or price confirmation.

## Current storage

Storage versus five-year average is 51.40 Bcf; the four-week surplus change is -97.20 Bcf. The level and tightening direction are deliberately kept separate. Reliable consensus was unavailable, so no surprise was fabricated.

## Production

Realized dry-gas production three-month change is 2.68 Bcf/day. Realized July data and the October STEO projection are separate rows.

## U.S. LNG

Aggregate LNG exports three-month change is -1.20 Bcf/day. Terminal-specific status for Freeport, Plaquemines, Sabine Pass, Corpus Christi, and Calcasieu Pass/Venture Global is PARTIAL because no sufficiently reliable permitted current source was acquired.

## Global LNG

PARTIAL. TTF/JKM provider proxies are auxiliary only; Europe storage, regional demand flows, disruptions, and a unit-consistent U.S.–Europe/Asia arbitrage measure remain unavailable.

## Weather / HDD / CDD

CPC 8–14 day categorical map: Pacific and Southwest: above (70%-90%); Northern Rockies: above (60%-80%); Northern Plains: above (50%-70%); Central and Southern Plains: above (33%-50%); Midwest: near_normal (not quantified on categorical map); Gulf Coast and Southeast: near_normal (not quantified on categorical map); Northeast: below (33%-40%); Florida: above (40%-60%). These are favored-category map ranges; missing category probabilities were not inferred. The 1–7 day degree-day estimates are explicitly equal-weight five-city proxies, not official population-weighted HDD/CDD.

## ENSO / Gulf risk

No materially newer ENSO release existed before the announced 2026-10-08 update, so Prompt 2 context is carried forward. The NWS Gulf-state tropical alert screen found no active matching alert at collection time; storms are not mechanically classified bullish.

## CFTC positioning

Managed-money net is -65547 contracts at a fixed-reference percentile of 0.37 historical_percentile. This is crowding/squeeze context, not an isolated direction signal.

## Current futures curve

Actual-contract curve: C1 2.972, C2 3.318, C3 3.702, C4 3.385, C5 2.732, C6 2.640. The curve has a winter hump and mixed shape beyond it. C2-C1 and C4-C1 remain historically constructive after roll exclusions, but seasonal carry and unavailable same-contract historical target testing constrain interpretation. Open interest is explicitly missing.

## Options / volatility

PARTIAL. A reliable chain, implied volatility, skew, put/call structure, and strike-level OI were unavailable; none were fabricated.

## Weekly technical analysis

The roll-affected continuous series supplies long weekly context. Weekly trend state is **bearish**; it is not used for executable levels.

## Daily technical analysis

The actual `NGX26.NYM` series supplies tactical execution. Daily trend is **range**, momentum **decelerating**, and volatility **normal**. ATR(14) is **0.114**.

## Key support / resistance

The objective dominant actual-contract range is **2.896–3.399**. Location is **mid-range**. Fibonacci and swing levels are in the machine-readable files; they are not mixed with continuous-series execution levels.

## Current catalysts

The near-term calendar includes weekly EIA storage, weather/CPC revisions, weekly CFTC, `NGX26.NYM` expiry/roll, and unscheduled LNG events. Missing consensus and options-expiry details remain null/PARTIAL.

## Integrated evidence matrix

The hierarchy is macro prior → physical fundamentals → live pricing/positioning → technical timing → catalysts. It is not a numeric vote. Constructive storage tightening and curve evidence conflict with rising production, falling recent LNG exports, mixed weather, bearish weekly context, range-bound daily price, and missing options/global modules.

## Bull scenario

Balance tightens and price closes/holds above 3.399; colder revisions, tight EIA data, LNG strength, or short covering may catalyze it.

## Base scenario

Mixed shoulder-season fundamentals keep price within 2.896–3.399. No arbitrary probability is assigned.

## Bear scenario

Loose storage/rising supply dominates and price closes/holds below 2.896; warm revisions or an LNG outage may catalyze it.

## Primary trade plan

Conditional long breakout above 3.399. Exact entry, ATR-buffered stop, targets, R-multiples, cancellation, and trailing rules are in `trade_plan.csv`.

## Alternative trade plan

Conditional short breakdown below 2.896, activated only after confirmation.

## No-trade conditions

`No trade` is ACTIVE while price remains inside the range without a confirmed close/hold beyond either boundary, or if execution-contract liquidity migrates before entry.

## Risk / position sizing

Risk per standard contract equals `abs(entry - stop) × 10,000`; risk per Micro contract equals `abs(entry - stop) × 1,000`. Maximum contracts equal `floor(allowed portfolio dollar risk / dollar risk per contract)`. Account size and risk tolerance are intentionally not assumed. Gaps and slippage can exceed modeled stop risk; verify live specifications before execution.

## Final research takeaways

The current evidence does not justify an unconditional position. The curve remains the strongest surviving historical NG-specific signal, but present conflicts and missing risk-pricing data require technical confirmation. The decision is **NO TRADE / WAIT** with low confidence in any pre-trigger direction.

## Limitations

This is conditional research, not personalized investment advice. Data vintages differ, some EIA monthly observations are lagged, provider quotes are not official settlements, current options/open-interest detail is unavailable, current weather aggregation is approximate, and historical associations are not causal forecasts. Contract rolls, basis, liquidity migration, and event gaps can materially change execution.
