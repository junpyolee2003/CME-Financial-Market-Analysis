# Axis 2 Stage 1 — 2026-10-16 restricted MNQZ26 price-research approval

> **NEWER USER DECISION:** The 21-clean-session release is now a **high-confidence subset for comparison, not a limit on exploratory research access**. See [AXIS2_STAGE1_BROAD_EXPLORATORY_RESEARCH_POLICY_2026-10-16.md](AXIS2_STAGE1_BROAD_EXPLORATORY_RESEARCH_POLICY_2026-10-16.md), which permits appropriately provenance-tagged experiments on all available Stage1 archival data. It does **not** certify unverified PIT data or activate broker execution.


**DECISION: APPROVED FOR SCOPED EXPLORATORY PRICE RESEARCH ONLY.**
**GLOBAL STAGE1 FULL DATA / PIT / STRATEGY APPROVAL: NOT APPROVED.**
**EXTERNAL EXECUTION PERMITTED: FALSE.**

## Why this decision is approved now

The user instructed not to keep a well-substantiated, narrow subset indefinitely blocked over unavailable official LS documentation. Approval is an explicit **research-use policy decision**, not a false claim that the vendor certified its time fields. Stage1 engineering and deterministic historical clean-bar construction are complete enough to begin non-operational *exploratory* feature/model research on the subset below. Evidence limitations must remain visible in the data lineage and model registry.

Separate supporting evidence: [independent clean-span audit](AXIS2_STAGE1_PARALLEL_CLEAN_SPAN_QA_2026-10-16.md); original historical report [Stage1 A/B/C](AXIS2_STAGE1_ABC_FINAL_2026-10-15.md); original actual PC completed tick evidence [Stage1 QA](AXIS2_STAGE1_RESEARCH_QA_DECISION_2026-10-15.md).

## Exactly released price research scope

- Source: user-supplied `CME_Axis2_Stage1_ABC_2026-10-15.zip`, SHA256 `5ab062873111659042cb4c6ce44540b469457756591ab6a31036a78614827329`, actual archived LS DEMO **MNQZ26 single futures contract**, not continuous NQ.
- Dates: 21 fully regular 1,380-minute sessions from **2026-09-15..2026-10-14**, excluding **2026-09-14**, **2026-09-22**, **2026-10-15**, including all their ambiguous/incomplete rows.
- Precisely **28,980 x 1m, 5,796 x 5m, 1,932 x 15m** archived price/volume bars. Every retained session has contiguous correct-granularity timestamps without within-session gaps. All 1m/5m/15m prices have the original OHLCV and strict original chronological split.
- Allow: causal technical indicator feature development, research pipeline unit/integration tests, **exploratory** supervised model training, descriptive analysis and *preliminary* backtesting using these 21 sessions. Use labels in a separate target table, and do not put any `target_*` field in predictive features. Existing EMBARGO split must not be trained on.
- Conditional assumption: `America/Chicago` and minute **close** labels. The prior 1,294 actually returned historical trade ticks spanning three independently completed minutes all matched the close-label candle OHLC range; 459 did not match the start-label candidate. Observed exchange/Korea -840 minute offset matched LS `timediff=-14` on the observation date. This is sufficient for the **limited exploratory classification** here, not provider-signed multi-season DST proof.
- The actual source was historical backfill, **not a historically replayed realtime receipt**. Distinguish market-bar close time from evidence of when a trading program would have received each bar. Do not label the subset PIT-certified or approved for trading.
- The packaged derived features and future-return labels are separate; source `research_approved=False` / `execution_permitted=False` flags are **preserved**. The research-specific approval is recorded in the separate versioned manifest, not by silently turning the original global safety gate on.

## Explicit non-approval (keep fail closed)

1. This release is **not** a full Stage1 PASS, official LS zone/clock/DST attestation, general historical PIT certification, continuous NQ series, or verified roll/seasonal market calendar.
2. **Do not** import historical unverified macro/financial news/election/earnings features. The two BLS archived CPI features exist in the original stage1 release, but this derived artifact deliberately contains **price only** so no new macro/news PIT claim is made.
3. Only 21 sessions are available: no warranted claims of robust ML directional edge, unbiased long-horizon OOS performance, trading profitability, model approval, or G0–G5 strategic passing. The code should mark studies `SCOPED_EXPLORATORY`, not `APPROVED`, and output `INSUFFICIENT_EVIDENCE` when appropriate.
4. **Never enable actual LS contest DEMO or real-account orders**, model promotion, ProgramGarden execution, or broker adapter transport on the basis of this record. Global `research_approved=false`, `execution_permitted=false`, and B+ risk + safety gates remain unchanged.
5. No need to rerun the same 3-minute tick proof absent contrary evidence. Further formal vendor-time checks can be a parallel external task; Stage2 ML engineering should not be halted waiting for one vendor field description.

## Reproducible, independently verified deliverable

The user was furnished **`CME_Axis2_Stage1_Scoped_Research_2026-10-16.zip`**, SHA256 `2532b30aea5a4a50dd8ee581745c7055c2b86b1e4185ed3d69e9f20480917961`, generated from the original source using bundled `build_scoped_research.py`. Archive contains separate 1/5/15-minute price-feature CSV.gz and 1/5/15-minute future-label CSV.gz; a manifest recording all dates, counts, raw and generated SHA256s, and `execution_permitted=false`; plus README/reproduction script. Verified that each feature and target file matches row-by-row and labels are absent from the input feature file. The zipped user dataset is intentionally **not uploaded to GitHub**.

| Granularity | rows | isolated 21 sessions |
|---|---:|---|
| MNQZ26 OHLCV 1m | 28,980 | PASS |
| MNQZ26 OHLCV 5m | 5,796 | PASS |
| MNQZ26 OHLCV 15m | 1,932 | PASS |

## Workflow integration and branch policy

This document is written in branch `stage1-parallel-evidence-20261016-scopeqa` to avoid modifying an ongoing Axis2 Stage2 Work job on `competition-mnq-2026`. **After Work completes**, review its updated HEAD, bring this approval record (and clean span QA document) into its branch if appropriate, and let ML research explicitly opt into this `SCOPED_PRICE_EXPLORATORY_RESEARCH_PERMITTED` data contract. Never reinterpret that optional research contract as global `stage1_approved=True`, `APPROVED` model release, or an order activation switch.

**Summary:** Stage1 data engineering ACCEPTED; MNQZ26 21-clean-session **price-only exploratory research ACCEPTED**; full market/news PIT, production strategy and real DEMO execution **NOT ACCEPTED**.
