# 2축 / 1단계 — LS DEMO MNQ 실제 1분봉 수집·축적 (2026-10-15)

## 개발 상태

읽기 전용 LS DEMO \`o3103\` 수집기를 \`services/trading/ls_mnq_history.py\`로 추가했다.
기존 \`o3103\` 단건 조회에서 시작해 \`cts_date\` / \`cts_time\` 페이지 커서,
응답 헤더 \`tr_cont\` / \`tr_cont_key\`, 초당 1회 제한을 고려한 **최대 25페이지
상한** 및 보수적 1.1초 간격으로 수집한다. 최초 실행은 **3페이지 × 요청 180건
상한**으로 범위를 확인한다. 페이지 수 × 요청 건수가 실제 확보 건수를 보장하지
않으며, 공식 과거 제공 한도를 알기 전에는 '과거 전체 수집'으로 표시하지 않는다.

이 수집기는 계좌·주문·취소·정정·포지션 TR에 접근하지 않는다. **반드시
\`LS_DEMO_APP_KEY\` / \`LS_DEMO_APP_SECRET\`만 사용**한다. 실제 키, 토큰,
계좌번호, 응답 원문은 GitHub/CLI 출력에 저장하지 않는다.

## Windows 실행 — 기존 프로젝트 PowerShell, 대시보드는 그대로 유지

\`\`\`powershell
git fetch origin
git pull --ff-only origin competition-mnq-2026
.\.venv\Scripts\python.exe -m pytest tests/trading/test_ls_mnq_history.py -q
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_history --max-pages 3
.\.venv\Scripts\python.exe -m services.trading.ls_mnq_history --inspect-only
\`\`\`

일단 \`--max-pages 3\`의 **민감정보가 없는 JSON 요약만** 확인한다.
실제 연속조회가 성공하고 커서가 일관적으로 이전 시점으로 이동하는 것이
검증되면 \`--max-pages 10\` (최대 25)으로 확대할 수 있다. 오류가 발생하면
무리하게 반복하지 말고 오류 코드로 원인을 분류한다. 키를 출력하거나 공유하지 않는다.

원본 보존 장소: \`data/runtime/competition2026/ls_mnq_history_staging.sqlite3\`
(Git에 추적되지 않는 로컬 운영 데이터). 동일 봉의 중복조회는 건수만 계수하고,
가격 변경/충돌을 만나면 해당 페이지 전체를 롤백해 과거 기록을 보존한다.
계약 월물별·1분 주기별로 분리하고, OHLC 유효성, MNQ 0.25 틱, 정수 거래량,
타임스탬프·커서 형식, 중복·역방향 페이지 이동을 검증한다.

## 절대 승격 금지: 현지 시각의 의미가 아직 확인되지 않음

공식 \`o3103\` 응답 \`date\`/\`time\`은 **현지시간**이라고 기재된다.
\`timediff\`가 들어오더라도 다음을 확인하기 전에는 **UTC로 변환하거나
BarArchive에 \`BAR_CLOSE_UTC\`로 저장하지 않는다**:

1. 거래소/서버에서 '현지'의 정확한 IANA 시간대, \`timediff\` 정의와 DST 경계;
2. \`o3103\` 시간의 봉 시작 vs 봉 종료 의미, 부분·미완성 봉 포함 여부;
3. 주말·일중 휴장/조기마감·서머타임·거래량 정의와 데이터 결측 여부;
4. 실제 MNQ 분봉의 최초/최종 시각, 요청 커서의 움직임, 저장 데이터 길이;
5. 전월물 연속조회/만기 구분과 월물별 롤 절차, 누락일·재발표 수정 처리.

그래서 파일의 표시 상태는 항상 \`STAGED_UNVERIFIED_TIME_BASIS\`,
\`research_ready=false\`, \`execution_permitted=false\`다. 이것은
**실제 LS 모의 API 데이터의 영속 staging**일 뿐 백테스트/학습 입력 자격이
아직 없다는 뜻이다. 검증 후에만 기존 \`services/trading/data.py\`의
\`DatasetIdentity\`, \`BarArchive\`, \`aggregate_1m\` 인터페이스로
UTC 완료 봉 변환 및 5·15분, 1시간 집계를 후속 구현한다.
현재 \`aggregate_1m\`은 5분봉만 지원하므로 15분·1시간봉은 확장 필요.

## 수집 범위 품질 판정 / 다음 단계로 넘어가는 조건

- DEMO OAuth 성공, 정확한 MNQ 월물 확인, \`o3103\` 반환 시계열 조회.
- 3페이지 이상 실제로 연속조회 가능한지, 제공 가능한 가장 오래된 분봉
  시점이 어디인지 **실제 반환값**으로 기록.
- 같은 페이지 재수집 시 동일 데이터(또는 출처별 리비전)를 보존하고,
  커서 반복·미진전·과도한 응답 등에는 중단.
- 시간대·완료 봉 의미·세션 캘린더를 검증한 뒤 UTC 입력을 버전 고정;
  이후 거래비용·계약 월물 변경을 반영한 워크포워드 연구.
- 서버가 180개 이상 과거 데이터 반환을 거부하거나 너무 짧으면 LS의
  별도 역사 조회/제공 범위, 추가 데이터 공급자와 라이선스를 검토.
  Yahoo NQ=F / Binance QQQUSDT를 실제 MNQ로 가정하지 않는다.

데이터가 충분하지 않으면 연구 결과는 \`NOT_VALIDATED\` / \`NO_TRADE\`를
유지한다. **10월 19일 개막 전 DEMO 주문/취소/정정은 금지**하고,
개막 이후에도 별도 확인·명시적 활성화 동의 없이는 주문할 수 없다.

참조: LS증권 OpenAPI 해외선물 차트 \`o3103\`, 공식 TR 가이드
\`https://openapi.ls-sec.co.kr/apiservice\`. 호출 제한 1/s,
\`cts_date\`/\`cts_time\` 및 \`o3103OutBlock1\` 응답 확인.
