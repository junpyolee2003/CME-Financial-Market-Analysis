# Work11 — A/B/C × P/F/D research implementation contract (2026-10-18)

Status: implementation planning; NOT trained, NOT benchmarked, NOT approved. Parent Work10 commit 1071f8bf5bbcd2b33479875764c8b03627403de3. Work10 code, frozen Forward, Draft PR #4, Gold database and Telegram sessions are immutable inputs.

## Strategies
- A: 5/15-minute price action and short-horizon targets. 1-minute bars for executable fills and stop/target ordering.
- B: strictly completed daily bars for regime, trend and 1–5 / 5–20 session forecasts; 5/15-minute entry and intraday execution; daily ATR/range risk.
- C: causal ensemble of A and B based on prior-regime reliability; no training from held-out performance.
- P: price only. F: fixed news influence tuned on validation only. D: news relevance and influence dynamically gated by as-of novelty, release importance and regime. News cannot independently open a position. Missing news MUST be distinguished from verified no-news coverage and always falls back to P.
- Compare all 9 A/B/C × P/F/D, including Work10 baseline, under common tradable price coverage and cost/risk rules. Keep models versioned and unapproved.

## Time and integrity
- Never join articles to prices using future knowledge. Track Telegram publication time, receipt/availability when known, channel, message ID and provenance. Historical Telegram timestamp alone does not establish real-time receipt latency.
- News coverage manifests MUST have per-channel start/end dates and gaps. Missing FinancialJuice early data is NOT negative news.
- Futures timezones, rolls, missing one-minute intervals, commissions, slippage, exchange sessions and stop-first intrabar ambiguity are blockers to credible performance.
- Price-only development can proceed during news acquisition, but final F/D comparison awaits a frozen, audited matched dataset.
- Prior 2025 price-only evaluation was already seen and MUST NOT be treated as pristine untouched selection data.

## Ingestion observation on 2026-10-18
- User's terminal: WalterBloomberg 21,618 messages (2023-04-14 through 2025-12-31); FinancialJuice 53,084 messages; latest printed oldest date 2025-03-05T21:48:02+00:00.
- Collector reported `status=reached_2022_boundary` with `added=0`. This is inconsistent with the reported March 2025 oldest timestamp and does NOT prove 2022 was collected.
- Before resuming, inspect FinancialJuice JSONL dates/IDs and auto-run script boundary logic, specifically whether a malformed/out-of-range date or erroneous tail/iteration condition triggered stopping. Never truncate existing JSONL or silently fabricate coverage.
