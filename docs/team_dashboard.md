# 팀원용 대시보드와 데이터 공유

팀원은 GitHub Release의 데이터 ZIP을 내려받아 로컬에서 열람한다. API 키는 필요하지 않다. 이 저장소는 비공개이므로 초대받은 팀원 계정으로 로그인해야 코드와 Release를 받을 수 있다. 저장소 공개 범위는 이 기능이 변경하지 않는다.

## 처음 실행 (Windows, Python 3.12)

```powershell
git clone https://github.com/junpyolee2003/CME-Financial-Market-Analysis.git
cd "CME-Financial-Market-Analysis"
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dashboard.txt
.\.venv\Scripts\python.exe scripts/share_dashboard.py import "C:\다운로드 경로\cme-dashboard-data-2026-09-28.zip"
.\.venv\Scripts\pythonw.exe scripts/launch_dashboard.py --viewer
powershell -ExecutionPolicy Bypass -File .\scripts\install_dashboard_shortcut.ps1 -Viewer
```

이후 바탕화면 **CME 팀원 대시보드**를 실행한다. ZIP은 [GitHub Releases](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/releases)에서 받는다. ZIP 이름은 회차에 따라 달라진다. 위 다운로드 경로를 실제 위치로 바꾼다. .env 생성이나 키 입력은 필요하지 않다.

## 갱신

새 Release의 ZIP을 다시 import한다. 가져오기 전에 내부 파일 SHA-256과 크기를 검사한다. 다운로드한 ZIP 전체의 SHA-256은 함께 제공한 .zip.sha256과 비교할 수 있다.

```powershell
Get-FileHash "C:\다운로드 경로\새 스냅숏.zip" -Algorithm SHA256
.\.venv\Scripts\python.exe scripts/share_dashboard.py import "C:\다운로드 경로\새 스냅숏.zip"
```

화면을 새로고침하면 새 run_id의 자료를 읽는다. 팀원 모드에서는 API 수집 버튼이 비활성이고, 직접 수집 함수를 호출해도 차단된다. 즐겨찾기 같은 개인 화면 설정만 로컬에 저장된다.

## 데이터 범위

- 원천 시계열 46개와 그 자료에서 화면이 계산하는 비율 3개. 각 원천은 date/value 및 있는 경우 raw_close를 CSV(utf-8-sig)+Parquet으로 제공한다. 원래 기관별 전체 열을 보존한 raw 파일 전체 묶음은 아니다.
- 레짐 이력, 성장·물가·금융 상태의 집계 결과, 이번 실행 기록, MOVE를 제외한 입력 감사.
- ALFRED 발표일 달력과 갱신 상태. 전체 빈티지 원본은 이 열람 ZIP에 포함하지 않는다.
- 관측일·수집 기준일·기록시각·출처·단위·시계열 상태와 파일별 체크섬.

MOVE와 EODHD 원천 시계열·메타데이터·모델 입력값은 제외한다. .env, API 키, 오류 로그, raw 요청, 전체 일별 모델 입력, 학습 모델 객체도 포함하지 않는다. 레짐 결과는 운영자가 MOVE를 포함한 기존 31개 입력 모델로 계산한 결과다. 따라서 이 ZIP만으로 같은 모델을 재학습하거나 재산출할 수 없다. 원래 학습 표본의 통계 레짐과 실제 운영 기록의 구분도 유지한다.

## 저장과 운영자 작업

운영자 캐시는 data/update_cache/dashboard, 팀원 캐시는 data/update_cache/dashboard_viewer로 분리된다. 팀원 ZIP은 운영자 캐시로 가져올 수 없다. 동일한 run_id에 다른 파일이 이미 있으면 덮어쓰지 않고 중단한다. 경로 이탈 ZIP·심볼릭 링크·체크섬 불일치·허용 목록 밖의 파일도 가져오지 않는다.

운영자는 정상 레짐을 포함한 완료 실행을 공유한다.

```powershell
.\.venv\Scripts\python.exe scripts/share_dashboard.py export
.\.venv\Scripts\python.exe scripts/share_dashboard.py export --run-id 실행ID --output "C:\공유 경로\새 스냅숏.zip"
```

내보내기는 API를 호출하지 않는다. 원본 자료를 읽어 별도 ZIP과 .zip.sha256을 만든다. 같은 출력 ZIP은 덮어쓰지 않는다. 수집에 사용한 키 문자열이 공유 후보 파일에 있으면 ZIP 생성을 중단한다. 내보낸 ZIP과 체크섬 파일을 GitHub Release 자산으로 올리고 데이터 자체는 Git 커밋에 넣지 않는다.

## 브랜치 운용

배포 가능한 코드의 기준은 main이다. 새 기능·수정은 main에서 작업 브랜치를 만들어 검증 후 PR로 병합하고, 병합된 작업 브랜치는 정리한다. 데이터 갱신은 코드 브랜치를 늘리지 않고 날짜별 Release 스냅숏으로 전달한다. 프로젝트의 역사적 커밋은 main 이력에 보존된다.

데이터 갱신만 한 실행은 공유 ZIP 대상이 아니다. 운영자가 최신 정상 갱신 결과에서 **이벤트·임시 기록** 또는 **주간 공식 기록**을 명시적으로 만든 뒤 ZIP을 내보낸다. MOVE 원천·키 제외 규칙은 동일하다.
