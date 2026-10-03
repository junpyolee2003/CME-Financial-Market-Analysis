# CME Financial Market Analysis

매크로 레짐 연구와 멀티에셋 터미널.

## 최종 터미널 (Part 5B-1)

`terminal/`은 한국어 우선 Next.js 화면이고, `services/api/`는 동결 연구 결과를 읽기 전용으로 제공하는 FastAPI 서비스다. 실제 계약 공급자가 없으면 가격을 만들지 않고 `— / 공급자 미연결`로 표시한다.

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
Copy-Item .env.example .env
powershell -ExecutionPolicy Bypass -File .\run_dashboard.ps1
```

브라우저는 `http://127.0.0.1:3000`, 분석 API 상태는 `http://127.0.0.1:8000/api/v1/health`에서 확인한다. 세부 실행·검증 절차는 [Part 5B-1 로컬 실행](docs/part5b1_runtime.md)에 있다.

## 기존 Streamlit 대시보드

바탕화면의 **CME 시장 대시보드**를 실행한다. 지표 행을 클릭하면 설명·시계열·비교·CSV 다운로드를 볼 수 있다. 레짐 화면은 통계·경제 엔진의 변화와 실제 운영 기록을 구분한다.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dashboard.txt
.\.venv\Scripts\python.exe scripts/refresh_dashboard.py --prepare-only
.\.venv\Scripts\pythonw.exe scripts/launch_dashboard.py
.\scripts\install_dashboard_shortcut.ps1
```

처음에는 데이터 갱신 버튼을 누른다. 갱신 실패 시 기존 자료를 날짜·실패 상태와 함께 표시한다. 시장 자료는 미국 당일 일봉을 제외한다. 키는 `.env`에 저장하며 원본 자료·키를 Git에 새로 올리지 않는다.

자세한 출처·계산·저장·운용 규칙은 [대시보드 사용 설명](docs/local_dashboard.md), 동결 분석 범위는 [대회 전 기준선](docs/precompetition_baseline.md)을 참고한다.

## 팀원용 데이터 열람

팀원은 [GitHub Release](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/releases)의 ZIP을 가져온 후 --viewer로 실행한다. API 키 없이 46개 원천과 3개 비율, 레짐 결과를 볼 수 있다. MOVE/EODHD 원천은 제외한다. 설치·갱신·공유 범위는 [팀원 사용 설명](docs/team_dashboard.md)에 있다.

```powershell
.\.venv\Scripts\python.exe scripts/share_dashboard.py import "다운로드한 ZIP 경로"
.\.venv\Scripts\pythonw.exe scripts/launch_dashboard.py --viewer
```
