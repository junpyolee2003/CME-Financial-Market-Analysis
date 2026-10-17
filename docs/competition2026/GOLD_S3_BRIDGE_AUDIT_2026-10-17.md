# Stage 3: Gold → CME 뉴스 PIT 감사/차단 통합 (2026-10-17)

## GitHub에서 확인한 두 개의 실제 입력 계약

1. **공식 Gold PostgreSQL NewsItem 테이블**: `scripts/export_gold_news_readonly.sql` (기존 구현). 이미 읽기 전용 트랜잭션과 뉴스 원문 SHA-256/검증된 Telegram flag만 추출하도록 구성됐으며, 이번 단계에서 `psql ON_ERROR_STOP`을 추가해 부분/실패 SQL 실행을 성공으로 오인하지 않도록 개선했다. **운영 DB나 텔레그램에 접속하지 않았음.**
2. **Gold API 또는 로컬 PGlite NewsEvent JSON**: `scripts/export_gold_news_to_bridge.py` (지난 작업). API 출력의 본문을 SHA로 바꿔 JSONL 변환; API 페이지네이션 완전성 및 Telegram 인증이 검증됐다고 주장하지 않음.

둘 모두 Gold 브랜치 자체를 수정하지 않는다. DB URL/쿠키/계좌 인증 자료를 채팅으로 보내지 않는다.

## 오늘 추가된 실제 S3 → 연구 RiskGate 검증 연결

`scripts/audit_gold_news_bridge.py`는 이미 *허가받은 로컬* JSONL 파일만 읽는다. 다음을 검사해 안전한 감사 receipt를 출력한다.

- JSONL 크기/행수 상한 및 JSON 형식/출처 ID/증거 필드 검증
- 기존 `GoldArchive`에 전달하여 `available_at` 기준 시점 조회, 뉴스 특징 계산, 다른 본문/동일 revision 충돌 검출
- 각각을 `RETROSPECTIVE_NOT_PIT_VERIFIED`로 유지
- Gold에서 `telegramVerified=true`여도 Telegram 읽음/운영 최초 수신 및 변경 이력까지 증명된 것은 아님
- 4개 S0/S1/S2/S3 입력이 필요한 `w3.shadow.input_gate`에 실제 S3 메타데이터를 연결하되 `pit_verified=false`로 고정. 결과는 **NO_TRADE/FLAT/quantity0/execution_permitted=false**, 실제 주문0
- 데이터 건수, 무결성 해시, PIT 후보/검역 건수, 차단 사유 등만 receipt에 기록. 기사 body, 인증 토큰, 외부 주문은 기록하지 않음.

### 사용법 (실제 입력 파일은 미제공·미실행)

```bash
# 이미 승인된 Gold JSONL 파일에서만 수행 (원본 파일 변경 없음)
python scripts/audit_gold_news_bridge.py \
  --input /path/to/authorized-gold-news.jsonl \
  --asof 2026-10-17T09:00:10Z \
  --out /path/to/new-s3-audit.json
```

API NewsEvent JSON은 먼저 `scripts/export_gold_news_to_bridge.py`를 사용한다. PostgreSQL 직접 SQL JSONL은 중간 변환 불필요. 출력 경로는 반드시 새 파일을 사용한다. 이 작업에 쓰는 임의의 합성 QA 데이터는 실제 뉴스를 획득한 것으로 기록하지 않는다.

## Stage 100%로 볼 수 없는 근거

- 현재 GitHub에 인증된 Gold **실제 뉴스 메시지/최초 수신 0건**. 실제 운영 DB 접근/기록·라이선스·정정 체인·수집기 health 없음.
- 그룹 ID의 발표 당일 최종 버전은 사후 변경될 수 있으므로 엄밀한 historical as-of dedupe 증거가 아니라 연구 후보로만 취급.
- 실제 처리 후에도 첫 수신/출처 권리/PIT 재현/합법적인 원문 활용 및 전문 검수 NLP 평가가 필요하다.
- 10/19 대회 자동 주문 금지. 승인 모델0, 독립 OOS0, S3 전체20%, G-INT3 BLOCKED, 59.5% weighted.

**Source**: Gold pinned commit `63db5c540d0aab64505fc61ce447ce2143c4380a`, CME Beta research Draft PR #4.
