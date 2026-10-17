# Work 4 prep — Gold 실제 Telegram 뉴스 로컬 내보내기 / WSL2 호스트

## 최신 기준
Work3 report at `9ccf8a6`; CI 4/4. Gate 18/25, S0 3/5, S1 3/5, S2 5/5, S3 3/5, S4 4/5. 보호된 Draft PR #4와 `gold` 브랜치는 병합·수정하지 않는다.

## Gold: 이미 존재하는 원천 경로
`gold@63db5c5`의 `macro-terminal/ingestion/worker.py`는 Telethon/MTProto로 WalterBloomberg·FinancialJuice 채널을 수신하고, 로컬 PGlite `local_events.payload` 또는 운영 Prisma/PostgreSQL `NewsItem`에 분류된 이벤트를 저장한다. 텔레그램 BOT은 `server/notifications.ts`에서 **알림 발신용**이다. 이 알림을 다시 읽는 방식은 본문/원래 receivedAt/정정 정보의 품질을 잃으므로 우선하지 않는다.

### 경로 A (권장): 승인된 Gold PostgreSQL 읽기 전용
이미 구현된 `scripts/export_gold_news_readonly.sql`은 `NewsItem`의 body는 빼고 SHA256만 포함한 metadata JSONL을 낸다. DB 사용 권한을 가진 Gold 운영자만 실행. `--no-psqlrc` 옵션을 쓰고 **키, 세션, DB URL을 대화·GitHub에 출력/업로드하지 않는다**. 이 내보내기는 관측된 Gold 기록이지 실시간 첫 수신/완전한 수정 이력을 증명하지 않는다.

### 경로 B: Gold 웹 화면에서 이미 로그인·접근 승인된 본인이 직접 내보내기
Gold에서 보호된 `/api/events`는 같은 출처 인증 세션으로 응답하며 최대 150건이다. `scripts/work4_gold_local_browser_export.js`는 본인이 코드를 검토한 다음 **Gold 대시보드의 개발자 도구 콘솔에서 명시적으로 실행**하는 보조 스크립트다. 같은 출처 보호 GET 1회, 본문은 브라우저 내부 SHA256 후 버림, 파일은 로컬 `gold_news_metadata_<UTC>.jsonl`로 다운로드한다. 쿠키/토큰, Telegram session, body, 기사 외부전송, DB 수정, 주문 없음. URL을 직접 복사해 공개 웹에 게시하지 않는다.

실행은 Gold 브라우저 페이지(예: 인증된 `/news-debug`)에서만 가능하다. 코드를 임의 사이트에 실행하지 않는다. **로컬 HTTP 또는 HTTPS Gold 서비스에서만** 허용한다. 로그인 만료/동일 출처 오류/메시지 ID·소스 URL 불일치/본문 없음 등은 실패하도록 만들었다. `events.length=150`은 더 오래된 뉴스 존재 가능성을 뜻하며 **전체 원장 내보내기와 다르다**. public-news snapshot은 운영 NewsItem이 아니므로 사용하지 않는다.

### CME 쪽 연결 (원본 기사 본문 없는 메타데이터 JSONL)
CME 프로젝트의 `scripts/audit_gold_news_bridge.py`와 `scripts/run_work3_news.py`는 기존 포맷을 그대로 받아들이도록 되어 있다. 다만 실제 Gold 서비스가 demo 모드로 실행됐다면 파일을 '실제 뉴스'로 승인하면 안 되고, 받은 JSONL의 provenance를 추가 확인해야 한다.

로컬 QA, 외부 네트워크 0회:
```powershell
python scripts/audit_gold_news_bridge.py --input "C:\\<your_private_Gold_export>\\gold_news_metadata_UTC.jsonl" --asof 2026-10-18T00:00:00Z --out "data/runtime/competition2026/gold_s3_audit_NEW.json"
```
여기서 `--asof`는 실제 분석 UTC로 변경, `--out`은 매번 신규 파일. 코드는 편집·주문하지 않고 `NO_TRADE` 고정. 결과에서 records/rejected/revision/PIT를 확인한 뒤 뉴스 민감 필드 포함 여부를 검토하고, 사용자 승인된 최소 metadata/receipt만 Work에 첨부한다. `telegramVerified`가 빠진 Gold API 응답은 자동 true로 채우지 않는다.

## WSL2 운영 호스트 (Gold와 별도)
Gold 내보내기는 S3 실증 입력의 선행 단계이고, S4는 독립 저장소 검증이다. Work의 overlay 컨테이너에서 영속 ext4를 증명할 수 없다. 사용자의 Windows에서 WSL2를 준비한 뒤 내부 홈의 **별도 QA 경로**를 선택한다.

```powershell
wsl --list --verbose
```
그리고 WSL의 Linux shell에서:
```bash
findmnt -T "$HOME" -o TARGET,FSTYPE,SOURCE
```
`ext4` 및 WSL2임을 먼저 확인한 뒤, 이미 있는 `scripts/work3_host_acceptance.py`를 Work3 README 순서로 실행한다. 실제 24h 경과/재부팅 복구와 Goal G_INT3 승인 여부는 서로 별개다. 현재까지는 S4 원격 24h PASS=0.

## 안전한 다음 Work
먼저 Gold 뉴스 자료의 실제 저장 위치/원본 카운트를 사용자 로컬에서 확인하고, 허가된 metadata-only JSONL을 기존 CME S3 어댑터로 정규화·수치·시간·뉴스 반응 QA한다. Gold 브랜치·계정/봇/세션을 쓰지 말고 API 폴링 없이 1회 로컬 export로 시작. S2 재학습 금지. S0→S1 순서의 공식시계/매크로 게이트를 보존하며 S3→S4를 계속한다. `execution_permitted=false`, approved model/strategy0, G_INT3 BLOCKED 고정.
