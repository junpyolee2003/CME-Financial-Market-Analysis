# CME 금융시장 분석 대시보드

CME 대학 모의투자 준비를 위해 거시 시계열, 상품별 차트와 연구 전망, 경제지표 일정을 연결한 리서치 도구입니다.

## 구성

- `dashboard/app.py`의 Streamlit 경로는 로컬 데이터로 시장 레짐·수익률곡선 및 데이터 상태를 표시합니다.
- `services/api/`의 FastAPI는 동결된 연구 산출물을 읽기 전용으로 제공합니다. `terminal/`의 Next.js 화면은 매크로, 선물, 이벤트 기능을 제공합니다.
- 데이터 기준일과 수집 시점을 각각 기록합니다. 계약 시세 권한, 기준일 및 데이터 신선도는 주문·실행 가능성과 분리합니다.
- 월말 전망은 기대수익률과 분위수로 제시합니다. 실제 계약 가격이 없을 때 연속선물이나 ETF로 대체해 표시하지 않습니다.

## Windows에서 연구 모드 실행

Python 3.12, Node.js 22.12 이상과 Git이 필요합니다. 저장소를 복제하고 이 브랜치를 체크아웃한 뒤 루트의 `setup.ps1`을 실행합니다. 실행은 `run_dashboard.bat`, 종료는 `stop_dashboard.bat`을 사용합니다. 선택 공급자 연결은 [Windows 팀원 안내](docs/team_dashboard_setup.md)를 따릅니다. 연구 데이터를 다시 적합할 필요가 없습니다.

## 코드 탐색

- [로컬 시장 화면](dashboard/app.py)
- [터미널 데이터와 기능 구조](docs/part8_final_dashboard.md)
- [데이터 제공처와 품질](docs/dashboard_data_sources.md)
- [시장 레짐 스냅샷](analysis/snapshots/dashboard_baseline_v1/macro_regime_snapshot.csv)
- [선물 월말 전망 분포](analysis/modeling/part6c/monthly_forecast_distribution.csv)
