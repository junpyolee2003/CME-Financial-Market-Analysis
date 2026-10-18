# Work15 live input acceptance gate — 2026-10-19

## Evidence observed
- LS DEMO OVC subscription succeeded with 8-character tr_key, trades observed.
- o3103 1-minute REST chart returned values; two closed research-hypothesis bars were unchanged on a 15-second read/re-read.
- 15 recent OVC vs o3103 OHLCV candidates had zero exact five-field matches. Shift=0 had the smallest closing/volume deviation among shifts -2..+2.
- On five minute candidates with an established cumulative baseline, sum(trdq)==last(totq)-pre-minute(totq).
- ProgramGarden HTTP workflow is configured; full end-to-end inference and journal automation not attested.

## Required before any production-like Work15 bar admission
1. **Provider clock attestation:** official and testable confirmation of o3103 `date/time` timezone and START-vs-END bar semantics (including Chicago DST) and relationship to OVC `kordate/kortm`.
2. **Contract/roll verification:** confirm MNQZ26 identity, active contract selection and explicit expiry/roll schedule with primary venue/broker evidence; do not infer simply from ticker pattern.
3. **Chart finality:** exclude in-progress bar; preserve first receipt/revision lineage and enforce contemporaneous re-read stability.
4. **Causality/coverage:** complete contiguous verified minute bars, prior 20-day context and required PIT macro/news as demanded by selected Work15 case.
5. **API integration:** a separate test must show only certified observations can be POSTed to /v1/observations, with idempotent journal and restart recovery; never flip gates based solely on passing offline tests.
6. **Risk and permissions:** approved_strategies=0 and execution_permitted=false until independent evaluation and user's explicit order authorization.

## Official API documentation observation
LS o3103 response identifies `o3103OutBlock1.time` as '현지시간' (local time) and `o3103OutBlock.timediff` as '시차'. Documentation does not, on its face, attest START/END or confirm official clock policy. See https://openapi.ls-sec.co.kr/apiservice and TR o3103.

## Decision
Work15 REST stability and BarObservation shape converter remain research-only.
**DO NOT AUTO-SUBMIT; DO NOT PLACE DEMO OR REAL ORDERS.**
This is not a model-performance or strategy approval.
