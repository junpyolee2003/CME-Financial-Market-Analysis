# Work9 — LS DEMO 신규 MNQ → 완성 5분봉 → 기존 S5 Forward

이 실행기는 가격 수집·완성 봉 확인·Forward 추가만 수행한다. 주문·계좌 조회·실거래 WebSocket·배포 기능은 없다. Finnhub/Yahoo `run_nq_live_feed.py`를 사용하지 않는다. Gold 수집기를 실행/중지하거나 기존 원장을 동결·마이그레이션하지 않는다.

## 기존 작업을 보존하는 준비

`CME Financial Market Analysis`의 수정/미추적 파일은 건드리지 않는다. Work8 별도 체크아웃에서 새 디렉터리로 Work9 worktree를 만든다. 대상이 이미 있으면 Git이 실패하도록 두고 덮어쓰지 않는다. 아래 명령은 **사용자 Windows에서 직접** 실행한다.

```powershell
Set-Location -LiteralPath (Join-Path $env:USERPROFILE 'Desktop\CME-MNQ-Gold-Bridge')
git fetch origin axis-s0-s5-evidence-hardening-20261017
$work9Root = Join-Path $env:USERPROFILE 'Desktop\CME-MNQ-Work9'
git worktree add --detach $work9Root origin/axis-s0-s5-evidence-hardening-20261017
Set-Location -LiteralPath $work9Root
$env:PYTHONPATH = '.'
python -c "import sys,httpx,websockets,pandas; print(sys.version); print(websockets.__version__)"
```

기존 `(finance)` 환경에서 Work8 의존성이 설치되어 있으면 그대로 사용한다. 필요한 경우 이 별도 체크아웃에서 `python -m pip install -r requirements-mnq.txt`로 저장소 의존성을 설치한다. Windows IANA timezone 자료는 pandas 의존성의 tzdata를 사용한다. Python은 기존 CI와 같은 3.12를 권장한다.

## 필요한 입력 네 개

1. **기존 Forward SQLite 전체 경로**: `MNQ-Forward-Evidence`에 04:42 KST 동결한 실제 파일. 폴더 경로나 뉴스 DB가 아니다.
2. **별도 Work9 상태 SQLite 경로**: 새 파일명 `work9-ls-capture.sqlite3`. 기존 Forward/Gold DB와 달라야 한다.
3. **DEMO 키 파일 경로**: 본인의 로컬 `.env`에 `LS_DEMO_APP_KEY`, `LS_DEMO_APP_SECRET`만 읽는다. 기존 파일을 덮어쓸 필요가 없다. 환경변수가 파일보다 우선한다. 일반/실계좌 키 이름으로 대체하지 않는다.
4. **정책 해시**: 사용자 보고 `8c5ea2f04b9e579960e9f89aa6aaf7f164f5609af283f1a03c2d2b987f6ed1f7`.

```powershell
$work9Forward = Read-Host '기존 동결 Forward SQLite의 전체 경로'
$work9Evidence = Join-Path $env:USERPROFILE 'Desktop\MNQ-Forward-Evidence'
$work9State = Join-Path $work9Evidence 'work9-ls-capture.sqlite3'
$work9Env = Read-Host 'LS_DEMO_APP_KEY/SECRET이 들어 있는 로컬 .env 전체 경로'
$work9Policy = '8c5ea2f04b9e579960e9f89aa6aaf7f164f5609af283f1a03c2d2b987f6ed1f7'

# 먼저 최대 15분의 제한된 수신. 미완성 첫 구간은 버리므로 관측 수는 적을 수 있다.
python -m scripts.work9_ls_forward --ledger $work9Forward --state $work9State --expected-policy-hash $work9Policy --env-file $work9Env --duration-seconds 900

# 이후 새 봉마다 명령을 입력할 필요 없이 지속 실행. Ctrl+C로 종료한다.
python -m scripts.work9_ls_forward --ledger $work9Forward --state $work9State --expected-policy-hash $work9Policy --env-file $work9Env --continuous
```

두 명령을 동시에 실행하지 않는다. OS writer lock이 같은 원장에 대한 두 Work9 실행을 차단한다. 다른 도구의 수동 `observe`도 같은 원장에 동시 실행하지 않는다. Work8의 SQLite 원자적 append/중복 시간 제약은 추가로 유지된다.

계약은 동결 정책에서 읽는다. `--contract MNQZ26`을 명시할 수도 있지만 정책과 다르면 **네트워크 호출 전에** 실패한다. 새 계약으로 자동 롤하거나 심볼을 바꿔 기존 동결을 우회하지 않는다. 현재 시각의 해당 계약 OVC 수신과 동일 심볼 o3103 응답이 있어야 기록한다. 만기/활성 계약 변경이 필요하면 새 계약용 사전 동결 정책·원장을 별도로 만든다.

## 선택 뉴스: 가격과 독립

기본은 뉴스 미연결이며 가격 Forward가 계속된다. 기존 Gold 프로세스는 그대로 둔다. 본인이 Work8 브리지 뉴스 inbox를 **선택적으로 읽기 전용 연결**하려면:

```powershell
$work9News = Read-Host '선택: Work8 뉴스 inbox SQLite 전체 경로'
python -m scripts.work9_ls_forward --ledger $work9Forward --state $work9State --expected-policy-hash $work9Policy --env-file $work9Env --news-inbox $work9News --continuous
```

이 옵션은 기존 NewsInbox 복원을 읽기 전용 SQLite 연결로 재사용한다. `capture()`·Gold API·Telegram·Gold PGlite는 호출하지 않는다. 뉴스 오류·손상·잠금은 `SOURCE_ERROR`, 없음은 `MISSING`, 오래된 뉴스는 `UNAVAILABLE_OR_STALE`로 기록하고 가격 관측을 계속한다. Gold의 발표/처리 시각과 측정 브리지 수신 시각 중 늦은 시점보다 먼저 사용하지 않는다. 기존 40건을 과거 시장 정보로 소급하지 않는다. 단순 연결 상태나 과거 저장 건수는 새 실시간 뉴스 수신 증거와 다르다.

## 데이터와 시간 처리

| 단계 | 구현 |
|---|---|
| 인증/수신 | 기존 DEMO 전용 이름 자격 증명, OAuth, 고정 DEMO `:29443/websocket`, 기존 OVC 읽기 구독만 사용 |
| 이벤트 시간 | 기존 OVC `kordate/kortm` 한국 시각 → UTC. 로컬 `received_at` 별도 측정. 공식 exchange clock 인증으로 승격하지 않음 |
| 수량/식별 | `trdq` 양의 정수, `totq` 누적 양의 정수, `ovsdate` 세션과 누적량을 연속성 키로 사용. **거래소 고유 체결 ID라고 주장하지 않음** |
| 이상치 | 0.25 틱·양수 가격·시간 역전·미래 시각·2초 초과 지연·수량 오류·상충 중복을 격리 |
| 거래량 불완전 | 필드 없음/누적량 점프는 OVC OHLCV 진단만 사용. 최신 o3103의 실제 완성 1분봉 5개로 대체 확인해야 함 |
| 봉 생성 | UTC `[start,end)` 5분 구간. 연결 전에 시작한 구간·빈 구간은 제외. 종료 후 최소 3초와 다음 구간의 OVC watermark 필요 |
| 봉 조회 | 기존 `fetch_page()`의 o3103 한 페이지만 사용, 최신 12개 1분봉. 과거 cursor/페이지 수집 없음. 완전한 5개 분봉의 OHLCV 합성 |
| 정합성 | OVC 수량이 연속이면 O/H/L/C/V 모두 차트와 일치해야 함. 불완전 OVC이면 실제 차트 거래량을 사용하고 관측 가격이 차트 범위 안인지 확인 |
| 시간 정책 | Work7에서 수용한 Chicago END 연구 관례 재사용. 특별히 모호한 DST 시각은 기존 quarantine 적용. 별도 공식 START/END 조사 없음 |
| 전달 | freeze 이후 열린 봉, exact 계약, close≤실수신≤현재시각, close+60초 이내의 실제 `PriceForward.observe()` 호출만 허용 |

o3103 조회가 HTTP POST를 사용하는 것은 읽기 전용 TR의 기존 프로토콜이다. 허용된 네트워크 경로는 OAuth·DEMO OVC·o3103뿐이다. 계좌/주문 TR을 추가하지 않았다. 공식 LS 카탈로그도 OVC를 해외선물 실시간 체결, o3103을 분봉 조회로 구분한다: https://openapi.ls-sec.co.kr/apiservice . 세부 수량 의미는 실측 운영 전 인증된 것으로 표시하지 않는다.

20초 이상 수신 공백·단절·queue overflow·상충 데이터·역순은 해당 구간을 버린다. 재연결은 최대 30초 간격 backoff를 쓰며 새 연결이 완전히 관측한 구간부터 다시 시작한다. `--continuous`도 매번 과거 봉을 backfill하지 않는다. 짧은 누적량 점프를 탐지한 OVC는 불완전으로 표시하되, 전 구간 연결이 유지되고 현재 완성 차트가 검증된 경우에만 chart-assisted 봉을 쓴다.

차트 조회는 수신 task와 분리한다. 조회 중 도착한 이벤트도 검증한 후 기록하므로 조회 시간의 누락을 숨기지 않는다. 차트 확인 재시도는 5초 이상 간격, 마감 후 50초까지만 시작하며 60초 넘으면 원장에 기록하지 않는다. 누락 구간을 빈 봉으로 채우지 않는다. 다음 정상 구간은 gap 표시와 함께 관측하고 Work8 warmup이 다시 시작된다.

## 결과 확인과 재시작

기록 성공 시 `{"bar_closed_at":...,"status":"COMMITTED","observation_seq":...,"news_state":...}`가 출력된다. `COMMITTED`는 새 연구 관측이 저장됐다는 뜻이며 매매 신호·독립 성능 수용·실주문 승인이 아니다. 정상 가격도 연속 35봉 전에는 warmup이므로 price proposal이 없을 수 있다.

```powershell
python -m scripts.work8_forward report --ledger $work9Forward
```

Work9 상태 원장은 안전한 source 시각·chart hash·진단·준비/완료 기록을 별도로 보존한다. 원본 WebSocket payload·토큰·키는 쓰지 않는다. 실행 중 오류 메시지도 raw provider 예외를 출력하지 않는다.

| 상태 | 의미/처리 |
|---|---|
| BLOCKED_EXTERNAL / DEMO_TOKEN_UNAVAILABLE | 모의 키/인증 또는 접근 환경 필요. Forward append 0, 가짜 성공 없음 |
| BAR_SKIPPED / BAR_QUARANTINED | 미완성·수신 공백·정합성·시간 조건 실패. Forward는 바뀌지 않음 |
| PREPARED 후 중단 | 시작 시 기존 관측과 대조. 이미 append됐으면 COMMITTED 확인, 아니면 ABANDONED. **과거 입력 재실행 안 함** |
| 정책/실행 코드 불일치·원장 손상 | writer 중단, 자동 freeze/repair/재주문 없음. 원본 파일 보존 후 원인 확인 |
| STOPPED_BY_USER | Ctrl+C, 진행 중 미완성 봉 폐기. 다음 시작은 새 연결의 완전한 구간부터 |

24시간 PC 가동은 필수 조건이 아니다. 실행을 끄면 놓친 구간은 독립 Forward로 나중에 재수집하지 않는다. 시장 휴장/무수신 때 관측 0은 정상적인 미실증 상태이며 합성 데이터를 실제 가격으로 넣지 않는다.
