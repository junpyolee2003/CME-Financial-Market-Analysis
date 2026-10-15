# 2축 Stage 1 / MNQ 실데이터 품질 판정 — 2026-10-15

## 증거 및 범위

기초 데이터는 **사용자 PC의 ignored SQLite** `data/runtime/competition2026/ls_mnq_history_staging.sqlite3` 안에 있으며, GitHub CI 환경에는 이 54,000개 원본이 없음. 아래 수치는 사용자가 2026-10-15 KST에 실행해 제공한 `python -m services.trading.ls_mnq_time_gate`의 **실제 로컬 JSON 결과**이고, 모의 픽스처 통과 결과와 구별한다.

- 대상 `MNQZ26`, 1분봉 첫 관측 원본 **54,000개**.
- 월물 전환 기준 날짜 2026-09-14 이전 **22,181개**, 이후 **31,819개**.
- 전환 이후 수정 충돌 시각 5개 제외한 **31,814개**가 시간 가설 비교 대상.
- 미국 중부시간 `America/Chicago` **가정하에서** 1분봉 *종료 시각* 가설: 정규 주간 시간표 **31,814/31,814** 패턴 일치, 불일치 0. *시작 시각* 가설: **31,791/31,814** 일치, 불일치 23.
- 봉 라벨 시각 **16:00=23개, 17:00=0개, 17:01=23개**. 데이터 기간 중 local-date 기준 분봉 1,380개인 날짜 **18일**. 이는 시간패턴 증거이지 실제 거래일 캘린더 전 기간의 승인 근거는 아님.
- 원본 OHLCV/틱/거래량 구조 오류 **0**, 격리 수정본 구조 오류 **0**, 충돌 시각 **5**. 미분류 공백 이벤트 **4,828건**은 4,828개의 실제 누락 분봉과 동의어가 아님.
- 제공 메타데이터 `timediff=-14`는 **공식 방향·의미 미검증**.
- 구형 월물 `MNQU26` 3페이지 조회 시도는 `CHART_CONTRACT_MISMATCH`로 안전 중단. 만기 계약 전부 조회 불가가 입증되었다는 의미가 아님.

## 외부 문헌 교차 점검 결과

- CME 공식 MNQ 명세/거래시간은 일반적으로 Sun 17:00–Fri 16:00 CT 및 일일 16:00–17:00 중단과 합치. 이는 *거래소 정규 일정*에 대한 증거이지 LS의 날짜/시간 필드 표준에 대한 인증은 아님.
  - https://www.cmegroup.com/ko/cme-group-futures-exchange/micro-futures.html
  - https://www.cmegroup.com/trading-hours.html
- LS 공식 API 목록은 해외선물 1분봉 `o3103`의 존재를 명시하지만, 현재 공개 상세의 확인 가능 자료로는 IANA 시간대·서머타임 적용·종료/시작 시각 정의를 독립 확정하지 못함.
  - https://openapi.ls-sec.co.kr/apiservice
- 2026-07-29에 수집된 제3자 문서화 참조는 `o3103OutBlock1.time`을 **현지시간**, `timediff`를 **시차**로만 설명함. 이는 `America/Chicago` 및 시차 부호, 분봉 시각의 종료 기준을 입증하지 못하며, 공식 LS 최신 스펙의 대체재로 사용하지 않음.
  - https://github.com/HgFinance/multi_agent/blob/main/docs/06-integrations/ls-openapi/05-overseas-futures/04-906d2d0a.md

## Stage 1 데이터 하위단계 품질 판정

| 판정 대상 | 결정 | 근거/제약 |
| --- | --- | --- |
| 원본 데이터 수집 및 격리 | **PASS / 보존** | 54,000개, 정합성 0건 실패, 5개 수정 이력 격리 |
| 9월 14일 전후 유동성 탐색 | **PASS / 관측치 분석** | 기존 월물의 빈 분봉은 저유동성 가설에 부합; 누락이라고 단정하지 않음 |
| 정규 시간대 패턴 가설 | **PASS / HYPOTHESIS ONLY** | 봉 종료 라벨 모형 31,814/31,814, 봉 시작 모형 23건 불일치 |
| LS 현지 시각의 정확한 IANA zone 및 DST | **UNVERIFIED** | 공식/독립 시점 대조가 필요 |
| `timediff=-14` 해석 | **UNVERIFIED** | 부호·변환 규칙·DST 미확정 |
| 1분봉 완료 시각 및 진행 중 봉 분리 | **UNVERIFIED** | API 스펙 또는 동기화된 틱 대조 필요 |
| 2026년 CME 날짜별 공휴일·조기종료 | **INCOMPLETE** | 정규 템플릿만 적용 |
| 5개 충돌 타임스탬프의 연구 투입 | **EXCLUDED PENDING RESOLUTION** | 최초 관측과 후속 수정값 중 진실값 미선정 |
| 거래가 없는 분의 봉 생성/생략 정책 | **UNVERIFIED** | 미분류 공백 4,828건은 원인 확정되지 않음 |
| **UTC 1분봉/5분봉/15분봉 생성·백테스트 연구 입력 승인** | **NOT APPROVED** | 시간 기준을 독립적으로 증명하기 전 변환 금지 |
| **실행 활성화** | **NOT PERMITTED** | 별도 대회 계좌 권한·위험관리·일정·명시적 사용자 승인 필요 |

## 의사결정 및 이후 작업 분리

**이 데이터 품질 판정 보고서는 지금 기록 완료한다.** 불명확한 부분을 PASS 처리하거나 추가 100페이지씩 조회하며 작업을 무기한 연장하지 않는다. 원본 54,000개를 유지하며 `research_ready=false`, `execution_permitted=false`, `utc_bars_emitted=0`를 보존한다.

데이터 실거래·모델 학습 적격성 승인과 전체 개발 수행은 별도임:

1. **일반 채팅의 다음 밑작업:** 기존 1축 매크로·NQ 데이터 전체의 출처·역사·발표시각·빈티지·계약/시간정렬 및 AI 학습 적격성 확인용 소스 매트릭스와 Work 완료 기준 정리.
2. **Work의 큰 개발:** 데이터 통합 스키마·PIT 조인·품질 검사, A/B/C/D 특징 조합, 단순 기준전략 대비 비용 반영 OOS/워크포워드 연구, 기존 FakeBroker·대시보드·ProgramGarden 이식용 파이프라인 확장. 외부 증명이 없는 동안 실데이터 연구 성과를 주장하지 말고 검증 가능한 합성/명세 테스트만 진행.
3. **외부 독립 확인 병행:** LS `o3103`의 `date/time`, `timediff`, 봉 시작/종료 정책 문의 및 대조, CME 휴일 캘린더. 확인 전 `NOT_APPROVED` 유지. ProgramGarden 주문/계좌 연결 검증은 별도 실행 승인 게이트다.

원본 연구 브랜치 `NASDAQ100`와 팀원 동결 자료 변경 금지; 대회 개막 전 어떤 LS DEMO 주문도 금지; 이후에도 사용자 명시적 승인 전에는 금지.


## Immediate closure work — assigned 2026-10-15; decision checkpoint 2026-10-16

The unresolved clock/calendar/data-release items **must be dealt with before
promoting staged MNQ records to real-price training or backtests**. They are
not deferred to the final ProgramGarden handoff.

1. **2026-10-15 (now): official source inspection.** CME's official
   `trading-hours.html` lists a 2026 Labor Day special Globex schedule,
   while product specs specify the regular Chicago daily maintenance.
   Cross-check date-specific product-level holiday exceptions, notably
   Sept 7: the PC staging contains a 12:00 to 17:01 label gap. Treat this
   as a *candidate special-hours match* until source/product and LS label
   basis agree. Regular trading hours cannot be used for all dates.
2. **2026-10-15 to 16: provider-specific time evidence.** Public
   `https://openapi.ls-sec.co.kr/apiservice` lists o3103 but its
   detail currently shows "업스트림 연결 실패", directing users to
   LS DevCenter for detailed TR definitions. Obtain the documented
   timezone, DST offset sign/meaning for `timediff`, minute candle
   label open/close rule and whether zero-trade minutes emit bars.
   When provider docs are incomplete, compare a small **read-only**
   `o3116` historical tick response against `o3103` for the same
   verified MNQ contract and *completed* minute. Redact API keys,
   tokens, account identifiers and full trade payloads; do not query
   orders or copy private secrets into GitHub.
3. **2026-10-16 release decision:** produce an updated checklist with
   pass/fail/dependency and the exact authorized date range. Exclude
   known conflicting bars (five), thin-contract windows and ambiguous
   bar periods. Only release UTC training features for independently
   verified, as-of-correct intervals. If the broker clarification
   cannot be obtained by the checkpoint, retain `NOT_APPROVED` and
   document it as an external dependency, not a manufactured PASS.

Work may concurrently implement safe fixtures, PIT join schemas,
tests and dashboards. Real MNQ historical training/evaluation using
unverified timestamp conversion remains gated. Account access and
trading activation remain separately prohibited without consent.


## 2026-10-15 rapid closeout — one PC run only (read-only)

**Urgent user request:** complete all technically possible Stage-1 calendar,
clock observation, and research-release evaluation today; avoid repeating
100-page crawls or splitting this into multiple screenshot back-and-forths.

Implemented `services/trading/ls_mnq_final_gate.py` plus
`tests/trading/test_ls_mnq_final_gate.py`:

- Fully offline, read-only scan of the *existing* ignored 54k local staging.
  Regular CME Central Time session close-minute template is evaluated
  **conditionally**, plus **2026-09-07 (Labor Day) 12:00-17:00 CT
  equity-index trading halt**. 12:00 is the *last completed candle
  label*, 17:01 is the *first completed candle after the 17:00 restart*,
  if provider bars are Chicago close-labeled. The predicted no-trade
  labels in that 12:00→17:01 interval number **300**; do not call
  those 300 missing prices.
- Counts for out-of-schedule observed candle labels, interrupted vs
  in-session minute gaps, as-of-roll candidate absent-trade-minute
  differences. Missing a 1-minute bar is **not** proof a trade occurred
  and was lost; no synthetic flat candles are filled.
- **Optional single bounded DEMO market-only cross-check**:
  same credentials and OAuth as existing data collector; one `o3103`
  request (five recent bars) plus one `o3105` quote observation,
  conservatively paced at 1.1 seconds. Only `/overseas-futureoption/chart`
  and `/overseas-futureoption/market-data` quote URL used as in existing
  `ls_mnq_quote_probe.py`; NO account/order/cancel endpoints. No
  tokens, account numbers, raw broker response bodies or quotes printed.
  A current-market age under a hypothesized CT/KST zone helps **compare
  clocks** but does NOT independently prove LS `o3103` open/close
  labeling or `timediff` semantics.
- Prints exactly one sanitized JSON summary; no DB writes, no UTC
  training export, no automatic release approval. Even if the reference
  comparisons line up, `research_ready=false` and
  `execution_permitted=false` until LS independent field semantics
  become conclusive.

PC Windows PowerShell one-run:
```powershell
git fetch origin competition-mnq-2026
git merge --ff-only FETCH_HEAD
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_final_gate --probe-demo-clock
```

The last flag requires only the existing **LS_DEMO** read credentials,
not a competition account. If an external API is blocked, the
program retains a full offline calendar/data verdict and reports
`broker_clock_probe.status=STOPPED_SAFELY`. To avoid even DEMO
market-data requests, omit `--probe-demo-clock`.

Primary references:
- CME 2026 official holiday product schedule:
  https://www.cmegroup.com/trading-hours.html
- Corroborating published, product-specific 2026 Labor Day futures
  equity schedule: https://www.ironbeam.com/labor-day-trading-schedule-2026/
- Official LS o3103/o3105 TR inventory:
  https://openapi.ls-sec.co.kr/apiservice

**Closure policy:** complete the engineering + honest Stage-1 QA
decision today. A data release is not automatically granted by a
successful QA execution. If the independent LS bar-clock convention
cannot be demonstrated, the actual training dataset gate remains
`NOT_APPROVED`; proceed to Work on **schema and test fixtures only**,
while requesting LS DevCenter definition of `time`, `timediff`,
DST and bar open/close semantics. No unverified conversion in
true-price ML or automated demo execution.


## Correction — single clock/quote audit is NOT sufficient; tick test added

User explicitly requests **full closure**, not a renamed/recorded
`NOT_APPROVED`. The original `--probe-demo-clock` alone uses o3105
quote observation and could NOT independently establish o3103 candle
time labels, `timediff` definition, or absence-of-trades candle policy.

2026-10-15 corrective work added
`services/trading/ls_mnq_tick_crosscheck.py` and isolated fixtures:
- DEMO OAuth + one o3103 1-minute chart request (40 bars) + one o3116
  historical trade tick page (requested 1,000 recent ticks), 1.1-sec
  pacing, strictly market-data endpoints only.
- The o3116 request input `o3116InBlock` has `gubun, shcode,
  readcnt, cts_seq`. Response `o3116OutBlock1` has
  `ovsdate, ovstime, price, cvolume, volume`, per a 2026-07-29
  archive of LS published field catalogue, **not** direct present-day
  LS confirmation:
  https://github.com/HgFinance/multi_agent/blob/main/docs/06-integrations/ls-openapi/05-overseas-futures/01-d61d4f85.md
- `gubun="0"` is a tentative legacy default. If LS rejects this,
  **do not brute-force** alternate values. Instead verify the enum in
  LS DevCenter and retry only with the documented value.
- Compare returned tick prices to OHLC high-low of candidate
  `START` minute and candidate `CLOSE` minute. Log **counts only**,
  never raw ticks, prices, token or account data. Identical adjacent
  ranges / short incomplete tick windows may be inconclusive.
- Successful price-range alignment supports a labeling hypothesis;
  it does not independently verify LS `o3103` time-zone/IANA
  mapping, timestamp direction, `timediff`, DST, or full-session
  all-tick reconstruction.
- The 54,000 original bar staging stays unmodified; unknowns block
  training and order activation.

**Updated ONE PC run (replaces earlier command):**
```powershell
git fetch origin competition-mnq-2026
git merge --ff-only FETCH_HEAD
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_final_gate --probe-demo-clock --probe-ticks
```

Closeout criteria **not reduced**: verify the LS timestamp
semantics via provider document/independent tick evidence; validate
product-specific CME hours and distinguish known closed-market
minutes from unexplained absent-trade minutes; then approve ONLY
clean complete post-roll spans for whose UTC bar-close time and
available historical point-in-time conditions have been documented.
If the LS vendor documentation/entitlement or sufficient tick
history are not available, data remains NOT_APPROVED by explicit
unmet conditions — this is an actual external dependency, **not
a claim that the user-requested full resolution has occurred**.

## 2026-10-15 — Actual blocker root-cause remediation, not early Stage 1 closure

User specifically requires the three Stage-1 dependencies be **solved**, not
merely documented or bypassed. The actual `ls_mnq_final_gate` PC output
provides:

- Real 54,000 local bars preserve zero OHLCV structural failures and five
  quarantined revision timestamps.
- **0 labels** outside the Chicago-close / regular hours + Sep 7 Labor Day
  hypothesis; **41** closed-hour gaps, **5** mixed closed/open gaps,
  **4,822** fully open-hour gap events.
- **9,500 possible tradable minutes without a returned 1m bar**, consisting
  of **9,498 before** customary 2026-09-14 roll and **2 after** (on Sep 22
  between 09:22–09:24 and 09:32–09:34 local). These are *candidate absent
  observations*, not confirmed missing trades.
- Labor Day observed 12:00 last bar and 17:01 first bar, **no bars from
  12:01–17:00** CT under the working close-label hypothesis, matching CME.
- LS `o3103` `timediff=-14`; `o3105` Chicago and Korea clocks had near
  zero apparent lag when interpreted as CT/CDT and KST, respectively.
  Compute the **provider-local minus Korea offset from the paired fields**
  to independently test its observed -14h sign, but do not equate a single
  date with a fully verified IANA zone or all DST transitions.
- First one-page 100-tick `o3116` high-low overlap was ambiguous:
  **91** tick prices compatible with BOTH candle label hypotheses,
  **6** compatible with START only, **0** CLOSE only, **3** with
  neither. The incomplete, most-recent bar may be included (a chart label
  was about 0.86m ahead of the wall clock), and the tape was only 100
  ticks, so it cannot certify either label convention. Earlier claimed
  close-label certainty **and** simplistic start-label conversion are
  both rejected.

**New targeted repair:** `services/trading/ls_mnq_strict_validation.py`
is a one-run, no-write, DEMO-only reconciliation of (1) 54k local
calendar classification; (2) o3105 *paired quote local/KST* timestamp
offset and its agreement with `timediff`; and (3) up to 20
rate-limited o3116 tick continuation pages (max 30, bounded),
compared to 180 recent o3103 bars. Only trade ticks at least **3m
older** than the latest observed trade time and not stamped at :00
seconds contribute to the disambiguation. At least three distinct
completed minute windows and 30 eligible ticks are needed before
even issuing a *supporting* verdict. Chart/quote/tick data remain in
volatile memory; output reports counts only, no prices, tokens,
credentials or individual trades.

Run after merging latest branch (the previous `ls_mnq_final_gate`
command is insufficient for final clock verification):

```powershell
git fetch origin competition-mnq-2026
git merge --ff-only FETCH_HEAD
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_strict_validation --tick-pages 20
```

**Mandatory final decision:** combine this new *actual PC* evidence with
the official LS provider schema and minute trade-time semantics. If
reproducible completed-tick evidence contradicts the CT-close boundary
evidence, diagnose broker bar reclassification or stale chart/revision
behavior rather than guessing. CME exchange calendars must be tested
over the full **approved target span**, separating the 2026-09-07
Labor Day special halt and the two Sep 22 unexplained minutes. Scope
candidate research spans to clean post-roll periods; for every gap
whose no-trade status is not established, forbid synthesizing
1-minute zero-volume price bars; only a *reviewed, documented*
algorithm may exclude/partition unusable samples.

No real MNQ model-training approval or permission to send even DEMO
orders is granted by passing a proxy or synthetic test. Stage1 gate
remains blocked pending actual evidence; DO NOT pivot to Work/model
training before user sees and accepts the final verified QA decision.


## 2026-10-15 user's actual 20-page completed-tick evidence and bounded fix

The user's Windows PC returned `STAGE1_AUDIT_COMPLETED_RESEARCH_RELEASE_BLOCKED`
after direct LS DEMO read-only checks:

- `o3105` paired quote trade/receive clocks:
  `exchange_minus_korea_minutes=-840`,
  `same_instant_lag_seconds_if_chicago_and_seoul=0.0`,
  and chart `timediff=-14` matches provider exchange-minus-Korea
  clock difference **at the observed instant**. This is a verified
  offset for the observation, not a vendor statement naming an IANA zone
  or proof of behavior after US DST transition.
- The latest `o3103` chart label is exactly one minute ahead of
  the minute containing the LS-reported latest `o3105` trade
  (`trade_second_in_minute=54`). Together with 23 local 16:00
  last-candle and 23 local 17:01 first-candle samples, this strongly
  favors `BAR_CLOSE` labels, but not independently certified yet.
- `o3116` accepted `gubun=0` and 20 read-only pages: exactly
  2,000 ticks. After excluding 1,942 recent/boundary ticks,
  **58** older ticks remained, **all from a single completed minute**.
  Of these, 53 supported `BAR_CLOSE` but not `BAR_START`,
  five supported both, zero supported start only and zero neither.
  This is 1 independent *minute window*, not 58 independent minute
  confirmations; the existing cross-minute gate correctly returns
  `INSUFFICIENT_OLDER_COMPLETED_MINUTES`.
- Existing 54k offline calendar remains: no returned bars outside
  assumed Chicago+Labor Day session template; 9,498 candidate absent
  tradable minutes pre-roll and **two** after-roll on 2026-09-22.
  Out-of-session gap minutes, including the 300m Labor Day halt,
  are not mislabeled as missing trade data.
- Existing original/revision OHLCV integrity remains intact; five
  conflict timestamps excluded. `research_ready=false` remains
  correct pending multi-minute independent evidence and a documented
  **restricted clean-span** dataset release decision.

**Implemented targeted, automatic early-stop improvement** to the
read-only `ls_mnq_strict_validation` probe: allow at most 80 bounded
o3116 pages (default 60), stop early once independent evidence spans
at least **three completed minutes** and at least **two distinct
minute windows** have start/close-discriminating range mismatches.
Count minute-level outcomes separately from highly correlated trade
ticks to avoid false confidence.

The one next PC command (not repeated broad history crawling):

```powershell
git fetch origin competition-mnq-2026
git merge --ff-only FETCH_HEAD
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_strict_validation --tick-pages 60
```

This can take approximately 1 minute at the 1.1-second-per-request
rate limit; stops early when the minute-level comparison becomes
informative. Does NOT call account/order endpoints, modify staging,
or export a training dataset. If this test produces at least three
independent completed minute confirmations, perform a final scoped
training-data QA decision with strict exclusion of 2026-09-22 missing
minutes, thin early contract periods, unsettled recent bars, and all
revision-conflicted timestamps. User confirmation required before
approval or Work handoff.


## Actual PC result — 60-page maximum, early-stop at 31 pages (2026-10-15)

This is **real LS DEMO user-PC evidence**, not GitHub fixture CI.

- 31 o3116 tick pages, 3,100 ticks received; 1,806 recent/boundary ticks excluded; **1,294 eligible ticks spanning three distinct older completed minutes**.
- **BAR_CLOSE**: 1,294/1,294 tick prices within matched candle high-low; no mismatches. **BAR_START**: 835 matches, **459 mismatches**. In all three distinct minutes, BAR_START has at least one price mismatch and BAR_CLOSE has zero.
- Actual return: `CLOSE_LABEL_SUPPORTED_BY_COMPLETED_TICKS_NOT_CERTIFIED`; the three-minute repeated result resolves the earlier single-minute/unfinished-candle conflict **in favor of close labels**, but is not a signed LS timestamp specification or full period-DST proof.
- o3105 same-instant exchange-vs-Korea quote fields: -840 minutes, exactly in line with `o3103.timediff=-14`; under America/Chicago versus Asia/Seoul the two timestamps align at 0-second lag **on this observed date**.
- Current chart label one minute ahead of the o3105 last-trade minute (trade second 05); supports close-labeled *forming* candle as well.
- Calendar comparison: 54,000 staged originals, no candle labels outside the Chicago close-label plus documented Sep 7 Labor Day special-hours pattern; two post-roll unobserved tradable minutes on Sep 22, unverified no-trade or provider omission; 5 quarantined conflicting candle times.
- `research_ready=false`, `execution_permitted=false` correctly still apply to the *unfiltered full staging* and any final training dataset. No staging modification or training export was performed.

**Next concrete release decision:** perform a **targeted, non-synthetic, clean-span exclusion/eligibility test** on the already staged data, excluding conflicts and unverified Sept 22 minute gaps without silently claiming missing-volume truth; independently reconcile any remaining CME holiday exceptions in intended release dates, define DST handling before extrapolating post-November. No more repeated minute-label tick probing is warranted absent contradictory data. Do NOT conflate the `BAR_CLOSE` three-minute evidence with whole-dataset authorization.
