# 2026-10-18 Gold 연결 밑작업 및 Work4 일괄 지시서

## 현재 상태와 수정된 우선순위
Work3 실제 HEAD `9ccf8a6` / GitHub CI 4/4 / 공식 S0~S4 **18/25**, S0=3/5 S1=3/5 S2=5/5 S3=3/5 S4=4/5, G_INT3=BLOCKED. 사용자 PC에는 LS 모의 API (이미 NQ3600+MNQ360), Windows Ubuntu24.04 WSL2, **홈 ext4 /dev/sdd** 및 Python3.12.3이 실물로 확인돼 있다. Gold 뉴스 서버는 팀원 운영, 사용자에게 텔레그램 BOT 알림은 수신되지만 Gold 운영 DB/웹 접근은 아직 확인되지 않았다. 새벽에 팀원 협조를 필수 선행 조건으로 두지 않는다.

**밑작업 우선순위는 S3 Gold 뉴스 연결 > Work4 통합 프롬프트 > S4 로컬 QA**다. S4는 이미 설치·ext4 확인을 완료했지만, 120초 smoke나 24시간 soak는 아직 실행 결과가 없다.

## Gold 경로별 준비
- **A. 운영 원본 권한 확보 시 (최선):** Gold 기존 `NewsItem`/PostgreSQL `scripts/export_gold_news_readonly.sql` 또는 허가된 Gold 대시보드 `scripts/work4_gold_local_browser_export.js`. 원본 본문은 해시만 남김. 이미 CME `audit_gold_news_bridge.py` / `run_work3_news.py`가 존재. Gold `TelegramBotAlert.send`는 발신이지 원본 수신이 아니다. 서버 접근 없으면 실증 불가로 정직하게 표기.
- **B. 팀원 서버에 접근 못할 때 (별도 근거):** **사용자 본인 Telegram Desktop 단일 채팅 내보내기** `result.json`을 오프라인에서 처리할 수 있도록 `scripts/work4_telegram_alert_export.py`, `services/trading/bplus/news_bridge/telegram_alert_relay.py`를 준비함. 채팅 제목은 `--expected-chat`으로만 확인하고 출력하지 않음. 메시지 원문/전달 채팅 이름/전화번호/세션/비밀키는 출력·전송하지 않음; 본문 SHA, Gold 봇 점수·신뢰도, 공개된 WalterBloomberg/FinancialJuice URL, Telegram 플랫폼 게시시각만 보존. **실제 최초 수신 시각으로는 로컬 변환 시점만 허용**, 텔레그램 게시 시각이나 과거 뉴스 발행시각을 Gold 원천 첫 수신으로 승격하지 않음. 이 경로는 알림이 존재한다는 보조 연구 증거이지 Gold `NewsItem`의 실제 운영 수집·정정 이력이나 S3의 2개 미완료 게이트를 통과시키지 않는다.
- C. Gold 실제 DB 사용 가능할 때만 S3 게시/수신/수정 빈티지를 인증한다. 뉴스와 LS MNQ 분봉 시간대가 겹치는 실제 사례가 없다면 실측 가격반응은 0으로 남긴다.

Telegram Desktop에서 해당 알림 **하나의 채팅만** 사용자 본인이 `Export chat history` → JSON 형태로 내보낸 경우 (휴대폰 화면 캡처만으로는 원본 플랫폼 timestamp가 불완전할 수 있음):
```powershell
python scripts/work4_telegram_alert_export.py --input "C:\\path\\to\\result.json" --expected-chat "본인이_선택한_채팅명" --out "data/runtime/competition2026/work4_gold_alert_metadata_NEW.jsonl" --receipt "data/runtime/competition2026/work4_gold_alert_receipt_NEW.json"
```
이 경로는 오프라인이고 사용자가 먼저 명시적으로 파일을 생성해야 작동한다. JSON에는 다른 연락처·전화번호가 있을 수 있으므로 원본 `result.json`을 채팅/GitHub/Work에 올리지 않는다. 실패하면 에러만 공유, 새 export를 강요하지 말 것.

## Work4: 오늘 실행 가능한 작업 일괄 완료 (실증과 외부의존성을 분리)
GitHub 최신 `axis-s0-s5-evidence-hardening-20261017` / Draft PR#4 기준. 먼저 이 문서와 Work3 최종 `docs/competition2026/WORK3_7_GATE_CLOSEOUT_2026-10-17.md`, `docs/competition2026/s04/acceptance_results.json` 읽기. 다음을 **연속으로** 구현·테스트·커밋하고 CI 통과할 것.

1. **S0 (3/5→목표 5/5):** 이미 수집된 LS NQ/MNQ 원본 재수집/ML 재학습 금지. 공식 NQ 월물 체인/제품·날짜별 CME 세션, 매크로 원 발표 vs 수정본 및 최초 수신 정보의 공식 근거를 최대한 확보하고 as-of 차단. 과거 백필을 첫 수신 증거로 보지 않는다.
2. **S1 (3/5→목표 5/5):** LS 해외선물 `o3103` 현지시각·`timediff=-14`의 공식 정의/봉 라벨, DST·특별세션·월물 실제 대조. 공적 증명 없으면 코드만 통과해도 PASS로 기록하지 않는다.
3. **S2 (5/5 유지):** 모델 12개 / 144개 모델파일·55,800 예측·기존 성과 재실행 금지, 기존 연구 공학 PASS 보존.
4. **S3 (3/5→목표 5/5):** Gold 읽기 전용 출처 연계. 실제 서버 허가된 자료가 전달되면 `NewsItem` 브리지·뉴스 숫자 추출·중복·정정·시간·MNQ 1/5/15/30/60분 반응을 검사. 없다면 위 **Telegram 봇 알림 relay는 메타데이터 보조 증거로만 별도 검증**하고 미래 Gold 직접수신 어댑터/스키마·fixture QA 개발, 실제 운영 PASS 주장 금지. 팀원 서버 권한 요청·DB 연결·텔레그램 로그인 및 세션 유출 금지.
5. **S4 (4/5→목표 5/5):** 사용자의 WSL2 홈 ext4 `/dev/sdd`를 기준으로 기존 `scripts/work3_host_acceptance.py` 재사용. 사용자 승인된 로컬 QA에서만 120초 smoke, W2/W3 crash matrix, 별도 24시간 soak **시작**; 24시간 PASS는 실제 86400초 이후에만 가능. 클라우드 overlay를 대체로 주장하지 않는다. 기존 Windows 작업트리/원장/.env 불변.
6. **ProgramGarden 이관:** Work3의 3개 잠금 NO_TRADE workflow, SDK2.6.5 동등성 기록, Windows desktop import 안내, 실제 import 검증은 사용자 PC에서만. 브로커/모의 주문/계좌/유료 서비스 접근 금지, 자동 활성화 금지.
7. **최종 25개 게이트 감사·GitHub:** 원본SHA·증거·CI·단계별 before/after 명세, 최종 4/4 CI, 로컬용 최소 실행 명령어와 비차단 이관 패키지. `execution_permitted=false`, `approved_models=approved_strategies=0`, `G_INT3=BLOCKED` 유지.

`S0~S4=25/25`는 개발 목표이나, 실제 서버·LS 공식 정의·시점 원장·24시간 실측 없이 수치를 억지로 100%로 만들지 않는다. 한 번의 Work에서 즉시 처리 가능한 개발·CI·로컬 사용 절차를 최대한 끝내고, 남은 **실증만** 고정 리스트로 분리한다. Work 크레딧이 제한되어 있으므로 동일 데이터 수집/재학습/CI 폴링 중복 금지.
