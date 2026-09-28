# CME Financial Market Analysis

매크로 레짐 연구와 로컬 시장 대시보드.

## 로컬 대시보드

바탕화면의 **CME 시장 대시보드**를 실행한다. 지표 행을 클릭하면 설명·시계열·비교·CSV 다운로드를 볼 수 있다. 레짐 화면은 통계·경제 엔진의 변화와 실제 운영 기록을 구분한다.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dashboard.txt
.\.venv\Scripts\python.exe scripts/refresh_dashboard.py --prepare-only
.\.venv\Scripts\pythonw.exe scripts/launch_dashboard.py
.\scripts\install_dashboard_shortcut.ps1
```

처음에는 데이터 갱신 버튼을 누른다. 갱신 실패 시 기존 자료를 날짜·실패 상태와 함께 표시한다. 시장 자료는 미국 당일 일봉을 제외한다. 키는 `.env`에 저장하며 원본 자료·키를 Git에 새로 올리지 않는다.

자세한 출처·계산·저장·운용 규칙은 [대시보드 사용 설명](docs/local_dashboard.md), 동결 분석 범위는 [대회 전 기준선](docs/precompetition_baseline.md)을 참고한다.
