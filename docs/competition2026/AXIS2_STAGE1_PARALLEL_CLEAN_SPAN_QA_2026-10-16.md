# Axis 2 Stage 1 — Parallel clean-span evidence audit (2026-10-16 KST)

**DECISION: CONDITIONAL_CLEAN_SPAN_IDENTIFIED / RESEARCH_APPROVAL_BLOCKED / EXECUTION_PERMITTED_FALSE.**

This document was independently prepared while another Work job was implementing Axis 2 Stage 2 ML on `competition-mnq-2026`. **Stored on isolated branch `stage1-parallel-evidence-20261016-scopeqa` to avoid conflicting writes**. It does not change the source data, approval gate, executable code, or active Work branch. Do not confuse candidate dataset QA with LS/vendor certification or model profitability.

## Inputs, independently accessed and checked

- Original delivered library ZIP `CME_Axis2_Stage1_ABC_2026-10-15.zip`, SHA256 `5ab062873111659042cb4c6ce44540b469457756591ab6a31036a78614827329`, matching the previous Stage1 GitHub report.
- Original library SQLite `ls_mnq_history_staging(2).sqlite3`, SHA256 `ce2abc14dc4abb96b4ed2563f7b4f9973707bdb309757f1da8ad13683287193f`, matching the ZIP `release/mnq_quality.json` first-seen archive SHA.
- Read the compressed `mnq_axis1_1m/5m/15m.csv.gz`, `mnq_sessions.csv`, `mnq_continuity_boundaries.csv`, `stage1_decision.json` directly; did not modify any original.
- Source context: `AXIS2_STAGE1_ABC_FINAL_2026-10-15.md` and `AXIS2_STAGE1_RESEARCH_QA_DECISION_2026-10-15.md`.

## Conservative clean-session candidate (NOT a final dataset approval)

Predefined, outcome-independent inclusion: regular template `observed_bars == 1380` and `complete_under_regular_template == True`, exact intra-session consecutive timestamps at 1/5/15m for every retained frame, with no gap bridging. **21 of 24 sessions** match these conditions.

| Data | Original conditional dataset rows | Clean-session candidates | Excluded rows | Within-session timing |
| --- | ---: | ---: | ---: | --- |
| MNQZ26 1m | 31,809 | **28,980** | 2,829 | exact 1-minute steps |
| MNQZ26 5m | 6,356 | **5,796** | 560 | exact 5-minute steps |
| MNQZ26 15m | 2,116 | **1,932** | 184 | exact 15-minute steps |

Clean regular-session runs:
- 2026-09-15 through 2026-09-21: **5 trading sessions, 6,900 one-minute bars**.
- 2026-09-23 through 2026-10-14: **16 trading sessions, 22,080 one-minute bars**.

Conservatively excluded **2026-09-14** (partial), **2026-09-22** (two open-time missing raw minutes plus excluded/conflicting observations), **2026-10-15** (partial, quarantines, latest incomplete bar). Gaps caused by weekends/regular maintenance do not mean missing-trade prices; these runs count trading sessions, not continuous calendar hours.

Existing 1m partition masks within selected rows: train 19,320, EMBARGO 30, validation 5,505, test 4,125. Historical official CPI `available_at_utc > decision_time_utc` violations in the retained source rows were **0** for two available features, but this does **not** prove historical market-feed receipt or news archive completeness. All candidate rows retain `research_approved=false`, `execution_permitted=false`.

## Provider clock: Strong independent observational support, NOT formal certification

Prior dated user-PC evidence, **not a new API probe in this audit**: read-only o3116 tick comparison retrieved 3,100 ticks, of which 1,294 eligible completed ticks spanned 3 independent past minute windows. **BAR_CLOSE** OHLC agreement 1,294/1,294, **BAR_START** OHLC mismatch 459/1,294, with a mismatch in each minute. o3105 exchange/Korea observed offset was -840 minutes and o3103 `timediff=-14` agreed **on that date**. Do not repeat that probing without contradictory evidence. Vendor's IANA timezone, daylight-saving shift across seasons, minute-label contract, and incomplete-bar/no-trade policy still need official or broader independent confirmation.

Independent public sources:
- CME MNQ regular hours and official holiday chart: https://www.cmegroup.com/trading-hours.html
- 2026-09-07 equity-index futures close 12:00 CT and reopen 17:00 CT, independently corroborated: https://www.ironbeam.com/labor-day-trading-schedule-2026/
- Official LS TR catalog shows `o3103` and `o3116`, but detailed public TR fields currently fail to load; DevCenter/support confirmation needed: https://openapi.ls-sec.co.kr/apiservice

## Unresolved PASS conditions (NO gate bypass)

1. **Provider time definition:** documented LS o3103 `date/time` exact IANA zone/DST, close-label/formation semantics, `timediff` definition/sign, and zero-trade minute policy; preferably official provider confirmation. Existing three-minute tick check is strong support but not a multi-season certification.
2. **Calendar:** CME product/date-specific exceptional schedule check over intended 2026-09-15..10-14 research interval; no assumption that regular full-session match certifies all exceptional sessions.
3. **Data lineage:** live market-feed receipt/revisions are not reconstructible from the historical chart alone; separated market backfill vs genuine historical PIT availability is mandatory. Missing/adjusted/rolling contracts cannot be silently filled or reclassified.
4. **Research scope:** MNQZ26 post-roll *single contract* is NOT certified NQ continuous; 21 sessions / two official CPI features cannot establish a stable trading strategy, OOS edge or news ML usefulness. Larger independent data and proper purged Walk-forward still needed.
5. **Governance:** approve only a clearly signed, versioned and restricted dataset scope after external/time evidence is sufficient, **not** the original full staging. No model/order permission follows.

## Safe parallel next actions

- Request LS field meaning through official DevCenter/customer inquiry; never share API keys, tokens or private account data.
- While ML Work edits `competition-mnq-2026`, keep independent Stage1 QA and source reports on this separate branch. No edits to its files or active Work branch.
- Once Work finishes, inspect its latest HEAD and cherry-pick/merge this *documentation only* after review; if source verification remains missing, keep `research_approved=false`.
- Continue validated feature schema, archived PIT data, NQ continuous contract evidence and fixed-holdout preparation while broker-account operations remain disabled.

**No external broker calls or orders; no Stage1 PASS, ML strategy promotion or actual DEMO execution.**
