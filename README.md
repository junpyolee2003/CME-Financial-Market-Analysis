# CME Financial Market Analysis

## Macro News Intelligence Terminal

Walter Bloomberg / FinancialJuice 뉴스의 중요도 분류, 중복 사건 병합, 자산별 대시보드 및 알림을 제공하는 독립 Next.js 앱은 [`macro-terminal/`](macro-terminal/README.md)에 있습니다. 기존 Python 분석 프로젝트와 별도로 실행합니다.

```powershell
cd macro-terminal
Copy-Item .env.example .env
npm ci
npm run dev
```

Node.js 22.12+가 필요합니다. 기본 데모는 DB와 Telegram 연결 없이 실행됩니다. 실제 수집은 각 사용자가 `my.telegram.org`에서 발급한 API ID/API Hash와 대상 공개 채널을 구독한 Telegram 사용자 세션이 필요합니다. 상세 설정과 Docker 실행 방법은 [앱 README](macro-terminal/README.md)를 참고하세요.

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
