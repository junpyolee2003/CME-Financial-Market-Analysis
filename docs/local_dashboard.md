# 로컬 시장·레짐 대시보드

바탕화면의 **CME 시장 대시보드**를 실행한다. 서버는 127.0.0.1에만 열리고 기본 포트는 8510이다. 이미 실행 중이면 같은 서버를 재사용한다. 브라우저 탭을 닫아도 서버는 유지되며, 데이터 상태 화면에서 종료할 수 있다. 다른 프로그램이 포트를 쓰면 8511–8519 중 빈 포트를 선택한다.

## 실행과 설정

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dashboard.txt
.\.venv\Scripts\python.exe scripts/refresh_dashboard.py --prepare-only
.\.venv\Scripts\pythonw.exe scripts/launch_dashboard.py
.\scripts\install_dashboard_shortcut.ps1
```

갱신은 화면의 **데이터 갱신** 또는 아래 명령으로 실행한다. 화면을 열거나 필터를 바꿀 때 API를 호출하지 않는다. 동시 갱신은 OS 파일 잠금으로 막는다.

```powershell
.\.venv\Scripts\python.exe scripts/refresh_dashboard.py --as-of 2026-09-28
.\.venv\Scripts\python.exe scripts/refresh_dashboard.py --as-of 2026-09-28 --full
.\.venv\Scripts\python.exe scripts/launch_dashboard.py --stop
```

`config/dashboard.yaml`에서 지표·단위·출처·지연 허용치·수집 프로젝트 경로를 설정한다. 비밀값은 `.env`에만 둔다. 기본적으로 이 저장소의 `.env`를 먼저, `../CME Investment/.env`를 다음으로 읽는다. 필요한 키는 FRED_API_KEY와 EODHD_API_KEY다. 원래 수집 프로젝트와 data/raw/manual의 파일은 읽기만 한다.

## 화면

- 종합: HY OAS, HYG/LQD, 10Y−2Y, DXY, RSP/SPY, VIX/VIX3M 여섯 지표와 레짐 카드.
- 금리·커브, 환율, 신용·시장 내부, 변동성, 시장 가격, 매크로: 분야별 시계열과 즐겨찾기.
- 지표 행 또는 ‘설명·차트 열기’: 한국어 설명, 원천 정의·단위·계절조정, 기간 선택, 관련 지표의 100 기준 비교, CSV 다운로드, 레짐 배경색.
- 금리·커브: 각 만기의 공통 관측일을 기준으로 현재·1주 전·1개월 전 수익률곡선.
- 레짐: 통합·통계·경제 엔진의 시간별 상태와 성장·물가·금융긴축 점수, 신뢰도, 사용 입력.
- 데이터 상태: 관측일·수집일·실패 원인·ALFRED 발표일·실행 기록, ISM 갱신 방법.

## 자료와 계산

47개 원천 시계열과 3개 비율을 표시한다. 모델 입력은 종전 31개로 고정한다. 화면에 추가된 신용·환율·ETF 지표를 모델에 임의 투입하지 않는다.

- FRED: 공식 series API에서 코드·빈도·단위를 확인한 뒤 관측을 받는다. API 빈티지 날짜는 요청 기준일과 미국 현지 날짜 중 이른 날짜로 제한한다.
- Cboe: VIX, VIX3M, SKEW 공식 CSV. VIX 운영 공급원은 FRED 배포 지연(이번 점검에서 9/22까지)에 대응해 Cboe로 명시적으로 선택했다. 동결 모델 학습 데이터는 기존 FRED 값을 그대로 사용한다.
- Yahoo: DXY, 연속선물 7개, HYG/LQD/RSP/SPY. ETF는 분할·배당 조정가격을 기본으로 하며 매번 전체 조정 이력을 함께 갱신한다. 다른 Yahoo 시리즈는 14일 겹침 갱신, --full이면 전체 이력이다. 연속선물은 롤 보정이 불명확하며 정산가·월물별 가격을 대체하지 않는다.
- MOVE: EODHD MOVE.INDX. 키 또는 해당 구독 권한이 없으면 실패를 표시하고 새 레짐을 차단한다. 동결 이력과 운영 공급원이 다른 점을 보존한다.
- ISM: 기존 수동 원본과 data/manual/pmi_manual_updates.csv. 미국 영업일 기준 예상 기준월이 없으면 stale/manual_update_required. 원본은 덮어쓰지 않는다.
- ALFRED: 기존 발표일 대상 11개에 실제 모델 수준 계열 CPIAUCNS, CPILFENS, PPIFID, PPICOR, GDP를 더한 16개. 모든 빈티지와 발표일 달력을 매번 갱신한다.

시장 일봉은 수집 시점 미국 당일 날짜 행을 제외한다(마감 후라도 다음 미국 날짜부터 반영하는 보수적 규칙). 일간은 직전 유효 관측, 주간은 마지막 관측일 7일 전 이하의 가장 가까운 값과 비교한다. 비교일과의 간격이 4일을 넘으면 변화를 숨긴다. 월간·분기 자료에는 일간·주간 변화를 만들지 않는다. 금리·스프레드는 1%p=100bp, 지수·환율은 %, 비율은 절대 차이다. 음수·0 가격을 통과하는 수익률은 숨긴다.

백분위는 마지막 관측일 직전 1년의 `(작은 값 수 + 동일 값 수/2)/관측 수*100`이며 일별 180개 이상에서만 제공한다. 스트레스 방향 백분위는 명시된 지표에만 적용하고 원값 백분위와 구분한다. 비율은 같은 날짜의 두 값을 내부 결합하며 보간하지 않는다. HYG/LQD는 듀레이션 영향이 있는 프록시, RSP/SPY는 상승 종목 수가 아닌 동일가중 상대성과, VIX/VIX3M은 선물 커브가 아닌 30일·3개월 내재변동성 비율이다.

## 모델 무결성과 날짜

종전 운영 부트스트랩에서 누락됐던 macro_target_series 동결 덮어쓰기를 결측 행까지 복원했다. 2026-09-23 원래 레짐·점수(최종 신뢰도 약 0.166199)를 검증한 후에만 새 계산을 진행한다. 기존 중간 CSV가 존재해도 메모리에서 정확한 덮어쓰기를 적용한다.

매 실행 시 고정된 2009-11~2025-12 특징 행렬과 194개·11차원 학습 행렬을 기준선과 수치 비교한다. 93개 특징·31개 입력 수도 검증한다. 고정 데이터로 동일 PCA·K-means를 재현하며 미래 데이터로 재학습·재명명하지 않는다. 모델 객체·상태와 학습 해시를 실행 폴더에 저장한다.

동결일 이후의 일별 모델 입력은 해당 날짜까지 공개된 ALFRED 빈티지로 계산한다. YoY 분모도 같은 날짜의 빈티지다. 월·분기·주 달력을 먼저 재색인하므로 구조적 결측을 건너뛰어 13개월 변화를 YoY로 오인하지 않는다. ICSA 4주 평균도 연속 4주를 요구한다. NQ 새 관측이 없으면 당일 가격을 복제해 새 거래일을 만들지 않는다. 매크로 이벤트 후 갱신도 완료된 시장 일봉을 기준으로 산출하므로 미국 당일 발표 반영은 다음 미국 날짜의 실행에서 확인한다.

관측일, 발표/이용가능일, 실행 기록시각을 구분한다. ALFRED는 날짜 해상도이므로 장중 발표 전후를 엄밀히 재현하는 엔진은 아니다. ISM의 영업일 규칙도 관례이며 실제 공지 날짜와 다를 수 있다. 모델 필수 31개 상태 누락·실패·허용 지연 초과 또는 필요한 ALFRED 빈티지 실패이면 새 레짐을 게시하지 않고 이전 성공 결과의 날짜를 표시한다. 지연 한도는 공식 발표예정표가 아니라 운영 검사용 기준이다. 분기 자료는 기준분기 말일부터 경과일을 센다.

2009–2025 레짐은 학습 표본의 통계 군집만 표시한다. 2026 월별 통합 레짐은 재구성이며 동결일까지는 완전한 실시간 빈티지 백테스트가 아니다. 실제 사전기록은 각 실행의 recorded_signal만 해당하며 생성시각과 기준일을 모두 남긴다. 신뢰도는 거리·점수 차이이며 확률이 아니다.

## 저장과 실패

모든 새 산출물은 Git 제외 경로 `data/update_cache/dashboard/`에 둔다.

- `runs/<UTC_timestamp_uuid>/raw/`: 이번 요청의 원천 열·값, CSV(utf-8-sig)+Parquet.
- `series/`, `vintages/`, `release_calendar`, `status`, `vintage_status`: 정규화 시계열과 검증 이력.
- `regime/`: 재구성 이력, 이번 운영 신호, 입력 감사, 모델, 요약.
- `manifest.json`: 기준일·실행시각·소요시간·성공 수·레짐 상태.
- `latest.json`, `last_regime.json`: 게시된 최근 자료 및 마지막 레짐 성공 실행 포인터.

한 시리즈가 실패해도 다른 수집은 계속한다. 실패한 자료의 이전 값은 열람용으로만 남기며 성공으로 바꾸지 않는다. 새 실행 디렉터리는 덮어쓰지 않는다. 성공한 모든 필수 자료가 준비된 후에만 레짐 성공 포인터를 바꾼다. 실패·지연·레짐 차단이 있으면 종료 코드 1이다. 인터넷이 끊겨도 마지막 게시 자료는 열람할 수 있다.

## 권장 운용

미국 거래일 이후 시장 확인, 주말에 주간 기록, CPI·고용·PCE 발표 후 임시 기록을 남긴다. 이 버전은 사용자가 갱신 버튼을 누르거나 CLI로 실행한다. Windows 예약 작업은 설치하지 않았다. 노트북이 꺼져 있거나 절전 중이면 갱신되지 않는다.

## 확인한 원천·도구 문서

- https://fred.stlouisfed.org/docs/api/fred/series.html
- https://fred.stlouisfed.org/docs/api/fred/series_observations.html
- https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv
- https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX3M_History.csv
- https://cdn.cboe.com/api/global/us_indices/daily_prices/SKEW_History.csv
- https://www.ishares.com/us/products/239565/ishares-iboxx-high-yield-corporate-bond-etf
- https://www.invesco.com/us/financial-products/etfs/product-detail?productId=RSP
- https://eodhd.com/financial-apis/api-for-historical-data-and-volumes
- https://docs.streamlit.io/develop/api-reference/data/st.dataframe

주요 검증: 기준선 기대값 재현, 미래 관측 제외, 빈티지 개정 시점, 결측월 YoY, bp 단위, 비율 공통일, 최소 백분위 표본, 상태 누락 차단, 화면 렌더링과 로컬 서버 시작·재사용.


## 설치 환경 검증 (2026-09-28)

- Windows 로컬 브라우저에서 종합 화면·지표 상세·레짐 이력을 확인했다. 바탕화면 바로가기로 기존 서버 재사용을 확인했고, 종료 명령은 가상환경 런처와 실제 서버를 모두 종료했다.
- 전체 테스트 54개와 하위 사례 4개가 통과했다. Streamlit 내부의 NumPy 사용 중단 예고 경고 8개가 있으며 테스트 실패는 없다.
- 화면의 갱신 버튼으로 실행한 `20260928T074143_14a14d58`는 187.97초에 완료됐다. 원천 47/47, ALFRED 16/16 정상이며, 학습 행렬 194개가 기준선과 일치했다.
- 이 실행의 시장 기준일은 2026-09-25, 통합 레짐은 고물가·성장 둔화, 신뢰도 점수는 0.161109였다. 점수는 확률이 아니며 이 값은 실행 당시 결과다.
- 바로가기 위치는 Windows의 실제 Desktop 경로를 사용한다. 설치 환경에서는 `C:\Users\a1shi\OneDrive\Desktop\CME 시장 대시보드.lnk`이다.


## 팀원 데이터 공유 (2026-09-29)

운영자 화면과 별도로 --viewer 모드를 제공한다. 공유 ZIP에는 46개 원천과 3개 비율용 자료, 레짐·발표일·상태를 담고 MOVE/EODHD 원천과 입력값, 키·로그·모델 객체를 제외한다. 운영자는 기존 31개 모델 입력을 계속 사용한다. 팀원용 설치와 데이터 전달은 [팀원 사용 설명](team_dashboard.md)을 따른다.
