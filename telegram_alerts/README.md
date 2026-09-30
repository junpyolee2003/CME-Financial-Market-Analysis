# 텔레그램 시장 속보 알림

공개 속보 채널 5개(financialjuice, marketfeed, WalterBloomberg, TheKobeissiLetter, investinglivenews)의 새 글을 받아, 중복을 합친 뒤 팀 텔레그램 그룹으로 수 초 안에 보낸다. 선물 모의투자 대회(CL, NG, NQ, GC, SI)용이다.

```
[Telethon 유저 세션: 읽기] → 정규화 → 중복 제거 → 포맷 → [발송 큐·속도 제한] → [Bot API: 보내기]
```

읽기는 사용자 계정 세션, 보내기는 봇으로 나눈다. 봇은 자신이 멤버가 아닌 채널의 글을 읽을 수 없기 때문이다. 코드는 소스 채널에 가입·게시·반응하지 않는다.

## 진행 단계

- [x] 1단계: 수집 → 중복 제거 → 팀 그룹 발송, dry-run
- [ ] 2단계: 상품 태깅, 우선순위, 봇 명령어, DM 구독
- [ ] 3단계: 웹 미리보기 fallback, 헬스체크, 이벤트 캘린더, 번역, Docker

## 최초 설정

1. **API_ID / API_HASH**: [my.telegram.org](https://my.telegram.org) → API development tools에서 발급해 `.env`에 넣는다.
2. **봇**: 텔레그램에서 @BotFather → `/newbot`으로 봇을 만들고 토큰을 `BOT_TOKEN`에 넣는다.
3. **세션 발급**: 아래를 직접 실행한다. 전화번호와 인증 코드는 본인이 입력한다. 출력된 문자열을 `SESSION_STRING`에 넣는다. 이 문자열은 계정 전체 권한이므로 공유·커밋하지 않는다.
   ```powershell
   .\.venv\Scripts\python.exe -m src.login
   ```
4. **소스 채널 가입**: 세션을 만든 계정으로 텔레그램 앱에서 5개 채널에 **직접 가입**한다. 텔레그램은 가입한 채널의 새 글만 실시간으로 보내 준다. 가입하지 않은 채널은 시작할 때 관리자에게 경고가 간다.
5. **팀 그룹**: 봇을 팀 비공개 그룹에 추가하고, 그룹 chat_id(음수)를 `TEAM_CHAT_ID`에 넣는다. chat_id는 그룹에 @RawDataBot 등을 잠시 초대해 확인할 수 있다.
6. **관리자**: 본인 개인 chat_id를 `ADMIN_CHAT_ID`에 넣고, 봇에게 먼저 `/start`를 보낸다(봇은 먼저 말을 건 사용자에게만 DM을 보낼 수 있다).
7. 팀원 DM 구독은 2단계에서 추가된다.

## 설치와 실행 (Windows PowerShell)

```powershell
cd telegram_alerts
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env   # 값 채우기

# 텔레그램 없이 파이프라인 확인
.\.venv\Scripts\python.exe -m src.main --dry-run --replay tests\fixtures\samples.jsonl
# 실제 수집, 발송 대신 콘솔 출력
.\.venv\Scripts\python.exe -m src.main --dry-run
# 운영
.\.venv\Scripts\python.exe -m src.main
# 테스트
.\.venv\Scripts\python.exe -m pytest -q
```

## 동작 규칙 (1단계)

- **중복 제거**: 최근 10분 안의 글과 정규화 텍스트의 `token_set_ratio ≥ 88`이면서, 숫자 집합이 같고, 둘 다 실제 발표치(actual)이거나 둘 다 아닐 때만 같은 뉴스로 본다. 단어 수가 0.6배 미만으로 차이 나면(짧은 발언 vs 여러 발언 요약) 합치지 않는다. 중복이면 새로 보내지 않고 기존 알림을 수정해 `출처: financialjuice, marketfeed(+14s)`를 붙인다. 같은 채널의 재게시는 수정하지 않는다.
- **알림 형식**: 굵은 헤드라인, 본문(700자 초과 시 잘라서 원문 링크), `채널 · 시각 KST · 지연 · 원문`. 채널 서명(`|FJ`, `$MACRO`, `(@WalterBloomberg)`, 끝의 `...`)은 표시에서 뺀다. 사진은 텍스트 알림을 먼저 보낸 뒤 그 알림에 답장으로 붙인다(사진 다운로드가 알림을 늦추지 않도록).
- **지연**: 채널 게시 시각(`message.date`, 초 단위)부터 알림 생성까지를 표시한다. 수신·처리·발송 단계별 ms와 발송 완료까지의 총 지연은 `delivery_log` 테이블에 남긴다.
- **속도 제한**: 그룹당 분당 20건, 전체 초당 30건. 넘치면 5초 단위로 묶어 한 메시지로 보낸다. 429를 받으면 `retry_after`만큼 기다린 뒤 재시도하고, 최종 실패는 `dead_letter`에 남긴다.
- **재시작**: 채널별 `last_message_id` 이후 글을 따라잡는다. 최근 30분 글은 개별 발송, 더 오래된 글은 요약 1건. 처음 실행할 때는 과거 글을 보내지 않고 현재 시점부터 시작한다.

설정은 `config/settings.yaml`(채널 목록, 임계값, 속도 제한), 비밀값은 `.env`에만 둔다.
