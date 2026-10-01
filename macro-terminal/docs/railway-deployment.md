# Railway 운영 배포: Web + Worker + PostgreSQL

이 문서는 실제 배포 전에 수행할 준비 절차입니다. Railway 계정/프로젝트/Volume이 만들어졌거나 배포가 성공했다고 가정하지 않습니다. 현재 PC의 Telegram 세션이나 `.env`를 업로드하지 않습니다.

## 선택한 구조

```text
[Worker 서비스: Python Telethon + 기존 TypeScript processor]
  Telegram NewMessage / history backfill
       -> PostgreSQL TelegramInbox (영속 대기열)
       -> 기존 normalize / analyze / scoring / dedup
       -> Prisma NewsItem / NewsEvent / NotificationLog
       -> outgoing Telegram bot alert
                       |
[Railway PostgreSQL] <--+--> [Web 서비스: Next.js API / DB polling -> SSE / Browser alert]

[Worker Volume /data/telegram] -> macro_terminal.session
```

사용자에게 보이는 서비스는 Web과 Worker 두 개이고, PostgreSQL은 별도 DB 서비스입니다. Worker 내부의 Node 프로세스는 이미 존재하는 TypeScript 분석 코드를 실행합니다. Python으로 엔진을 다시 만들지 않습니다. `railway/start-worker.mjs`가 Node/Python을 감독하며 구성 요소가 종료되면 함께 종료하고 Railway가 재시작합니다. cron은 사용하지 않습니다.

PGlite 파일은 서로 다른 서비스가 공유할 수 없으므로 운영에서는 기존 Prisma/PostgreSQL 경로를 사용합니다. PostgreSQL 대기열과 1초 DB 조회 기반 SSE로 Redis를 생략합니다. Windows `Start-Local.ps1`, 로컬 PGlite와 사용자 계정 세션 경로는 유지합니다. 로컬 기록은 별도이며 운영 DB로 자동 복제하지 않습니다.

## 실행 설정 표

두 서비스 모두 동일한 GitHub 저장소, **gold 브랜치**, Root Directory **/macro-terminal**을 사용합니다.

| 설정 | Web | Worker |
|---|---|---|
| Railway Config File | `/macro-terminal/railway/web.toml` | `/macro-terminal/railway/worker.toml` |
| Dockerfile (서비스 root 기준) | `Dockerfile` | `railway/Worker.Dockerfile` |
| Build | Dockerfile의 `npm ci`, `npm run build` | Dockerfile의 `npm ci`, Python venv 및 production requirements 설치 |
| Pre-deploy | `npm run db:deploy` | `npm run db:deploy` |
| Start | `npm run start` | `node railway/start-worker.mjs` |
| 배포 준비 확인 | `/api/health/ready` | `/health/ready` |
| Volume | 없음 | `/data` |
| Public domain | 생성 | 필요 없음 |
| Replicas | 1 | 1 |
| Serverless / Sleep | 끔 | 끔 |
| Restart | Always | Always |

Next.js는 Railway `PORT`를 읽고 외부 인터페이스에서 요청을 받습니다. Worker의 readiness 서버도 `PORT`를 사용합니다. 3002/3101/3103은 Windows 로컬 전용입니다. Railway config 파일 경로는 root directory와 별개로 **저장소 기준 절대 경로**로 지정합니다. [공식 monorepo 설명](https://docs.railway.com/deployments/monorepo), [config-as-code 설명](https://docs.railway.com/config-as-code/reference).

`Always` 재시작은 무료/체험 요금제에서 제한됩니다. 계속 실행하려면 이를 지원하는 유료 요금제와 충분한 사용량 한도를 준비하고 Sleep을 끕니다. 이는 무중단을 보장하는 SLA가 아니며, Volume 서비스의 redeploy에는 짧은 중단이 발생할 수 있습니다. [재시작 정책](https://docs.railway.com/deployments/restart-policy), [Volume 제약](https://docs.railway.com/volumes/reference).

## Railway UI에서 순서대로 설정

각 단계가 끝난 후 다음 단계로 진행하세요. 비밀번호·인증코드는 대화에 붙여넣지 않습니다.

### 1. Railway 가입 / 로그인

https://railway.com 에서 가입 또는 로그인합니다. 24시간 운용을 지원하는 요금제/사용량 한도를 확인합니다. 이 단계에서 아직 비밀 값을 공유할 필요가 없습니다.

### 2. 빈 프로젝트와 GitHub 연결

**New Project → Empty Project**로 프로젝트를 만들고 GitHub integration에 `junpyolee2003/CME-Financial-Market-Analysis` 접근을 허용합니다. 처음부터 저장소 기본 브랜치로 자동 배포하지 않도록 빈 서비스에서 source를 설정하거나 초기 배포를 중지합니다.

### 3. gold 브랜치 선택

서비스 **Settings → Source**에서 해당 GitHub repository를 연결하고 deployment branch를 **gold**로 지정합니다. main/master가 아닌지 확인합니다. Root Directory는 `/macro-terminal`입니다. Web과 Worker 모두 동일하게 설정합니다. GitHub branch 선택은 TOML이 대신 해주지 않습니다. 코드 준비 커밋이 gold에 있는지도 확인합니다.

### 4. PostgreSQL 추가

프로젝트에서 **New → Database → PostgreSQL**을 추가하고 이름을 `Postgres`로 정합니다. 생성된 DB의 실제 연결 정보를 reference variable로 사용합니다. 로컬 `.env`의 localhost DATABASE_URL은 사용하지 않습니다.

### 5. Web 서비스 생성

빈 서비스를 `macro-web`으로 만들고 source/root/branch를 3단계처럼 설정합니다. **Settings → Config File**에 `/macro-terminal/railway/web.toml`을 지정합니다. **Networking → Generate Domain**으로 HTTPS 주소를 준비합니다.

### 6. Worker 서비스 생성

`macro-worker`라는 별도 서비스를 같은 저장소와 gold로 연결합니다. Config File은 `/macro-terminal/railway/worker.toml`입니다. Public Domain은 만들 필요 없습니다. Worker를 cron이나 serverless function으로 만들지 않습니다.

### 7. Worker Volume

`macro-worker`에 Volume을 하나 생성하고 mount path를 **/data**로 지정합니다. `requiredMountPath=/data`로 이 mount가 있어야 worker 배포가 준비됩니다. 세션은 `/data/telegram/macro_terminal.session`입니다. Volume을 지우면 세션도 없어지므로 백업을 설정합니다. PostgreSQL에는 PostgreSQL 서비스 자체의 영속 저장소/백업을 사용합니다.

Worker Dockerfile은 root-owned Volume에 쓸 수 있도록 root로 실행하며 Telethon이 세션 폴더 권한을 0700, 파일을 0600으로 제한합니다. 세션 폴더는 Telegram 전용이므로 unrelated file을 넣지 않습니다. Volume은 build/pre-deploy 시가 아니라 실제 실행 container에서 사용합니다. [Volume 공식 문서](https://docs.railway.com/volumes/reference).

### 8. Variables 설정

다음 표의 **설정값**은 본인의 실제 값 또는 Railway variable reference로 UI에 입력합니다. 아래 문자열은 실제 비밀 값이 아닙니다. `.env` 파일 자체를 업로드하지 않습니다.

| 변수 | Web | Worker | 설정값 |
|---|---|---|---|
| `NEWS_SOURCE` | 필요 | 필요 | `telegram` |
| `PROCESSING_BACKEND` | 필요 | 필요 | `postgres` |
| `DATABASE_URL` | 필요 | 필요 | `${{Postgres.DATABASE_URL}}` |
| `NODE_ENV` | 이미지 설정 | 이미지 설정 | `production` |
| `APP_ORIGIN` | 필요 | 불필요 | 생성한 Web HTTPS 주소, 끝 `/` 없이 |
| `TERMINAL_PASSWORD` | 필요 | 불필요 | 본인만 아는 24자 이상 비밀번호 |
| `TELEGRAM_API_ID` | 불필요 | 필요 | 본인의 Telegram 앱 API ID |
| `TELEGRAM_API_HASH` | 불필요 | 필요 | 본인의 Telegram 앱 API Hash |
| `TELEGRAM_SESSION` | 불필요 | 필요 | `/data/telegram/macro_terminal.session` |
| `TELEGRAM_LOGIN_MODE` | 불필요 | 최초 `1` | 로그인 완료 후 `0`으로 변경 |
| `TELEGRAM_INITIAL_BACKFILL` | 불필요 | 선택 | 최초 DB가 비었을 때 최근 글 수, 기본 `20` |
| `TELEGRAM_ALERT_BOT_TOKEN` | 불필요 | 선택 | 발신 알림용 bot token |
| `TELEGRAM_ALERT_CHAT_ID` | 불필요 | 선택 | 발신 알림을 받을 본인 chat ID |
| `PORT` | Railway 자동 제공 | Railway 자동 제공 | 임의 고정하지 않음 |

`REDIS_URL`, `LOCAL_INGEST_TOKEN`, `LOCAL_DB_DIR`은 이 운영 구성에 필요 없습니다. API ID/Hash는 수신용 사용자 계정이고 alert bot token은 발신용으로 서로 다릅니다.

### 9. 최초 배포 (로그인 대기)

변경 사항을 Deploy합니다. 양쪽 pre-deploy migration은 Prisma의 migration lock을 사용합니다. DB migration 오류가 나면 로그를 확인하고 해결한 뒤 재배포합니다. 실패한 DB를 새 DB로 자동 교체하지 않습니다.

처음 Worker는 `TELEGRAM_LOGIN_MODE=1`이므로 로그인 가능한 container를 유지하지만 Telegram 수신은 **OFFLINE**입니다. readiness 200은 프로세스가 배포되어 SSH로 들어갈 수 있다는 뜻이며 Telegram 연결 성공이 아닙니다. Web은 dashboard 비밀번호로 로그인할 수 있고 뉴스가 비어 있을 수 있습니다.

### 10. Volume 안에서 최초 Telegram 로그인

본인 PC에 Railway CLI를 설치한 뒤 로그인하고 해당 프로젝트를 연결합니다. 설치/인증은 Railway 공식 CLI 안내를 따릅니다. [Railway CLI](https://docs.railway.com/cli).

```powershell
railway login
railway link
railway ssh --service macro-worker
```

열린 **Railway container 안의 shell**에서:

```sh
cd /app
python -m ingestion login
python -m ingestion test-connection
```

전화번호, 인증코드, 필요한 2FA 비밀번호는 이 interactive 터미널에만 입력합니다. 인증코드와 비밀번호는 입력 화면에 표시하지 않고 저장하지 않습니다. 성공하면 Volume에 session이 저장되고 두 source의 `channel_resolved`, `read_access_verified`를 확인할 수 있습니다.

`railway run`/`railway shell`은 원격 Volume 로그인과 동일하지 않습니다. 실제 배포 container 안에 접속하는 **railway ssh**를 사용하세요. SSH 연결에는 CLI가 안내하는 본인의 SSH key 등록이 필요할 수 있습니다. [공식 SSH 설명](https://docs.railway.com/cli/ssh).

안전한 기본 방법은 Railway용 세션을 새로 만드는 것입니다. 현재 로컬 session을 Git이나 Railway Variables 문자열로 복사하지 않습니다. 로그인이 완료되면 shell에서 나와 Worker Variables의 `TELEGRAM_LOGIN_MODE`를 **0**으로 바꾸고 재배포합니다. 이제 supervisor가 Node processor와 Python receiver를 모두 실행합니다.

### 11. 실제 운영 상태 확인

Web 주소에서 `/api/health/telegram`을 엽니다. 정상 연결이라면 실제 heartbeat를 바탕으로 다음 필드가 표시됩니다.

```json
{
  "connected": true,
  "sources": {"WalterBloomberg": true, "FinancialJuice": true},
  "worker": true,
  "lastMessageReceivedAt": "실제 새 메시지를 받은 UTC 시각 또는 null",
  "lastProcessedMessageId": {"WalterBloomberg": "실제 처리 ID", "FinancialJuice": "실제 처리 ID"}
}
```

예시는 목표 형태일 뿐 성공 증거가 아닙니다. heartbeat가 15초 이상 오래되면 연결 false로 처리합니다. DB에 접근할 수 없으면 연결을 검증할 수 없다고 반환합니다. 메시지가 뜸해도 MTProto 응답이 정상이라면 connected는 유지될 수 있습니다.

배포 readiness `/api/health/ready`, `/health/ready`와 실제 Telegram health를 혼동하지 마세요. Railway 배포 healthcheck 자체가 지속적인 외부 모니터링을 대신하지는 않습니다. [Railway healthcheck 설명](https://docs.railway.com/deployments/healthchecks).

### 12. 실제 새 글 확인

Worker 로그의 `received source=... messageId=...` 뒤 Node processor의 source/headline/receivedAt/score 로그를 확인합니다. Web 피드 또는 All scores에서 같은 원문 URL/메시지 ID를 확인합니다. `/news-debug`에서 receivedAt/classifiedAt/storedAt/pushedAt를 확인합니다. 테스트 데이터를 production 큐에 넣어 성공으로 표시하지 않습니다.

### 13. 재시작 복구 확인

실제 뉴스가 저장된 뒤 Worker를 Railway에서 Restart합니다. `startup_backfill` 로그와 checkpoint를 확인합니다. 중지 동안 게시된 글이 있으면 이후 재시작 시 저장되어야 하고, 기존 source/message ID는 중복 생성되면 안 됩니다. `/data` Volume을 유지한 채 redeploy할 때 다시 SMS 로그인을 요구하지 않아야 합니다.

## 체크포인트와 누락 복구의 정확한 의미

- `TelegramInbox(sourceId, messageId)` unique key로 at-least-once 전송의 중복을 제거합니다. 실제 NewsItem에도 source/externalId unique key가 있습니다.
- Telegram 메시지와 `lastEnqueuedMessageId`는 같은 DB 트랜잭션으로 기록합니다.
- Node는 source별 더 낮은 ID의 미완료 메시지를 먼저 처리합니다. 처리 실패 시 다음 ID로 건너뛰지 않고 재시도합니다. 오래 막힌 경우 worker 로그와 `TelegramInbox.error`를 확인해야 합니다.
- 처리 성공 후 `TelegramInbox=done`과 `lastProcessedMessageId`를 같은 트랜잭션으로 기록합니다. NewsItem 저장 직후 프로세스가 죽어도 다음 처리는 기존 unique row를 재사용합니다.
- 시작 시 `lastProcessedMessageId` 이후 history를 오래된 순서로 가져옵니다. 처음 DB가 비었을 때만 최근 20개(설정 가능)로 한정합니다.
- 시작 중 listener는 도착 시각/wakeup만 버퍼링하고, DB 입력은 history 순서로 진행합니다. 첫 backfill 직후 한 번 더 조회하여 시작과 실시간 전환 사이의 누락을 막습니다. 이후 NewMessage가 즉시 깨우며 30초마다 history를 대조합니다.
- Queue claim은 60초 lease와 `SKIP LOCKED`를 사용하므로 crash 후 회수할 수 있습니다. 수신기 한 개만 PostgreSQL advisory lock을 획득할 수 있습니다. Worker replica는 1로 둡니다.
- 삭제되었거나 계정 권한으로 읽을 수 없는 Telegram 글까지 복구할 수 있는 것은 아닙니다. FloodWait는 준수하며 과부하/backfill 중 1–3초 목표를 항상 보장하지는 않습니다.

## 알림과 운영 경계

브라우저 알림은 dashboard가 열려 있고 권한을 허용했을 때 동작합니다. Web의 SSE가 PostgreSQL을 1초 간격으로 조회합니다. 사용자 PC가 꺼져 있어도 저장·분류는 계속되지만 그 PC의 브라우저 알림은 표시할 수 없습니다.

PC가 꺼져 있을 때 알림을 받으려면 발신 bot token/chat ID를 설정하고 dashboard의 alert rule에서 Telegram을 선택합니다. DB notification outbox가 재시도와 429 retry_after를 처리합니다. 외부 Telegram API 호출과 DB commit 사이에서 crash하면 알림이 중복될 수 있어 exactly-once 발신을 보장하지 않습니다. 초기 backfill에도 기존 rule이 적용되므로 처음에는 browser만 사용하고 수신을 확인한 뒤 Telegram rule을 켜는 것이 좋습니다.

Web은 기존 단일 사용자 비밀번호 인증을 유지합니다. 팀별 계정/RBAC를 구현한 서비스가 아닙니다. production mock fallback은 없고, 시장 sidebar의 가격 데이터는 기존처럼 mock으로 표시됩니다.

## 로컬 검증과 비밀 값

```powershell
npm run typecheck
npm test
.\.venv\Scripts\python.exe -m unittest ingestion.test_worker ingestion.test_postgres
npm run build
```

SQL migration/queue/lease/checkpoint 테스트는 격리된 PGlite PostgreSQL 엔진에서 실행하며 실제 Telegram 운영 DB에 합성 글을 넣지 않습니다. Python tests는 순서/실패 복구/시작 중 새 글 처리를 검증합니다. 실제 Railway Volume/SSH/Linux container 배포 및 두 채널 실수신 검증은 계정 설정 후 별도로 진행해야 합니다.

`.env`, `.session*`, SQLite spool, `.local`, `.next*`는 Git/Docker context에서 제외됩니다. session을 repository 바깥이나 Volume에만 보관합니다. 문서·TOML·Dockerfile에는 실제 API ID/Hash/전화번호/인증코드가 들어가지 않습니다. gold에만 커밋/푸시하고 main/master로 merge하거나 force push하지 않습니다.
