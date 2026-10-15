# 2축 / 1단계 — LS DEMO MNQ 실제 1분봉 수집·축적 (2026-10-15)

## 2026-10-15 실제 PC 수집 검증 (사용자 출력)

- `MNQZ26` 실제 DEMO `o3103` 1분봉 3페이지 → 540개 수집 성공.
- 25페이지 1차 → 신규 3,960개, 누적 4,500개, 중복 539개,
  1개 수정값 격리.
- 25페이지 2차 → 신규 2개, 누적 **4,502개**, 중복 4,496개.
  수정된 현지 시각 2개: **2026-10-15 00:10(저가/종가/거래량),
  00:49(고가/저가/종가/거래량)**.
- 조회 범위(현지시간 기준): **2026-10-11 18:50 ~ 2026-10-15 00:51**.
  실제 시간대/봉 종료 기준은 아직 미검증.
- 두 번 모두 `stop_reason=PAGE_LIMIT_REACHED`이므로 **LS 제공 데이터의
  가장 오래된 날짜가 발견된 것이 아님**. 반복 시점에 최근 봉이 이동하여
  누적 바 수가 4,502로 증가한 것은 예상 가능한 동작.
- 데이터 수집은 성공했지만 연구 승인되지 않음. 전체 1축 데이터와
  매크로/뉴스 시각별 결합 및 Walk-forward 검증은 별도 작업.

## 개발 상태

읽기 전용 LS DEMO `o3103` 수집기를 `services/trading/ls_mnq_history.py`로 추가했다.
기존 `o3103` 단건 조회에서 시작해 `cts_date` / `cts_time` 페이지 커서,
응답 헤더 `tr_cont` / `tr_cont_key`, 초당 1회 제한을 고려한 **최대 100페이지
상한** 및 보수적 1.1초 간격으로 수집한다. 최초 실행은 **3페이지 × 요청 180건
상한**으로 범위를 확인한다. 페이지 수 × 요청 건수가 실제 확보 건수를 보장하지
않으며, 공식 과거 제공 한도를 알기 전에는 '과거 전체 수집'으로 표시하지 않는다.

이 수집기는 계좌·주문·취소·정정·포지션 TR에 접근하지 않는다. **반드시
`LS_DEMO_APP_KEY` / `LS_DEMO_APP_SECRET`만 사용**한다. 실제 키, 토큰,
계좌번호, 응답 원문은 GitHub/CLI 출력에 저장하지 않는다.

## Windows 실행 — 기존 프로젝트 PowerShell, 대시보드는 그대로 유지

```powershell
git fetch origin
git pull --ff-only origin competition-mnq-2026
.\.venv\Scripts\python.exe -m pytest tests/trading/test_ls_mnq_history.py -q
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_history --max-pages 3
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_history --inspect-only
```

실제 첫 540봉 조회 후 동일 봉 충돌이 확인됐으므로 **수정된 커밋을
pull한 뒤** 다음 명령으로 25페이지 연속조회와 별도 충돌 이력을 검증한다.

```powershell
git pull --ff-only origin competition-mnq-2026
.\.venv\Scripts\python.exe -m pytest tests/trading/test_ls_mnq_history.py -q
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_history --max-pages 25
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_history --inspect-only
```

실제 25페이지 조회까지 성공했으므로, 최신 버전에서는 **100페이지를
최대 상한**으로 확장했다. 1초 1건보다 느린 1.1초 간격으로 호출하며,
조건에 따라 2분 이상 걸릴 수 있다. 한 번 실행 후 결과에서
`earliest_exchange_local`, `stop_reason`, `staged_unique_1m_bars`,
`unresolved_conflicted_bars`를 확인한다. 100페이지도 완전한 역사 기간을
뜻하지 않으며 수집 상한에 도달하면 남은 과거 제공 범위를 알 수 없다.

```powershell
git fetch origin competition-mnq-2026
git merge --ff-only FETCH_HEAD
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_history --max-pages 100
```

기존 DB를 삭제하거나 새로 생성할 필요는 없다. 4,502개 최초 관측치와
별도 변경 버전을 모두 보존한다. 신규 스키마는 `retrieval_pages`에
`provider_timediff`만 추가하며, 이전에 저장된 페이지와 바는 유지한다.
`provider_timediff_values_uninterpreted`는 LS 응답의 숫자 메타데이터만
표시하며, 의미가 확인되지 않은 시간대·DST 변환으로 자동 이용하지 않는다.

일단 `--max-pages 3`의 **민감정보가 없는 JSON 요약만** 확인한다.
실제 연속조회가 성공하고 커서가 일관적으로 이전 시점으로 이동하는 것이
검증되면 `--max-pages 100` (최대 100)으로 확대할 수 있다. 오류가 발생하면
무리하게 반복하지 말고 오류 코드로 원인을 분류한다. 키를 출력하거나 공유하지 않는다.

원본 보존 장소: `data/runtime/competition2026/ls_mnq_history_staging.sqlite3`
(Git에 추적되지 않는 로컬 운영 데이터). 동일 봉의 중복조회는 건수만 계수한다.

**2026-10-15 2차 조회에서 발생한 `CONFLICTING_HISTORICAL_BAR_REVISION` 대응:**
최초 3페이지 540봉은 정상 저장됐지만, 다음 실행에서 같은 현지 시각의
OHLC/거래량이 다른 봉이 반환돼 기존 수집기는 안전 중단했다.
이것만으로 **미완성 봉, 서버 수정, 시각·DST 문제 중 어느 것이 원인인지
확정할 수 없다**. 새 수집기는 원본 `raw_bars`를 수정하지 않고
대체 값을 **`bar_revisions`에 별도 버전**으로 저장한다.
같은 수정값의 반복 수신은 `observations`만 증가시키며, 충돌 시각과
변경된 필드 종류를 요약에 출력한다. 정규화 차이(30000 vs 30000.00)는
충돌로 취급하지 않는다. 데이터 충돌만으로 전체 조회를 중단하지 않되,
**같은 응답 내 상충 봉, 반복 커서, 역방향 페이지 오류, 잘못된 가격**에는
여전히 중단한다. 기존 DB는 안전하게 테이블만 추가하며 보존한다.

신규 JSON 필드:
- `unresolved_conflicted_bars`: 원본과 다른 대체값이 관찰된 현지 시각 수
- `quarantined_revision_variants`: 별도 보관된 대체값 종류 수
- `quarantined_revision_observations_this_run`: 이번 조회의 충돌 관측 수
- `recent_revision_examples`: 최근 충돌 시각·변경 필드 (원본 가격과 인증 정보 제외)
- `status=STAGED_WITH_QUARANTINED_REVISIONS`: 분봉은 수집됐지만 충돌 미해결

**충돌한 봉은 검증 전 학습에 투입하지 않으며, 어떤 버전도 자동 정답으로
선택하지 않는다.** 현재는 전체 staged 시계열을 직접 학습으로 승격하지
않으므로 `research_ready=false`와 `execution_permitted=false`가 유지된다.

계약 월물별·1분 주기별로 분리하고, OHLC 유효성, MNQ 0.25 틱,
정수 거래량, 타임스탬프·커서 형식, 중복·페이지 이동을 검증한다.

## 절대 승격 금지: 현지 시각의 의미가 아직 확인되지 않음

공식 `o3103` 응답 `date`/`time`은 **현지시간**이라고 기재된다.
`timediff`가 들어오더라도 다음을 확인하기 전에는 **UTC로 변환하거나
BarArchive에 `BAR_CLOSE_UTC`로 저장하지 않는다**:

1. 거래소/서버에서 '현지'의 정확한 IANA 시간대, `timediff` 정의와 DST 경계;
2. `o3103` 시간의 봉 시작 vs 봉 종료 의미, 부분·미완성 봉 포함 여부;
3. 주말·일중 휴장/조기마감·서머타임·거래량 정의와 데이터 결측 여부;
4. 실제 MNQ 분봉의 최초/최종 시각, 요청 커서의 움직임, 저장 데이터 길이;
5. 전월물 연속조회/만기 구분과 월물별 롤 절차, 누락일·재발표 수정 처리.

그래서 파일의 표시 상태는 항상 `STAGED_UNVERIFIED_TIME_BASIS`,
`research_ready=false`, `execution_permitted=false`다. 이것은
**실제 LS 모의 API 데이터의 영속 staging**일 뿐 백테스트/학습 입력 자격이
아직 없다는 뜻이다. 검증 후에만 기존 `services/trading/data.py`의
`DatasetIdentity`, `BarArchive`, `aggregate_1m` 인터페이스로
UTC 완료 봉 변환 및 5·15분, 1시간 집계를 후속 구현한다.
현재 `aggregate_1m`은 5분봉만 지원하므로 15분·1시간봉은 확장 필요.

## 수집 범위 품질 판정 / 다음 단계로 넘어가는 조건

- DEMO OAuth 성공, 정확한 MNQ 월물 확인, `o3103` 반환 시계열 조회.
- 3페이지 이상 실제로 연속조회 가능한지, 제공 가능한 가장 오래된 분봉
  시점이 어디인지 **실제 반환값**으로 기록.
- 동일 데이터는 중복을 제거하고 변경된 값은 버전별로 격리한다.
  커서 반복·미진전·과도한 응답 등에는 중단.
- 시간대·완료 봉 의미·세션 캘린더를 검증한 뒤 UTC 입력을 버전 고정;
  이후 거래비용·계약 월물 변경을 반영한 워크포워드 연구.
- 서버가 180개 이상 과거 데이터 반환을 거부하거나 너무 짧으면 LS의
  별도 역사 조회/제공 범위, 추가 데이터 공급자와 라이선스를 검토.
  Yahoo NQ=F / Binance QQQUSDT를 실제 MNQ로 가정하지 않는다.

데이터가 충분하지 않으면 연구 결과는 `NOT_VALIDATED` / `NO_TRADE`를
유지한다. **10월 19일 개막 전 DEMO 주문/취소/정정은 금지**하고,
개막 이후에도 별도 확인·명시적 활성화 동의 없이는 주문할 수 없다.

참조: LS증권 OpenAPI 해외선물 차트 `o3103`, 공식 TR 가이드
`https://openapi.ls-sec.co.kr/apiservice`. 호출 제한 1/s,
`cts_date`/`cts_time` 및 `o3103OutBlock1` 응답 확인.


## 2026-10-15 — 100-page observation and bounded continuation

Local user-reported read-only o3103 response (do not confuse with CI mock evidence):

- 100 pages received, `PAGE_LIMIT_REACHED`; **this is a local client cap, not a measured LS history limit**.
- 13,490 new original bars + 4,506 overlapping observations; staged MNQZ26 1-minute originals: **18,000**, across 16 local calendar dates; earliest `20260928000300`, latest `20261015010200`.
- Four unresolved conflicted bars, four quarantined alternatives; 10 cumulative revision observations. `timediff=-14` remains uninterpreted.
- `history_depth_limit_verified=false`, `timestamp_timezone_verified=false`, `bar_close_semantics_verified=false`, `session_calendar_verified=false`, `research_ready=false`, `execution_permitted=false`.

The historical collection now atomically stores the o3103 response continuation body
cursor **and** opaque `tr_cont_key` alongside each successfully committed page in
the existing ignored SQLite archive. This permits running **additional bounded
100-page batches** without re-querying the first 100 pages. The checkpoint is
created only on the first collection performed with this updated code. **Older
staging DBs cannot synthesize an original cursor or header key.** Therefore do
not attempt to resume directly from the old 18,000-bar database without first
running a fresh batch to capture a checkpoint. Every original and revision is
preserved; no resets or deletes are needed.

Read-only PowerShell workflow from project root:

```powershell
git fetch origin competition-mnq-2026
git merge --ff-only FETCH_HEAD
.\.venv\Scripts\python.exe -m pytest -q tests/trading/test_ls_mnq_history.py tests/trading/test_ls_mnq_audit.py
# No network or credentials, audit existing local DB:
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_audit
# One fresh bounded batch to create a durable checkpoint (overlapping rows expected):
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_history --max-pages 100
# Now backfill the next 100 pages from the committed cursor, not from newest:
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_history --resume-backfill --max-pages 100
# Review progress without network / credentials:
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_audit
```

Run **only one collector process at a time**. Repeated `--resume-backfill` calls
continue to older records while the checkpoint state is `ACTIVE`. Once it
becomes `EXHAUSTED`, do not silently restart; the API did not supply
another cursor. That *still* does **not** independently verify LS provider's
history-depth policy. A `STOPPED_SAFELY` error preserves staged pages and
checkpoint; investigate the reason rather than dropping data or looping.

The offline audit checks original OHLCV/tick/volume structure, revision hash
integrity and produces only sanitized aggregate gap statistics. **A local-clock
gap is not automatically a missing bar**: weekends, exchange breaks, holidays,
DST/time basis and publication adjustments have not yet been resolved. Never
fill these gaps with fabricated prices or claim audit `STAGED_AUDIT_UNVERIFIED`
means research approval. Corrupted OHLCV returns `STAGING_INTEGRITY_FAILURE`.

Live LS/API data cannot be queried from CI without local DEMO entitlement;
unit tests use MockTransport and synthetic fixtures. Once the real PC output
is available, compare reports and confirm provider documentation on timezone,
`timediff`, whether the minute timestamp indicates bar open/close, and
official CME Globex session calendar before UTC conversion, walk-forward
training or broker activation.


## 2026-10-15 — PC verified 36,000-bar continuation and follow-up

The user executed the checkpoint-enabled collector and offline audit on the
same ignored local staging DB. These numbers are **actual user-provided PC
outputs**, not synthetic CI fixtures:

| Stage | Observed |
| --- | --- |
| 18,000-bar preflight audit | Invalid originals 0; invalid variants 0; 4 quarantined conflicting bars; 13 unclassified local gaps; checkpoint NOT_CAPTURED |
| Fresh 100-page capture | 18 new bars, 17,977 identical overlaps, 5 revision observations (one new variant); 18,018 originals; checkpoint ACTIVE |
| `--resume-backfill --max-pages 100` | 17,982 new bars, 18 overlaps, zero new variants; **36,000 unique originals**; checkpoint ACTIVE |
| 36,000-bar audit | 2026-09-08 14:45 through 2026-10-15 01:20 in **unverified provider-local timestamps**, 33 local dates, invalid originals/revisions both 0, quarantined conflicting bars 5, unclassified local gap events 335 (328 within the same local date), longest 2,941 minutes |

The 2,941-minute Friday 16:00 → Sunday 17:01 gaps and 61-minute
16:00 → 17:01 gaps **strongly resemble** CME Globex's Chicago-time
Sunday-Friday 17:00–16:00 session with a daily 16:00–17:00 maintenance
break. CME documentation lists this schedule, but provider `timediff=-14`,
the true local-time interpretation, bar *open versus close* labelling,
holidays and LS bar-emission policy remain **unverified**.
Source: CME Nasdaq futures contract specs
https://www.cmegroup.com/markets/equities/nasdaq/e-mini-nasdaq-100.timeAndSales.html

An enhanced **offline read-only** report adds
`gap_elapsed_minutes_histogram`, `ct_session_pattern_only_hypothesis`,
`unexplained_local_gap_events` and `top_unexplained_local_gap_examples`
to distinguish observed schedule-like clock patterns from potentially
missing intraday minutes. These are **only hypotheses**, not proof that
every remaining gap is an exchange data loss or that the LS feed omits
zero-volume candles.

Next after pull, **inspect current staging before collecting further**:

```powershell
git fetch origin competition-mnq-2026
git merge --ff-only FETCH_HEAD
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_audit
```

If checkpoint state remains `ACTIVE`, another safely rate-limited,
read-only 100-page historical continuation can be requested **once**
and audited immediately:

```powershell
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_history --resume-backfill --max-pages 100
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_audit
```

No model training, timestamp conversion, gap filling, LS demo orders,
or pre-2026-10-19 competition activation is authorized. History provider
depth is not established merely by completing a capped batch.


## 2026-10-15 — 54,000 MNQZ26 bars; prioritize roll-liquidity gap diagnosis

Latest user-provided real PC read-only run:

- `--resume-backfill --max-pages 100`: 100 pages, **18,000 new bars, zero overlaps**, `PAGE_LIMIT_REACHED`; 54,000 immutable 1m originals, 57 distinct provider-local dates from **2026-08-11 21:01** to **2026-10-15 01:20**.
- Offline audit: invalid original OHLCV **0**, invalid quarantined revisions **0**, five unresolved original-vs-revision timestamps (five variants), unchanged from 36k.
- Raw local-clock gap **events**: **4,868** (not 4,868 independently verified missing candles); `maintenance_61m=32` and `weekend_2941m=8` match the *strict* clock-pattern heuristic; **4,828** remain unclassified under that exact heuristic.
- The unclassified set includes 2–18 minute short gaps, 62/63-minute near-maintenance intervals, one 2,942-minute near-weekend interval, and a 301-minute interval on **2026-09-07 12:00→17:01**. CME's 2026 Labor Day equity-index holiday schedule indicates a 12:00 CT halt followed by a 17:00 CT reopening. **These are provisional matches** until LS `o3103` IANA time zone and candle timestamp basis are independently confirmed.
- `backfill_checkpoint_state=ACTIVE`; hitting the **100-page per-execution limit does not prove provider history exhaustion**; `research_ready=false`, `execution_permitted=false`.

**Key research-quality issue:** MNQZ26 (December) was a **deferred** quarterly contract
for much of August and early September. CME lists **2026-09-14** as the customary
U.S. equity-index September→December roll date. Short gaps in the deferred
contract may be trading inactivity rather than broker data omissions. This
interpretation is **a hypothesis**, and the audit must inspect reported
volume and bar density by date and before/after the roll before accepting it.
Do not backfill artificial flat candles, stitch month contracts blindly, or
train on LS timestamp labels before bar-open/close and time-zone verification.

Authoritative context:
- CME roll schedule: https://www.cmegroup.com/trading/equity-index/rolldates.html
- CME hours & 2026 holiday calendar: https://www.cmegroup.com/trading-hours.html
- CME MNQ futures schedule: https://www.cmegroup.com/trading/equity-index/files/cme-micro-e-mini-futures-fact-card.pdf

An enhanced **offline, credential-free, read-only** audit now emits
`liquidity_observation_by_roll_reference` (original bar counts, summed
*provider-reported* volume, zero-volume count, short same-date gaps for
before/after Sep 14), `local_date_observations_near_september_roll`, and
`lowest_observed_weekday_date_examples`. Counts include partial dates,
and LS volume-unit semantics have not been independently verified.
They measure observed records only, **not expected complete sessions**.
The roll-date split is on the unverified *provider-local calendar date*,
not a validated settlement or trading-session cutoff.

**Next task in sequence: review the new offline quality report; do not
change focus to ProgramGarden deployment or strategy training yet.**

```powershell
git fetch origin competition-mnq-2026
git merge --ff-only FETCH_HEAD
.\.venv\Scripts\python.exe -m pytest -q tests/trading/test_ls_mnq_audit.py
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_audit
```

Only after inspecting the PC volume/coverage breakdown decide whether to
continue MNQZ26 depth discovery, collect the then-lead MNQU26 contract
for a like-for-like controlled data-provider comparison, or add calendar/
clock documentation verification. No broker account or order calls.


## 2026-10-15 — 54k real-PC deferred-month liquidity audit: roll hypothesis strongly supported

This section records the user's **actual local, read-only** audit after syncing commit `441deea`. It is not a broker API query from CI.

| MNQZ26 provider-local period | Before 2026-09-14 | On/after 2026-09-14 |
| --- | ---: | ---: |
| Observed 1m bars | 22,181 | 31,819 |
| Observed local dates (includes partial dates) | 29 | 28 |
| Sum of provider-reported volume | 345,143 | 54,679,133 |
| Volume per *observed* bar | 15.560 | 1,718.443 |
| Same-calendar-date gaps of 2–30 elapsed minutes | 4,800 | 2 |
| Zero-volume records received | 0 | 0 |

**Inference only:** roughly **110x** greater *observed-bar* average reported volume after the customary September-to-December roll, and the dramatic reduction of short gaps strongly support the hypothesis that the earlier MNQZ26 contract was a thinly traded deferred expiry. The LS API may omit minutes without trades, but this is **not yet demonstrated**. No fabricated bar insertion, automated roll adjustment, or session labeling follows from this inference.

Evidence closer to the roll: Sep 8/9/10 had 1,146/1,159/1,303 daily observed bars with 154/146/62 short gap events; Sep 14/15/16/17 had 1,380/1,380/1,380/1,380 bars with **zero** 2–30m short gap events. The apparent 23-hour complete-day pattern (17:00–16:00 with daily break) alongside Sunday first observed 17:01 and Friday 16:00 suggests a **possible Chicago-local bar-close timestamp**, **not verified provenance**. Day counts include partial contract-history boundaries, weekend sessions, and holidays.

Absolute stage gates remain: unresolved conflicting timestamps **5** (all alternative revisions remain quarantined); invalid originals/revisions **0**; `history_depth_limit_verified=false`, `timestamp_timezone_verified=false`, `bar_close_semantics_verified=false`, `session_calendar_verified=false`, `research_ready=false`, `execution_permitted=false`.

CME explicitly lists 2026-09-14 as the customary U.S. equity-index roll date: https://www.cmegroup.com/trading/equity-index/rolldates.html.

**Next bounded step, still Stage 1:** determine whether LS DEMO o3103 permits historical read-only access to the now-expired **MNQU26** (September) contract. This tests whether a contract that was liquid **before** the roll is available, without using a continuous proxy or interpreting the Z26 sparsity as a defect. It is not authorized for trading; never request an order/account TR. The collector already accepts exact `MNQU26` month codes, and stores each contract under separate SQLite primary keys.

```powershell
# From the repository root. One small, read-only probe only.
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_history --contract MNQU26 --max-pages 3
```

If it safely stops with an API rejection or no bars, document the external data-limit and do not repeatedly retry or guess a symbol. If it returns bars, inspect their dates and whether the checkpoint is active. Only then decide how to retrieve a comparable August/early-September window and validate the session/contract rollover with authoritative time-zone documentation. Do not continue 100-page batches on an expired contract before this preliminary confirmation.


## 2026-10-15 — Steps 6 and 7: temporal diagnostics implemented; data gate remains closed

The user tried an expired contract `MNQU26` via a bounded three-page LS
DEMO o3103 READ-ONLY call. The collector returned
`STOPPED_SAFELY / CHART_CONTRACT_MISMATCH`, and the first-seen MNQZ26
staging archive was preserved. This is an inconclusive provider contract
response, **not proof that expired contracts cannot be queried**. Further
symbol guessing/retries are not needed for this Step 1 checkpoint.

Implemented `services/trading/ls_mnq_time_gate.py` and credential-free
unit tests. It compares 54k first-seen minute timestamps against candidate
Chicago-wall-clock `BAR_CLOSE_LABEL` and `BAR_START_LABEL` conventions,
excluding every revision-conflicted local timestamp from comparison.
This is a **hypothesis fit diagnostic**, not proof of LS's IANA zone,
`timediff` meaning, or exchange UTC bars. No stage data is modified.

See [AXIS2_STAGE1_TEMPORAL_RESEARCH_GATE_2026-10-15.md]
(AXIS2_STAGE1_TEMPORAL_RESEARCH_GATE_2026-10-15.md)
for source evidence, official CME trading-hours references, blocked gates
and required independent confirmations.

The Stage 1 research approval gate currently returns
`STAGE1_RESEARCH_DATASET_NOT_APPROVED`, with explicit reasons and
`research_ready=false`, `execution_permitted=false`.
Until the PC staging audit and exact LS provider semantics have been
independently validated, it **must not** create 5-minute UTC training
bars or market orders.

Next **offline-only** PC check:

```powershell
git fetch origin competition-mnq-2026
git merge --ff-only FETCH_HEAD
.\.venv\Scripts\python.exe -m pytest -q tests/trading/test_ls_mnq_time_gate.py
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_time_gate
```

This is the **next step only**. Do not launch additional history crawls,
switch focus to ProgramGarden import, or attempt demo orders here.
