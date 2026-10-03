# 대시보드 데이터 출처와 확인 범위

2026-10-03 Pass A 실제 수집 결과는 `analysis/integration/part8_1/provider_runtime_audit.json`과 `future_calendar_source_audit.json`에 기록합니다. 비밀키는 포함하지 않습니다. 현재 관측 갱신은 연구 학습·전망 갱신이 아니며, 동결 Part 6C / Part 7 결과와 분리됩니다.

## 실제 검증한 연결

| 계층 | 확인한 출처 | 제한 |
|---|---|---|
| 미래 경제 일정 | FRED release/dates: CPI/근원 CPI, PPI, PCE/근원 PCE, 고용/실업률, GDP, 소매판매, 산업생산, 실업수당 | 게시된 날짜만 사용, 원기관 발표 시각을 추정하지 않음. FRED release 101의 일별 나열을 FOMC 회의로 사용하지 않음 |
| 에너지 일정 | EIA Weekly Petroleum Status 공식 주간 규칙 + 해당 연도 휴일 예외 표 | 원유·휘발유·정제유 공동 발표. 예외표가 없는 연도는 검증 불가 |
| 가스 일정 | EIA Upcoming Releases 공식 목요일 10:30 Eastern 규칙 | 휴일 예외표 접근 불가로 미국 연방 공휴일이 있는 주 전체 제외. 부분 범위임 |
| 포지셔닝 일정 | CFTC 공식 2026 Release Schedule | 발표 날짜/15:30 Eastern 명시. 공식 일정 자체가 잠정이며 변경 가능 |
| 현재 관측 | FRED 33계열(DGS2/DGS10/VIXCLS/VXNCLS 포함), EIA 11계열, CFTC 5자산 | 관측일과 수집시각 분리. 성공 수집은 실시간 보증 아님 |
| 보조 달러지수 | Yahoo DX-Y.NYB 일봉 | 완료된 뉴욕 날짜만 사용. 보조 EOD 지수이며 CME 계약 시세 아님 |

네 가지 일정 소스 계층에서 이번 수집 당시 미래 행 74개를 확인했습니다. 실제 API는 역사 발표와 병합·중복 제거하며, 시간 경과에 따라 예정/신선도 상태가 바뀝니다. 추적된 일정 스냅샷은 새 복제에서 마지막 검증 자료를 제공할 뿐, 해당 PC의 성공 연결을 증명하지 않습니다. 48시간 이후 STALE이며 상단 다음 이벤트 후보에서 제외합니다.

## 항상 보존하는 전체 분류

동결 `config/part6_event_registry_v1.yaml`의 전체 세부 유형을 읽기 전용으로 재사용하고 Pass A 명시 유형을 추가합니다. 선거 결과/의회 구성, 입법 단계, 재정·통상·제재·규제 세부 유형을 포함한 8개 상위 분류 아래 106개 세부 범위가 API `taxonomy_coverage`에 유지됩니다. 거시/통화정책/에너지/COT/기업실적/선물·옵션 외에 다음을 명시적으로 보존합니다.

- OPEC 및 OPEC+ 공식 회의/일정
- 미국 선거, 입법 절차와 의회 표결
- 예산·셧다운·부채한도 기한
- 관세 및 제재 발효일
- 행정명령·규제 발효일
- 공식 휴전, 공급 차질, 기타 객관적으로 확인된 지정학 사건

OPEC, FEC, Congress.gov, Treasury, USTR, OFAC, White House, Federal Register, UN, DOE를 소스 감사에 등록했습니다. 이번 클라우드에서는 접근 오류로 검증하지 못했습니다. `COVERAGE_UNAVAILABLE`과 소스 `SOURCE_ERROR`가 명시되며 빈 이벤트를 '사건 없음'으로 해석하지 않습니다. 공개 페이지의 단순 게시일은 발효일이나 향후 일정으로 바꾸지 않습니다. 구조화된 공식 일정/발효 필드만 허용하며, 실제 페이지 형식이 지원되지 않으면 검증 실패로 유지합니다. 정치 정체성에 따른 방향이나 선거 확률은 없습니다.

BLS, BEA, Federal Reserve, Census, DOL, CME 직접 일정도 이번 네트워크에서 접근되지 않았습니다. 관련 파서는 시험 자료로만 검증됐으며 실제 공급자 준비 완료로 표시하지 않습니다. 연준 회의·성명·의사록·연설과 표준/마이크로 계약 만기·옵션 만기·최초통지·최종거래·공식 롤 기간은 날짜를 생성하지 않습니다. 공식 시간대 없는 CME 날짜는 날짜만 유지합니다.

Finnhub 키, SEC 식별자, Alpha Vantage/BEA/BLS/Census/EODHD 키는 구성되지 않았습니다. Finnhub 실적과 SEC 갱신은 미연결입니다. 불필요한 대체 공급자 호출은 하지 않습니다. ISM 제조업/서비스업은 미연결이며 임의 값이 없습니다. CBOE 직접 다운로드도 실패했으며 VIX/VXN은 검증된 FRED 공개 계열로 연결했습니다. 실제 CME/CQG 계약 시세·옵션은 라이선스/권한 미연결이며 NULL을 유지합니다. ETF 옵션으로 대체하지 않습니다.

## 시간·운영 규칙

시간대가 있는 공식 timestamp만 KST로 변환합니다. 날짜만 알면 `scheduled_at=null`; 실적의 BMO/AMC/세션 중은 시간 추정 없이 표시합니다. `announced_at`, `available_at`, `effective_at`, `result_available_at`은 별개입니다. `available_at`은 이번 시스템이 검증 자료를 받은 시각이며 연구 PIT 신호로 사용하지 않습니다. 컨센서스/미래 actual/revised/surprise는 NULL입니다.

소스별 fetch 시각, 공개 URL/식별자, 원본문서 SHA256, 마지막 성공, 마지막 시도, 안전한 오류, 다음 시도 주기를 기록합니다. 비밀이 포함될 수 있는 예외 메시지나 요청 쿼리를 저장하지 않습니다. 일정/보조지수/FRED는 6시간, EIA/CFTC/SEC는 24시간입니다. 서로 다른 공급자는 독립 실행하며 실패 시 마지막 성공 자료를 보존합니다. 스케줄 신선도와 실제 관측 날짜는 따로 표시합니다.
