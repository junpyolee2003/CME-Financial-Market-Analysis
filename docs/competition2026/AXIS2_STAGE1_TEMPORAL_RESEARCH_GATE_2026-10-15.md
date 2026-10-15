# Axis 2 / Stage 1 — MNQ provider-clock evidence and research release (2026-10-15)

## Scope and actual evidence

This gate follows the 54,000-bar MNQZ26 read-only LS DEMO o3103
collection and the user's 3-page MNQU26 attempt. No account/order endpoints.
The 54,000 records are in the user's **ignored local SQLite staging**, NOT
in GitHub/Actions. GitHub tests use synthetic fixture databases.

Confirmed from user PC output:
- Contract `MNQZ26`, 54,000 immutable first-seen one-minute bar observations,
  unverified local range 2026-08-11 21:01 to 2026-10-15 01:20.
- 0 structurally invalid original OHLCV observations; 0 structurally
  invalid revision variants. Five conflicted timestamps remain quarantined.
- Observed after customary Sep 14 roll: 31,819 bars, vs 22,181 before.
  Short same-local-date gaps 2–30 minutes fall from 4,800 to 2.
- Provider metadata `timediff=-14`. Its precise direction/definition is **unknown**.
- Expired Sep contract `MNQU26` returned `STOPPED_SAFELY:
  CHART_CONTRACT_MISMATCH`. This does not prove a provider
  historical-symbol restriction; the returned symbol is unknown.

CME authoritative **regular schedule** (source:
https://www.cmegroup.com/markets/equities/nasdaq/micro-e-mini-nasdaq-100.html):
Globex MNQ operates Sun 17:00–Fri 16:00 in Chicago/Central Time with
a daily 16:00–17:00 maintenance gap, subject to product/date-specific
holiday variations. Exchange reference:
https://www.cmegroup.com/trading-hours.html lists US Labor Day on Sep 7, 2026.
Neither regular-hours pattern nor the hourly numerical `timediff` demonstrates
that *LS* `o3103` labels bars in the same IANA zone.
Official LS catalog https://openapi.ls-sec.co.kr/apiservice
lists o3103, but its public detail was unavailable during external review.
A third-party o3103 field catalog describes `time` only as "현지시간"
and `timediff` as "시차" without establishing direction,
IANA zone, candle-open/close semantics, or DST behavior.

## Current Step 6 — independent time + session verification

New `services/trading/ls_mnq_time_gate.py` is **read-only** and
credential-free. It evaluates two mutually competing interpretations
against an assumed, regular Chicago weekday template:
- `BAR_CLOSE_LABEL`: timestamp T represents the end of [T−1min,T).
- `BAR_START_LABEL`: timestamp T represents the start of [T,T+1min).

The 16:00 CT daily last-bar and 17:01 first-bar patterns are more
compatible with a *close-label* convention, but this is **a score,
not an independent verification**. No training CSV, UTC bars, or
session IDs are generated. Holiday and venue exceptions remain unknown,
and the historical date range never crosses the November US DST switch.

The audit emits benign aggregate diagnostic counts and a **fail-closed**
research release decision. The model cannot self-declare that the
exchange local clock, bar-close basis or release-time joins were verified.

Run from project root (neither command calls LS or places any order):

```powershell
git fetch origin competition-mnq-2026
git merge --ff-only FETCH_HEAD
.\.venv\Scripts\python.exe -m pytest -q tests/trading/test_ls_mnq_time_gate.py
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_time_gate
```

## Current Step 7 — research dataset release

**PENDING / NOT APPROVED**; explicit checks and blockers:

| Gate | Current outcome |
| --- | --- |
| 54k raw MNQZ26 observations staged | PASS (local user report) |
| OHLCV / tick / volume first-seen structural checks | PASS (local user report) |
| Revising bar versions isolated (five) | PASS for quarantine only; remain unresolved |
| MNQZ26 liquidity profile around quarterly roll | PASS as provisional observation |
| Provider `date/time` IANA timezone | UNVERIFIED |
| Provider `timediff=-14` semantics | UNVERIFIED |
| Exact bar-open vs bar-close timestamp convention | UNVERIFIED |
| Full CME 2026 event/day-specific hours and DST | UNVERIFIED |
| Historical minute omissions vs no-trade/zero-volume behavior | UNVERIFIED |
| Point-in-time macro release join and contract roll | NOT YET TESTED |
| Research training/5m & 15m aggregate export | BLOCKED |
| Demo/live orders | PROHIBITED; no enablement |

Minimum **independent evidence** still needed to close this stage:

1. LS's specific o3103 field guide/support confirmation of the **IANA zone
   or well-defined UTC offset/DST treatment** for `date/time`, and the
   exact meaning/sign of `timediff`.
2. Broker documentation or independent tick/minute comparison proving
   whether the timestamp indicates the minute **opening or closing**;
   current minute vs completed minute must be distinguished.
3. Verified CME MNQ product/date-specific holiday schedule for the
   intended history/trading dates, including Sep 7, 2026,
   early closes and later DST-transition rules.
4. Explicit treatment of the five amended candles and missing-trade
   minutes, plus enough strictly after-roll data to construct
   temporally reproducible, contamination-free walk-forward splits.

The above are prerequisites to certify historical UTC *bar close*
timestamps. **Do not guess, fill gaps, label a tentative clock score
as proof, or promote raw staging into `DatasetIdentity` /
`BarArchive` / strategy backtesting.** The Stage 1 implementation
can be completed technically even while the data approval remains
`NOT_APPROVED`, allowing separate non-executing engineering work,
but execution authorization NEVER follows from this report.

Guard outputs are always `research_ready=false`,
`execution_permitted=false`, `utc_bars_emitted=0` and
`training_dataset_exported=false` until independently verified
evidence is implemented, reviewed and tested.
