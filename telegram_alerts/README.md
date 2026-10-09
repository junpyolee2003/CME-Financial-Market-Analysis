# 텔레그램 시장 속보 알림

공개 속보 채널 5개(financialjuice, marketfeed, WalterBloomberg, TheKobeissiLetter, investinglivenews)의 새 글을 받아, 중복을 합친 뒤 팀 텔레그램 그룹으로 수 초 안에 보낸다. 선물 모의투자 대회(CL, NG, NQ, GC, SI)용이다.

```
[Telethon 유저 세션: 읽기] → 정규화 → 중복 제거 → 태깅·우선순위 → 수신자 필터 → 포맷 → [발송 큐·속도 제한] → [Bot API: 보내기]
```

읽기는 사용자 계정 세션, 보내기는 봇으로 나눈다. 봇은 자신이 멤버가 아닌 채널의 글을 읽을 수 없기 때문이다. 코드는 소스 채널에 가입·게시·반응하지 않는다.

## 진행 단계

- [x] 1단계: 수집 → 중복 제거 → 팀 그룹 발송, dry-run
- [x] 2단계: 상품 태깅, 우선순위, 봇 명령어, DM 구독
- [x] 3단계: 웹 미리보기 fallback, 헬스체크, 이벤트 캘린더, 번역, Docker

## 최초 설정

**알림만 먼저 받기 (봇 토큰과 그룹 chat_id만 필요)**

1. **봇 만들기**: 텔레그램에서 @BotFather → `/newbot` → 봇 이름과 아이디(끝이 `bot`)를 정하면 토큰(`123456:ABC...`)을 준다. `.env`의 `BOT_TOKEN=` 뒤에 붙여 넣는다. 토큰은 봇의 비밀번호이므로 채팅·그룹·Git에 올리지 않는다.
2. **봇을 팀 그룹에 추가**: 그룹 정보 → 멤버 추가 → 봇 아이디 검색.
3. **그룹에 명령 한 번 보내기**: 그룹 채팅창에 `/start@봇아이디`를 보낸다. 봇이 그룹을 인식하게 하는 단계다.
4. **chat_id 찾기**: 아래를 실행하면 봇이 속한 그룹과 chat_id(음수)가 나온다. 그 값을 `TEAM_CHAT_ID=`에 넣는다.
   ```powershell
   .\.venv\Scripts\python.exe -m src.find_chat
   ```
5. **테스트 메시지**: 그룹에 확인 메시지가 오면 설정 끝.
   ```powershell
   .\.venv\Scripts\python.exe -m src.find_chat --test
   ```
6. **실행**: `.\.venv\Scripts\python.exe -m src.main`. 텔레그램 사용자 계정 정보(API_ID 등)가 없으면 공개 웹 미리보기를 15초 간격으로 읽어 동작한다(지연 약 8~15초 추가).
7. **관리자 알림(선택)**: 본인이 봇에게 1:1로 `/start`를 보낸 뒤 `python -m src.find_chat`을 다시 실행하면 개인 chat_id가 함께 보인다. 출력의 "봇과 1:1 대화한 사람" 항목에 나오는 숫자를 `ADMIN_CHAT_ID=`에 넣는다.

**실시간 수집으로 올리기 (선택, 지연 수 초)**

8. **API_ID / API_HASH**: [my.telegram.org](https://my.telegram.org) → API development tools에서 발급해 `.env`에 넣는다.
9. **세션 발급**: `.\.venv\Scripts\python.exe -m src.login`을 직접 실행한다. 전화번호와 인증 코드는 본인이 입력한다. 출력된 문자열을 `SESSION_STRING`에 넣는다. 계정 전체 권한이므로 공유·커밋하지 않는다.
10. **소스 채널 가입**: 세션을 만든 계정으로 5개 채널에 직접 가입한다. 가입하지 않은 채널은 웹 미리보기로 받는다.
11. **팀원 DM 구독(선택)**: 팀원 각자 봇에게 `/start`를 보낸다.

## 설치와 실행 (Windows PowerShell)

```powershell
cd telegram_alerts
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env   # 값 채우기

# 텔레그램 없이 파이프라인 확인
.\.venv\Scripts\python.exe -m src.main --dry-run --replay tests\fixtures\samples.jsonl
# 실제 수집, 발송 대신 콘솔 출력 (.env에 Telethon 값이 없으면 웹 미리보기만으로 수집)
.\.venv\Scripts\python.exe -m src.main --dry-run
# N초 뒤 자동 종료 (확인용)
.\.venv\Scripts\python.exe -m src.main --dry-run --for-seconds 180
# 운영
.\.venv\Scripts\python.exe -m src.main
# 테스트
.\.venv\Scripts\python.exe -m pytest -q
```

## 동작 규칙

- **중복 제거**: 최근 10분 안의 글과 정규화 텍스트의 `token_set_ratio ≥ 88`이면서, 숫자 집합이 같고, 둘 다 실제 발표치(actual)이거나 둘 다 아닐 때만 같은 뉴스로 본다. 단어 수가 0.6배 미만으로 차이 나면(짧은 발언 vs 여러 발언 요약) 합치지 않는다. 중복이면 새로 보내지 않고 기존 알림을 수정해 `출처: financialjuice, marketfeed(+14s)`를 붙인다. 같은 채널의 재게시는 수정하지 않는다.
- **알림 형식**: 굵은 헤드라인, 본문(700자 초과 시 잘라서 원문 링크), `채널 · 시각 KST · 지연 · 원문`. 채널 서명(`|FJ`, `$MACRO`, `(@WalterBloomberg)`, 끝의 `...`)은 표시에서 뺀다. 사진은 텍스트 알림을 먼저 보낸 뒤 그 알림에 답장으로 붙인다(사진 다운로드가 알림을 늦추지 않도록).
- **지연**: 채널 게시 시각(`message.date`, 초 단위)부터 알림 생성까지를 표시한다. 수신·처리·발송 단계별 ms와 발송 완료까지의 총 지연은 `delivery_log` 테이블에 남긴다.
- **속도 제한**: 그룹당 분당 20건, 전체 초당 30건. 넘치면 5초 단위로 묶어 한 메시지로 보낸다. 429를 받으면 `retry_after`만큼 기다린 뒤 재시도하고, 최종 실패는 `dead_letter`에 남긴다.
- **재시작**: 채널별 `last_message_id` 이후 글을 따라잡는다. 최근 30분 글은 개별 발송, 더 오래된 글은 요약 1건. 처음 실행할 때는 과거 글을 보내지 않고 현재 시점부터 시작한다.

설정은 `config/settings.yaml`(채널 목록, 임계값, 속도 제한), 비밀값은 `.env`에만 둔다.

## 태깅과 우선순위 (`config/keywords.yaml`)

- **상품 태그** CL·NG·NQ·GC·SI와 전 상품에 영향을 주는 MACRO. 알림에는 `[WTI] [천연가스] [나스닥] [금] [은] [매크로]`로 표시하고, 명령어와 설정 파일에서는 코드(CL 등)를 쓴다. 단어 경계로 매칭하고, 매칭 전에 제외어를 지운다(Goldman, Silver Lake, Silvergate, palm oil 등). `gas` 단독은 천연가스로 보지 않는다(Gaza·휘발유). `NQ`, `Meta`는 대소문자를 구분한다.
- **긴급**: 고영향 지표(CPI, NFP, EIA 재고 등)와 숫자가 함께 있거나, `BREAKING` 표시가 있거나, 상품 태그와 급변 단어(surge, plunge, halt, limit down 등)가 함께 있을 때. 긴급 알림은 속도 제한을 넘어도 바로 보낸다.
- **관련**: 상품 태그 또는 MACRO가 하나 이상.
- **기타**: 나머지. `all` 모드가 아니면 보내지 않고 DB에만 남긴다.
- 등급은 알림에 표시하지 않는다. 무엇을 보낼지(수신 모드)와 긴급 글을 묶지 않고 바로 보내는 데만 쓴다.
- **거래하지 않는 상품** (`config/settings.yaml`의 `muted_products`, 현재 NG·GC·SI): 이 태그로만 이루어진 글과 사전 알림은 수신 모드와 등급에 관계없이 보내지 않는다. `[금][매크로]`처럼 다른 태그가 하나라도 붙으면 보낸다.
- **채널 예외** (`config/settings.yaml`의 `channel_options`): TheKobeissiLetter는 해설 글 대부분에 BREAKING을 붙여서(실측 297건 중 170건) BREAKING 표시만으로는 긴급으로 보지 않는다.
- 명세 초안과 다른 점: CL 키워드에 `oil`, `bpd`를 추가했다. 초안 목록으로는 실제 석유 헤드라인 30건이 태깅되지 않았다.

## 수신 설정과 봇 명령어

팀 그룹은 시작할 때 자동 등록되며 기본 모드는 `settings.yaml`의 `team_default_mode`(relevant)다. DM 구독자는 각자 설정한다. 그룹 설정은 관리자만 바꿀 수 있다.

| 명령 | 설명 |
|---|---|
| `/start`, `/stop` | 구독 시작·중지 |
| `/mode all\|relevant\|urgent_only` | 받을 등급 |
| `/tags CL NG NQ GC SI` | 받을 상품. 고른 상품과 겹치지 않는 상품 알림은 빠진다. MACRO만 있거나 태그 없는 긴급 알림은 항상 받는다 |
| `/mute <분>` | 잠시 끄기(0이면 해제) |
| `/status` | 채널별 마지막 수신 시각, 24시간 건수, 평균 수신 지연·발송 완료 지연 |
| `/test` | 테스트 알림(실제 발송 경로 사용) |
| `/kw add\|rm <상품> <키워드>` | 키워드 편집(관리자). DB에 저장되어 재시작 후에도 유지된다 |

## 보조 수집 (웹 미리보기)

`https://t.me/s/<채널>` 공개 미리보기를 15초마다 읽는다(`settings.yaml`의 `fallback`).
- Telethon이 20초 넘게 끊기거나 세션이 만료되면 모든 채널을 보조 수집으로 받고, 관리자에게 `↘ 전환`을 보낸다. 재연결되면 `↗ 복구`를 보내고 보조 수집을 멈춘다.
- 수집 계정이 가입하지 않은 채널은 항상 보조 수집으로 받는다.
- 같은 글이 Telethon과 보조 수집에서 모두 들어와도 `(채널, 메시지 ID)`로 한 번만 처리한다.
- 폴링 간격만큼 지연이 늘어난다(평균 약 8초, 최대 약 15초 추가).

## 헬스체크 (CME 거래시간: 일 18:00 ET ~ 금 17:00 ET, 매일 17~18시 휴장 제외)

- 채널별 무소식 기준: marketfeed 30분, financialjuice 90분, WalterBloomberg 개별 경고 없음. 세 채널이 **모두** 30분 넘게 조용하면 수집 중단 의심 경고.
  - 명세 초안은 "셋 중 하나라도 30분"이었다. 실측(9/23~9/30)에서 financialjuice는 29시간 동안 30분 넘는 공백이 11번, WalterBloomberg는 146시간 동안 2시간 넘는 공백이 7번 있어 오경보가 잦아 바꿨다. marketfeed의 최장 공백은 25분이었다.
- 최근 10분 발송 실패 3건 이상, Telethon 재연결 3회 연속 실패도 관리자에게 알린다.
- 같은 문제는 복구될 때까지 한 번만 알린다.

## 이벤트 캘린더 (`config/events.yaml`, 시간은 ET)

- 매주: API 원유재고(화 16:30), EIA 원유재고(수 10:30), EIA 천연가스 재고(목 10:30). 휴일로 옮겨지면 `weekly_exceptions`에 적는다.
- CPI·NFP·PCE·FOMC는 `dated`에 직접 입력한다(태그를 생략하면 MACRO).
- 이벤트 ±5분 안에 올라온 글 중 이벤트와 같은 태그가 있는 글은 긴급. 예: EIA 원유재고 시간의 CL 글.
- 10분 전 사전 알림: `⏰ [CL] 10분 후 EIA 원유재고 · 23:30 KST (10:30 ET)`. 수신자의 상품 설정을 따른다.

## 한국어 요약 (기본 꺼짐)

`settings.yaml`에서 `translation.enabled: true`로 바꾸고 `.env`에 `ANTHROPIC_API_KEY`를 넣으면 켜진다. 키가 없으면 자동으로 꺼진다.
원문 알림을 먼저 보내고, Claude(`claude-haiku-4-5-20251001`)가 만든 한 줄 요약을 `🇰🇷 …` 줄로 **수정해서** 붙인다. 번역이 느리거나 실패해도 원문 발송은 늦어지지 않는다(시간 제한 8초, 실패 시 요약만 생략).

## 24시간 운영 (VPS + Docker)

```bash
git clone -b silver https://github.com/junpyolee2003/CME-Financial-Market-Analysis.git
cd CME-Financial-Market-Analysis/telegram_alerts
cp .env.example .env            # 값 채우기 (SESSION_STRING은 로컬 PC에서 src.login으로 발급)
mkdir -p data && sudo chown 10001:10001 data   # 컨테이너는 uid 10001로 실행된다
docker compose up -d --build
docker compose logs -f          # 로그 확인
docker compose restart          # config/*.yaml 수정 후 반영
```

- `data/`에 구독자·키워드 수정·last_message_id·발송 기록이 남아 재시작해도 이어진다.
- `docker compose stop`은 SIGTERM을 보내며, 서비스는 발송 큐를 비우고 종료 알림을 보낸 뒤 멈춘다.

## 24시간 운영 (Railway)

PC를 꺼도 알림이 가도록 Railway에 올리는 절차다. 이 폴더의 `Dockerfile`과 `railway.toml`을 그대로 쓴다.
웹 미리보기 수집만 쓰면 텔레그램 계정 로그인이 필요 없다. 유료 요금제가 필요하다(무료·체험 요금제는 `ALWAYS` 재시작이 제한된다).

팀 저장소는 소유자만 Railway에 연결할 수 있어서, 이 폴더만 담은 개인 비공개 저장소(배포용)를 따로 둔다.
코드를 고치면 팀 저장소 `silver`에 push한 뒤 배포용 저장소에도 올린다(저장소 루트에서 실행).

```bash
git push deploy "$(git subtree split --prefix=telegram_alerts silver)":refs/heads/main
```

1. https://railway.com 가입 후 **New Project → Empty Project**, GitHub 연동에서 배포용 저장소 접근을 허용한다.
2. 빈 서비스를 만들고 **Settings → Source**에서 배포용 저장소를 연결한다. Branch는 **main**, Root Directory는 비운다.
3. **Settings → Config File**에 `/railway.toml`을 넣는다.
4. 서비스에 **Volume**을 만들고 Mount Path를 `/app/data`로 지정한다. 지우면 구독자와 발송 기록이 사라진다.
5. **Variables**에 아래 값을 넣는다. `.env` 파일은 올리지 않는다.

   | 변수 | 값 |
   |---|---|
   | `BOT_TOKEN` | @BotFather에서 받은 토큰 |
   | `TEAM_CHAT_ID` | 알림을 받을 그룹 chat_id |
   | `ADMIN_CHAT_ID` | 상태 알림을 받을 개인 chat_id |
   | `RAILWAY_RUN_UID` | `0` (Volume이 root 소유라 uid 10001로는 SQLite를 쓸 수 없다) |
   | `API_ID`, `API_HASH`, `SESSION_STRING` | 선택. 넣으면 실시간 수집, 비우면 웹 미리보기(15초) |
   | `ANTHROPIC_API_KEY` | 선택. 한국어 요약을 켰을 때만 |

6. **로컬 PC의 서비스를 먼저 끈다**(`Ctrl+C`). 같은 봇 토큰으로 두 곳에서 돌리면 명령 수신이 충돌하고 알림이 두 번 간다.
7. Deploy 후 로그에서 `fallback channels: [...]`를 확인하고, 관리자 DM으로 "✅ 알림 서비스 시작"이 오는지 본다.

- 배포용 저장소 `main`에 push할 때만 재배포된다. 팀 저장소 `silver`에 올리는 것만으로는 서버가 바뀌지 않는다.
- 구독자·기록은 Volume에 새로 쌓인다. 로컬 `data/alerts.sqlite3`는 옮기지 않아도 된다(팀 그룹은 시작할 때 자동 등록, DM 구독자는 `/start`를 다시 보낸다).
- 재배포 중에는 몇 초간 끊기고, 다시 뜨면 30분 안의 글은 개별로, 그 이전 글은 요약 1건으로 보낸다.
