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

## 팀원용 데이터 열람

팀원은 [GitHub Release](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/releases)의 ZIP을 가져온 후 --viewer로 실행한다. API 키 없이 46개 원천과 3개 비율, 레짐 결과를 볼 수 있다. MOVE/EODHD 원천은 제외한다. 설치·갱신·공유 범위는 [팀원 사용 설명](docs/team_dashboard.md)에 있다.

```powershell
.\.venv\Scripts\python.exe scripts/share_dashboard.py import "다운로드한 ZIP 경로"
.\.venv\Scripts\pythonw.exe scripts/launch_dashboard.py --viewer
```

## WTI 1차 분석

고정 레짐과 기존 원본을 사용한 WTI 기술적 비교다. 3·5·10거래일 수익률 분포, 연속 레짐 구간 수, 롤·기간 민감도, 계절 재고, Managed Money 포지션, 금리·달러·신용 변화와의 동행 관계를 제공한다. 현재 레짐을 매매 신호로 검증한 백테스트는 아니다. 가격 기준은 2026-09-25, 수급 기준은 2026-09-11, COT 기준은 2026-09-15(9/18 발표)로 구분한다.

- [설명과 한계](docs/wti_first_pass.md)
- [오프라인 인터랙티브 차트](analysis/results/wti_first_pass/wti_overview.html) — 다운로드 후 브라우저에서 열기
- [분석 설정](config/wti_analysis_v1.yaml)

기존 `requirements-dashboard.txt` 환경에서 다음 명령으로 API 키 없이 재실행할 수 있다. 입력 파일 해시와 기존 WTI 15개 요약 행의 일치를 검사한다.

```powershell
.\.venv\Scripts\python.exe .\scripts\analyze_wti.py
```
