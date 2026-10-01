# Macro News Intelligence Terminal

Walter Bloomberg와 FinancialJuice의 공개 채널을 **본인 Telegram 사용자 계정 + Telethon/MTProto**로 읽습니다. Bot API는 외부 채널 수신에 사용하지 않으며, 선택적인 발신 알림에만 사용합니다. 기존 Next.js UI, 결정론적 분류 엔진, PostgreSQL/Prisma 구조를 유지합니다.

실제 뉴스 기본값은 `NEWS_SOURCE=telegram`입니다. 연결 실패를 mock으로 대체하지 않습니다. 계정 로그인과 API 자격 증명 설정 전에는 **TELEGRAM SOURCE OFFLINE**이 정상입니다. `connected: true`는 실제 worker의 최신 MTProto 응답을 확인한 경우에만 반환합니다.

## Requirements

- Node.js 22.12 이상 / npm
- Python 3.11 이상 (별도 가상환경 권장)
- PostgreSQL 17, Redis 7 (`XAUTOCLAIM` 지원 필요)
- 선택: Docker Desktop + Compose v2, Linux containers
- Telegram 사용자 계정, 본인이 발급한 API ID/API Hash
- WalterBloomberg와 FinancialJuice 공개 채널을 해당 사용자 계정에서 구독
- 브라우저 알림: localhost 또는 HTTPS, 사용자가 알림 권한 허용

## 구조와 데이터 흐름

```text
Telegram user account
  -> ingestion/worker.py: Telethon NewMessage, 두 채널 resolve
  -> private SQLite outbox (Redis 장애 시 보관)
  -> Redis Stream macro:telegram:inbox
  -> workers/telegram-bridge.ts -> BullMQ
  -> server/pipeline.ts: normalize -> classify/score -> deduplicate
  -> PostgreSQL + notification outbox
  -> Redis pub/sub -> Next.js SSE -> dashboard
  -> Browser Notification / Telegram Bot alert
```

- `ingestion/`: Python 사용자 계정 인증, session 관리, 실시간 수신, 재연결 history 복구. 분류 로직을 중복 구현하지 않습니다.
- `sources/telegram.ts`: 두 source adapter와 언어 간 envelope 검증. 채널·메시지 ID·원문 URL을 대조합니다.
- `core/analyzer.ts`, `config/scoring.ts`: LLM 없는 자산/카테고리/중요도/방향성 규칙.
- `core/dedup.ts`, `core/events.ts`: 사건 병합과 별도의 confidence 계산.
- `server/pipeline.ts`: 트랜잭션, 원본 보관, 알림 outbox, 단계별 지연 측정.
- `server/telegram-health.ts`: 제한 시간 내 Redis 조회, heartbeat 만료 검사. DB가 꺼져 있어도 Telegram 상태를 조회할 수 있습니다.
- `app/api/health/telegram/route.ts`: 민감정보 없는 공개 연결 진단.
- `app/news-debug/page.tsx`: 점수 근거, 원문별 병합, 실제 처리 시각.
- `prisma/migrations/202609300002_telegram`: provenance와 처리 시각 추가. 기존 행을 실제 Telegram 데이터로 임의 승격하지 않습니다.
- `core/demo.ts`, `server/demo-store.ts`, `scripts/mock.ts`: 개발 전용 합성 데이터. 운영 큐/DB에 보내지 않습니다.

## 1. Telegram API ID / API Hash 발급

1. [my.telegram.org](https://my.telegram.org)에 본인 전화번호로 로그인합니다.
2. **API development tools**에서 본인 애플리케이션을 등록합니다.
3. 발급된 `api_id`, `api_hash`를 로컬 `.env`에 입력합니다.

BotFather의 bot token과 다른 자격 증명입니다. 채널에 bot을 추가할 필요가 없습니다. Telegram Desktop에 로그인한 것만으로 이 프로그램의 session이 생성되지는 않습니다.

공식 문서: [Telegram API ID 발급](https://core.telegram.org/api/obtaining_api_id), [Telethon 로그인](https://docs.telethon.dev/en/stable/basic/signing-in.html), [세션](https://docs.telethon.dev/en/stable/concepts/sessions.html), [Telegram API 이용약관](https://core.telegram.org/api/terms). 본인에게 허용된 공개 채널만 접근하며 인증 우회, 비공개 채널 접근, 웹페이지 scraping은 구현하지 않습니다. 공개 웹사이트 재배포 시 원 출처의 이용 조건도 확인해야 합니다.

## 2. 환경변수 설정

VS Code PowerShell에서:

```powershell
cd macro-terminal
# .env가 이미 있으면 덮어쓰지 말고 필요한 항목만 수정합니다.
Copy-Item .env.example .env
npm ci
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r ingestion/requirements.txt
```

`.env`:

```dotenv
NEWS_SOURCE=telegram
DATABASE_URL=postgresql://macro:macro@localhost:5432/macro?schema=public
REDIS_URL=redis://localhost:6379
APP_ORIGIN=http://localhost:3000
TERMINAL_PASSWORD=본인만_아는_24자_이상_비밀번호
TELEGRAM_API_ID=본인의_숫자_API_ID
TELEGRAM_API_HASH=본인의_API_HASH
TELEGRAM_SESSION=
TELEGRAM_ALERT_BOT_TOKEN=
TELEGRAM_ALERT_CHAT_ID=
```

`TELEGRAM_SESSION`은 **SQLite session 파일 경로**입니다. StringSession 문자열이 아닙니다. 비워 두면 Windows에서는 `%LOCALAPPDATA%/MacroTerminal/telegram/account.session`, Linux에서는 `~/.local/share/MacroTerminal/telegram/account.session`을 사용합니다. 필요하면 전용 폴더의 절대 경로를 지정합니다. 프로젝트/홈 루트 등 공유 폴더는 지정하지 마세요. 해당 폴더의 권한을 현재 사용자 전용으로 제한합니다.

세션은 계정 접근 권한을 포함합니다. OneDrive/Git/공유 폴더에 저장하거나 대화창에 첨부하지 마세요. `.env`, `.session`, SQLite spool은 Git/Docker 빌드에서 제외합니다. API Hash, 인증코드, 2FA 비밀번호를 코드에 넣거나 로그로 출력하지 않습니다. 서버 프로세스 환경변수가 `.env`보다 우선합니다.

기존 `APP_MODE`, `TELEGRAM_INGEST_BOT_TOKEN`, numeric chat ID 설정은 더 이상 사용하지 않습니다.

## 3. 최초 Telegram login / 4. session 생성

```powershell
.\.venv\Scripts\python.exe -m ingestion login
```

터미널에 국가번호 포함 전화번호, Telegram이 전달하는 인증코드, 필요한 경우 2FA 비밀번호를 직접 입력합니다. 인증코드가 반드시 SMS로 오는 것은 아닙니다. 코드를 이 대화나 `.env`에 쓰지 않습니다.

성공하면 session 파일이 저장됩니다. 이후 `run`은 저장된 세션을 사용하며 매번 인증을 요구하지 않습니다. 인증이 없거나 세션이 폐기되었으면 명확히 실패하며 먼저 `login`을 실행하라고 안내합니다. 자동 실행 worker에서 로그인 프롬프트를 띄우지 않습니다. 동일 session으로 login/test/run을 동시에 실행하지 않도록 파일 잠금을 사용합니다.

세션을 폐기하려면 Telegram **설정 → 기기**에서 해당 세션을 종료하고 worker를 중지합니다. 재인증이 필요합니다.

## 5. DB / worker / web 실행

Docker로 DB와 Redis만 시작:

```powershell
docker compose up -d postgres redis
npm run db:deploy
npm run db:seed
```

seed는 자산·카테고리·설정만 생성합니다. `--demo`로 합성 뉴스를 DB에 넣는 기존 경로는 차단했습니다. 기존 DB는 migration 적용 후 미확인 legacy 뉴스가 운영 피드에서 제외됩니다. 데이터를 삭제하지는 않습니다.

각각의 VS Code 터미널에서 실행:

```powershell
# 터미널 A: 웹
npm run dev
# 터미널 B: Redis Stream -> BullMQ -> 기존 분석/DB/알림
npm run worker
# 터미널 C: Telegram 사용자 계정 수신
.\.venv\Scripts\python.exe -m ingestion run
```

http://localhost:3000 에서 `TERMINAL_PASSWORD`로 로그인합니다. Node가 PATH에 없으면 웹 실행에 `powershell -ExecutionPolicy Bypass -File .\Start-Terminal.ps1`을 사용할 수 있습니다. 이 실행기는 웹만 실행합니다. DB, Redis, 분석 worker, Python 수신기는 각각 실행되어야 합니다.

Redis는 AOF를 켠 상태로 영속 볼륨을 사용합니다. Python 로컬 outbox는 Redis 전송 성공 뒤 제거하며, bridge는 BullMQ 저장 성공 뒤 stream ACK를 수행합니다. 중간 장애로 재전송될 수 있지만 source/message ID와 DB unique key로 중복 저장을 막습니다. 실패한 BullMQ 작업은 보존됩니다. 네트워크/DB 복구 후 실패 작업을 재시도할 수 있습니다.

첫 시작은 채널별 최근 20개만 복구하고 이후 cursor 다음 메시지를 조회합니다. 정상 수신은 polling이 아닌 `events.NewMessage`로 즉시 처리합니다. 60초마다 history를 대조하여 단절 중 누락분을 보완합니다. Telegram FloodWait를 준수합니다. 작업 중지/영구 인증 실패는 자동으로 가짜 성공 처리하지 않습니다.

## 6. WalterBloomberg / 7. FinancialJuice / 8. 연결 테스트

수신기 실행 전:

```powershell
.\.venv\Scripts\python.exe -m ingestion test-connection
```

각 채널에서 `channel_resolved` 및 `read_access_verified` 로그가 있어야 합니다. 실제 엔티티의 public username과 broadcast channel 여부를 검사하고 메시지 읽기 API를 호출합니다. 테스트는 게시물을 전송하거나 뉴스를 DB에 삽입하지 않으며 실행 중 수신기 heartbeat로 가장하지 않습니다.

수신기 실행 후:

```powershell
Invoke-RestMethod http://localhost:3000/api/health/telegram
```

응답 형태 (아래는 **성공했을 때만** 해당하는 예시):

```json
{
  "connected": true,
  "sources": { "WalterBloomberg": true, "FinancialJuice": true },
  "lastMessageReceivedAt": null,
  "checkedAt": "2026-09-30T10:00:00.000Z",
  "reason": "Connected via MTProto",
  "worker": true
}
```

`lastMessageReceivedAt: null`은 아직 실시간 새 메시지를 받지 않았다는 뜻입니다. health는 3초 간격 실제 MTProto 응답 확인, 최대 15초 freshness를 사용합니다. 프로세스 강제 종료 직후 마지막 heartbeat가 최대 15초 남을 수 있습니다. DB/분석 worker 상태와 Telegram transport 상태는 별개이며 dashboard의 LIVE는 분석 worker와 SSE도 정상이어야 켜집니다. health endpoint는 HTTP 200에 상태를 담으므로 감시 도구는 `connected` 필드를 검사해야 합니다.

Redis 중지, heartbeat 만료, 인증 실패, resolve 실패 시 `connected: false`입니다. 원인은 ingestion stderr와 `reason`에서 확인합니다. 연결 실패 시 대시보드는 **TELEGRAM SOURCE OFFLINE**을 표시합니다. Telegram에 새 뉴스가 없다고 곧바로 offline 처리하지 않습니다.

## 9. Production 실행 / Docker

`NEWS_SOURCE=telegram`과 실제 자격 증명, 강한 dashboard 비밀번호를 설정한 뒤:

```powershell
npm run build
npm run start
# 별도 프로세스: npm run worker
# 별도 프로세스: .\.venv\Scripts\python.exe -m ingestion run
```

Docker 전체 구성:

```powershell
docker compose build
docker compose --profile telegram run --rm ingestion python -m ingestion login
docker compose --profile telegram run --rm ingestion python -m ingestion test-connection
docker compose --profile app --profile telegram up -d
docker compose logs -f ingestion worker
```

Docker는 `telegram-session` 전용 volume에 session과 outbox를 저장합니다. 로컬 Windows session과 별개이므로 Docker 환경에서 최초 로그인합니다. DB/Redis 포트는 loopback에만 노출합니다. 외부 배포 시 HTTPS reverse proxy에서 SSE buffering을 끄고 장기 연결 timeout을 설정하세요. dashboard는 개인용 단일 사용자 인증이며 다중 사용자 서비스가 아닙니다.

## 10. Mock와 production 차이

| 항목 | `NEWS_SOURCE=mock` | `NEWS_SOURCE=telegram` (기본값) |
|---|---|---|
| 용도 | `npm run dev`에서 개발/테스트 | 실제 뉴스 수신 |
| 뉴스 | 명확히 DEMO 표시된 합성 데이터 | 두 allowlisted 채널 사용자 API |
| 저장 | 프로세스 메모리 | PostgreSQL |
| 수신 실패 | 해당 없음 | OFFLINE, mock fallback 없음 |
| `npm run mock` | UI generator 안내 | 오류로 차단 |
| `NODE_ENV=production` | 차단 | 허용 |

개발 UI만 테스트하려면 `.env`를 `NEWS_SOURCE=mock`으로 바꾸고 `npm run dev`를 재시작합니다. `GENERATE DEMO EVENT`가 기존 generator를 실행합니다. 완료 후 `telegram`으로 되돌립니다. 두 모드를 같은 서버에서 섞지 않습니다.

`/public-news`는 별도의 수동 확인 게시물 snapshot/Telegram 공식 widget 페이지입니다. production ingestion에 사용하지 않으며 자동 실시간 feed로 표시하지 않습니다. 시장 sidebar 가격도 여전히 **MOCK MARKET DATA**이며 뉴스 수신과 구분됩니다.

## 점수 / 중복 병합 / 알림

`config/scoring.ts`에서 가중치를 수정합니다. 기존 calibration을 유지하여 CPI/FOMC, 지정학 공격, OPEC 공급 변화, LNG 장애를 상위로 평가합니다. 기본점수 + 가장 중요한 event 가중치 + 자산 관련성 + surprise 보너스를 0–100으로 제한합니다. 자세한 evidence는 `/news-debug`에 표시합니다. importance와 confidence는 별도이며 두 source가 같은 사건을 보도했다고 importance를 기계적으로 올리지 않습니다.

중복 검사는 45분 anchor window, 정규화된 headline의 동의어와 token Dice similarity(기본 0.70)를 사용합니다. 숫자/국가/시설/긍정·부정/증감 방향이 충돌하면 병합을 거부합니다. 원문은 각각 보관하고 UI는 하나의 event에 **2 SOURCES REPORTING**과 두 출처를 표시합니다. confidence는 단일 source 약58, 두 source 확인 약88입니다. 같은 source 반복은 confirmation 보너스가 없습니다. 경량 규칙의 오병합/미병합 가능성은 debug 원문으로 검토합니다.

대상 자산: NASDAQ, SP500, GOLD, SILVER, WTI, BRENT, NATGAS, DXY, UST2Y, UST10Y, COPPER, COMMODITIES. CPI/Fed/고용/성장/금리/달러/유동성/지정학/중국/OPEC/에너지/관세/제재 및 자산별 driver를 분류합니다. 초기 방향성은 first-order 해석이며 확정적인 매매 신호가 아닙니다.

Browser Notification은 UI의 권한 버튼과 threshold/asset/category/keyword rules로 제어합니다. Telegram 발신 알림은 `TELEGRAM_ALERT_BOT_TOKEN`, `TELEGRAM_ALERT_CHAT_ID`를 설정하고 설정 패널의 rule에 Telegram channel을 선택합니다. **이 변경 작업은 실제 알림을 전송하지 않습니다.**

`receivedAt`은 수신/복구 시각, `classifiedAt`은 분류 완료, `storedAt`은 DB 트랜잭션 commit 뒤 기록, `pushedAt`은 Redis publish 완료 시각입니다. 서버 push 시각이지 브라우저 렌더 완료 시각은 아닙니다. 단계별 duration 로그와 최근 200건 p95를 debug에서 확인합니다. 목표는 정상 실시간 수신에서 1–3초이며 실제 계정으로 부하·네트워크 측정 전 보장값이 아닙니다. 과거 복구 뉴스도 원래 publishedAt을 보존합니다.

## 확장 / 검증

`NewsSource`, `NewsAnalyzer`, `AlertChannel` 인터페이스를 유지합니다. 신규 source는 source registry/type, allowlist/transport 및 adapter, 신뢰도 설정, boundary tests를 함께 추가해야 합니다. 현재 실제 연결 대상은 두 채널뿐입니다. LLM Analyzer는 구현/호출하지 않습니다. 시장 데이터 확장은 `server/market.ts`의 provider를 교체합니다.

```powershell
npm run typecheck
npm test
.\.venv\Scripts\python.exe -m unittest ingestion.test_worker
# Browser E2E는 NEWS_SOURCE=mock, npm run dev 실행 상태에서:
npm run test:e2e
```

TypeScript tests는 분류/중복/알림/auth/MTProto envelope/health/provenance migration을 검사합니다. Python tests는 정규화와 durable spool을 검사합니다. credential 없는 단위 테스트 성공을 실제 Telegram 연결 성공으로 보고하지 않습니다.

## Redis 없는 Windows 로컬 실행

프로젝트 루트에서 `powershell -ExecutionPolicy Bypass -File .\macro-terminal\Start-Local.ps1` 한 번으로 로컬 DB 처리 서비스, Next.js, 기존 인증 세션을 쓰는 Telethon을 실행합니다. http://localhost:3002 를 엽니다. Ctrl+C로 모두 종료합니다. 이전 실행이 있으면 먼저 종료하세요.

launcher는 프로세스 환경에 `PROCESSING_BACKEND=local`, `NEWS_SOURCE=telegram`을 설정합니다. `.env`의 자격 증명을 바꾸지 않습니다. Redis/WSL/Docker와 외부 PostgreSQL 설치가 필요 없습니다. PGlite PostgreSQL 엔진의 디스크 DB는 `.local/telegram-db`에 보관하며 운영 Prisma DB와 분리됩니다. 실제 뉴스만 저장하고 seed/mock fallback은 없습니다. 기존 분류·점수·중복 병합 엔진과 UI는 공통입니다.

local mode는 과거 history를 수집하지 않습니다. 실행 후 새로 도착한 두 채널 메시지만 수신합니다. 서비스 장애 시 새 메시지는 별도의 private SQLite outbox에 보관하고 재시도합니다. 재실행 시 이 outbox에 이미 보관한 실제 메시지는 복구합니다. 수신기가 꺼져 있던 시간의 글은 가져오지 않습니다. 뉴스가 없으면 빈 화면으로 기다리는 것이 정상입니다. 기본 65점 필터 아래 기사는 ALL SCORES로 확인하세요.

Next.js는 로컬 서비스의 실제 DB를 1초마다 조회하여 SSE로 전달합니다. `pushedAt`은 SSE handoff 뒤 기록하며 브라우저 렌더 완료 시각은 아닙니다. source/headline/receivedAt/score는 처리 서비스 콘솔에 출력합니다. `/api/health/telegram`은 실제 MTProto heartbeat를 검사합니다. 최초 로그인이나 session 재인증이 필요하면 수신기가 중지하고 원인을 출력합니다.

로컬 UI는 loopback에서만 제공하며 개인 개발 편의를 위해 dashboard 비밀번호 입력을 생략합니다. cross-site 요청은 차단하고 내부 처리 API는 매 실행 생성한 토큰을 사용합니다. 이 모드를 외부에 port-forward하지 마세요. 운영에서는 local backend가 비활성화되고 기존 인증, PostgreSQL/Prisma, Redis/BullMQ가 유지됩니다.

Browser Notification과 사용자 설정은 로컬 DB 모드에서도 동작합니다. Telegram 발신은 명시적으로 설정된 Telegram alert rule과 bot credentials가 있을 때만 사용합니다. 발신 실패 기록과 재시도는 DB 기반으로 처리하며 Redis를 호출하지 않습니다.


### Windows PGlite ??? ?? ??

?? OneDrive DB?? PostgreSQL `could not remove old lock file "postmaster.pid": Permission denied`? ???????. ????? ReadOnly ??? PGlite NODEFS? ?? ??? ??? ?? ?? ?????. Node 22.23.3 / PGlite 0.4.3?? ?? ???? AppData ???? ??????? ??????. ?? ??? ??? ??? ?? ????.

?? DB ??? `%LOCALAPPDATA%/macro-terminal/db`???. ?? ?? ? ?? `.local/telegram-db`? ???? ??? ?????. ???? ??? Windows ?? ?? ??? ?????. ?? ? DB? ??? ????? ? DB? fallback?? ????. ?? ?? ??? ???? ?? ??? ?????. `LOCAL_DB_DIR`? ?? ?? ?? ??? ??? ? ????.

DB ???? loopback 3103 ??? OS lease? ?? ???? ?? ????? ?? ??? ????. Ctrl+C ?? ? launcher? IPC? DB ??? ???? checkpoint/close? ?????. 30? ? ??? ?? ?? ?? ??? ??? ?? ?????. ??? ??? ?? ?? ??? ?????. `.local/`? ?? Git ?? ?????.

DB? ????? `node --import tsx scripts/check-local-db.ts`? ?????(?? ?? ?? ??? lease? ?????). ?? ?? ??? ???? ? ? ?? ?? ?????. Telegram ??/credential?? ???? ????.

## Railway 24시간 운영 배포

**Web + Worker 두 서비스와 Railway PostgreSQL**을 사용하며 Redis는 필요 없습니다. Windows 로컬 경로는 그대로 유지합니다. Worker에는 `/data` Volume을 연결하고 `/data/telegram/macro_terminal.session`에 로그인 세션을 저장합니다. PostgreSQL의 영속 큐·source별 체크포인트로 재시작 중 누락된 글을 backfill합니다.

[Railway 단계별 배포 안내](docs/railway-deployment.md)에 가입, GitHub gold 연결, 서비스별 build/start, Variables, Volume, 최초 SSH 로그인, 배포/실수신 검증 절차를 정리했습니다. 실제 Railway 배포 완료를 의미하지 않습니다.
