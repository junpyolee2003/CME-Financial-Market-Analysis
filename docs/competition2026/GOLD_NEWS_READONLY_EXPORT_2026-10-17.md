# Gold NewsItem → CME S3 읽기 전용 JSONL 경로 — GitHub 소스 감사

기준 Gold 업스트림: `gold@63db5c540d0aab64505fc61ce447ce2143c4380a`. 이 문서는 **코드로 확인된 내보내기 가능성**을 설명하며 Gold live PostgreSQL/PGlite에 대한 실제 접근, 기사 라이선스, 운영 지속성 검증이 아니다. 계정 정보/Telegram 세션/쿠키/API키는 전혀 취급하지 않는다. Gold 브랜치는 수정하지 않는다.

## 직접 확인한 코드

- `macro-terminal/prisma/schema.prisma`의 `NewsItem`: `sourceId/externalId/headline/body/publishedAt/receivedAt/classifiedAt/storedAt/pushedAt/assets/categories/countries/direction/eventType/duplicateGroupId/telegramVerified`. 운영 PostgreSQL은 자료를 보관할 수 있게 구현됨.
- `macro-terminal/server/local-store.ts`: 로컬 PGlite `local_events.payload` JSONB 구조, NewsEvent에 다수 NewsItem 포함.
- `macro-terminal/server/repository.ts`: `listEvents()`는 `NewsEvent.items`에 body, source, receivedAt 등 표준 필드를 포함해 반환. 최대 150건/요청, publishedAt cursor 기반. 특정 시각 중복·정정·동시성 때문에 이 API의 페이지 연결만으로 전체 보존 이력을 인증할 수 없다.
- `macro-terminal/app/api/events/route.ts`: `guard(request)` 인증 후 GET으로 `{events:[...NewsEvent]}` 반환. 계정 쿠키를 채팅/CLI 인자로 복사하지 말 것.
- `macro-terminal/scripts/publish-public-news.ts`와 `data/public-news.initial.json`은 별도의 수동 public reference snapshot(최대 30개)이지 뉴스 원문/수신 이력 export가 아님.
- CME `services/trading/bplus/news_bridge/gold.py`는 GoldExport JSONL을 이미 읽으며 출처·본문 해시·PIT 흔적을 검증함. 기본 상태 `live_connected=false`, `RETROSPECTIVE_NOT_PIT_VERIFIED`.

## 안전하게 구현된 변환기

`scripts/export_gold_news_to_bridge.py`는 **이미 권한 있게 내보낸, 로컬에 존재하는** JSON NewsEvent 목록 또는 인증된 `/api/events` 응답 파일을 입력받는다. 신규 파일만 생성하며 원본을 읽기 전용으로 처리한다.

```bash
python scripts/export_gold_news_to_bridge.py --input authorized-gold-events.json --out gold-news-export.jsonl
python -m services.trading.bplus.news_bridge.gold --input gold-news-export.jsonl --asof 2026-10-17T00:00:00Z --output gold-news-research.json
```

- 원시 기사 body는 내보내지 않고 SHA-256만 기록. 이벤트 headline과 분류 데이터는 유지.
- sourceId/WalterBloomberg/FinancialJuice, Telegram message ID, sourceURL, 중복 그룹, 수신·분류 시각을 검사.
- originMode은 무조건 UNKNOWN, revisionHistory는 UNKNOWN_REVISION_HISTORY, revision=0. 따라서 과거 백필, 원문 수정/정정, live first receipt를 새 파일이 증명했다고 오해하지 않는다.
- `--out` 기존 파일 덮어쓰기 금지; input SHA256·output SHA256·건수 등의 JSON receipt를 콘솔에 남김.
- 입력은 샘플/권한 확인된 뉴스 파일만. 스크립트는 DB 로그인·HTTP/Telegram·주문 전송 없음.

## 현재 불가능하거나 미검증된 것

- GitHub checkout에는 실제 운영 DB가 연결되지 않음. 따라서 실제 내보내기 결과 건수 **미확인**이며, 본 도구가 만든 실제 뉴스 건수 **0**.
- Postgres/로컬 DB에서 export할 수 있는 구현은 존재해도 네트워크 권한·DB 실행 여부는 미검증.
- `telegramVerified`는 현재 공개 API `deserialize`에서 전달되지 않음. JSON에 명시되지 않은 필드를 true로 채워서는 안 됨.
- 가공된 본문 해시·출처 ID만으로 Gold live 최초 수신을 증명할 수 없음. 초기에 게시한 글을 나중에 백필했다면 실제 수신은 더 늦을 수 있음.
- JSON export를 real S3 PIT training으로 승격하려면 source identity/라이선스/수신증거/저장 당시 데이터와 변경 이력을 추가 감사하고, 독립 테스트용 데이터 분리와 이벤트 결과 레이블을 검증해야 함.
- 전체 이벤트 기록을 뽑으려면 authorized DB read-only snapshot이 우선. API 페이지는 150한도 및 cursor의 publish-time key collision으로 완전 이관 수단이 아니다.

**상태:** S3 전체 20% / 실제 live-verified-news 0 / S5 독립 OOS0 / execution_permitted=false, G-INT3 BLOCKED.
