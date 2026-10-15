# Part 7 — Multi-Asset Strategy and Risk Decision Engine

Part 7 consumes frozen Part 6A `2537b4fd00f5c1455336572c958293a28cbeede6`, Part 6B `1a6bec2690779a6cb4465f01c04dcb35bf7ec627`, and Part 6C `0f7d3c55f9f0387f0d9f23bc399a55e28bdeb8f2`. It does not invoke a Part 6 runner, refit a forecast model, repeat selection/FDR/calibration research, or use a 2026 outcome.

## Fixed strategy policy

Only a selected predictive continuous target in a tactical or swing role can become active. LONG requires probability >= 0.60 and positive expected return; SHORT requires probability <= 0.40 and negative expected return. These are FIXED_STRATEGY_POLICY_THRESHOLD_NOT_MODEL_OPTIMIZED assumptions. Benchmark distributions are context only. 20D remains a monthly approximation, while 20D/ME2/ME3 are context-only and cannot trigger a trade.

Current research biases are NQ=LONG_BIAS, GC=LONG_BIAS, SI=LONG_BIAS, CL=INSUFFICIENT_PREDICTIVE_EVIDENCE, NG=NEUTRAL; 10 horizon signals are active. CL has no predictive component and is INSUFFICIENT_PREDICTIVE_EVIDENCE. Tactical bias and swing confirmation remain separate.

## Execution governance

The 2026-09-18 feature snapshot is stale relative to the frozen Part 7 runtime evaluation date. Exact CME futures quotes, an explicit standard/micro contract choice with complete specification, and account equity are unavailable. Therefore price entries/stops/targets and contract quantities remain null, execution is blocked, and research bias is not represented as an executable action. Standard contract multiplier references are linked where present but are not treated as a complete runtime contract specification.

Return-space levels use only p10/p25/p75/p90 from the frozen distribution. Invalid directional geometry produces no synthetic level. Reward/risk values are research diagnostics, never exact futures dollar P&L. The sizing contract implements floor(equity × risk fraction / dollar risk per contract) only when all governed runtime inputs exist.

## Portfolio and events

Per-trade 0.5%, total-open-risk 2%, and cluster 1% caps are configurable GOVERNANCE_RISK_ASSUMPTION_NOT_MODEL_OPTIMIZED parameters. Metals/energy/equity-index concentration is exposed; cross-asset evidence remains descriptive. The governed event registry lacks complete verified future scheduling, so the engine reports FUTURE_EVENT_COVERAGE_INCOMPLETE rather than assuming no event. No political direction is assigned.

## Historical audit and handoff

Frozen pre-2026 OOS predictions receive the same fixed policy without threshold search. Fixed-horizon outputs are OVERLAPPING_FORWARD_RETURN_RESEARCH_DIAGNOSTIC; deterministic 5D/10D samples also report NON_OVERLAPPING_RETURN_RESEARCH. Neither is tradable or exact futures P&L. The dashboard contract exposes model type, probability, expected return, distributions, return-space risk, freshness, event/portfolio gates, blockers, diagnostics, and limitations without an arbitrary score.

Part 8 may render the contract. Missing live execution inputs do not block the research/dashboard handoff.
