# CME 모의투자 대회용 대시보드 — 팀원 설치 가이드

이 문서는 Windows 팀원이 `NASDAQ100` 브랜치의 대시보드를 가장 간단하게 설치하는 방법입니다.

## 1. 최초 1회 준비

아래 프로그램이 설치되어 있어야 합니다.

- Windows 10/11
- Python **3.12.x**
- Node.js **22.12 이상**
- Git은 `git clone` 방식으로 받을 때만 필요합니다.

Python 3.13/3.14가 기본 Python이어도 괜찮지만, 이 프로젝트 설치에는 Python 3.12가 반드시 있어야 합니다. `setup.ps1`이 Python 3.12를 찾아 전용 `.venv`를 만듭니다.

## 2. GitHub에서 받기

GitHub 저장소에서 반드시 **NASDAQ100 브랜치**를 선택합니다.

가장 쉬운 방법:

1. GitHub에서 `NASDAQ100` 브랜치 선택
2. **Code → Download ZIP**
3. ZIP 파일 압축 해제
4. 압축을 푼 프로젝트 폴더 열기

저장소가 비공개인 경우에는 먼저 GitHub 협업 초대를 수락하고 로그인해야 합니다.

Git을 사용할 수 있으면 다음 방식도 가능합니다.

```powershell
git clone -b NASDAQ100 --single-branch https://github.com/junpyolee2003/CME-Financial-Market-Analysis.git
cd "CME-Financial-Market-Analysis"
```

## 3. 자동 설치

프로젝트 폴더 안의 아래 파일을 **더블클릭**합니다.

```text
install_for_team.bat
```

이 파일은 기존 `setup.ps1`을 호출하여 다음 작업을 자동으로 수행합니다.

- Python 3.12 전용 가상환경 확인/생성
- 필요한 Python 패키지 설치
- 웹 대시보드 npm 패키지 설치
- Next.js production build
- `.env` 파일이 없으면 `.env.example`에서 생성
- 바탕화면에 **CME 모의투자 대회용 대시보드** 바로가기 생성

처음 설치할 때는 패키지 다운로드와 빌드 때문에 시간이 걸릴 수 있습니다.

## 4. API 키

설치 후 프로젝트 폴더에 `.env` 파일이 있습니다.

실시간/외부 공급자 기능을 사용할 팀원은 본인에게 필요한 API 키를 `.env`에 입력합니다. 키가 없는 공급자는 대시보드에서 미연결/사용 불가 상태로 표시될 수 있습니다.

**중요:** `.env` 파일과 API 키는 GitHub에 commit/push하지 마세요.

## 5. 대시보드 실행

설치 후에는 둘 중 하나만 사용하면 됩니다.

- 바탕화면의 **CME 모의투자 대회용 대시보드** 바로가기 더블클릭
- 프로젝트 폴더의 `run_dashboard.bat` 더블클릭

정상 실행 시 브라우저가 자동으로 열립니다.

직접 접속할 주소:

```text
http://127.0.0.1:3000
```

## 6. 대시보드 종료

프로젝트 폴더의 다음 파일을 더블클릭합니다.

```text
stop_dashboard.bat
```

## 7. 최신 버전으로 업데이트

### Git으로 받은 경우

프로젝트 폴더에서:

```powershell
git checkout NASDAQ100
git pull --ff-only origin NASDAQ100
```

dependency 또는 설치 스크립트가 변경된 경우 `install_for_team.bat`을 다시 더블클릭하면 됩니다. 기존 `.env`는 보존됩니다.

### ZIP으로 받은 경우

GitHub의 최신 `NASDAQ100` 브랜치 ZIP을 다시 받아 새 폴더에 압축 해제합니다.

개인 `.env`의 API 키는 GitHub/단체 채팅에 공유하지 말고 필요한 값만 안전한 방식으로 다시 설정하세요.

## 설치 오류가 날 때

가장 먼저 확인할 항목:

```powershell
py -3.12 --version
node --version
```

Python은 `3.12.x`, Node.js는 `22.12` 이상이어야 합니다.

자동 설치가 실패해도 기존 `.env`와 사용자 데이터는 삭제하지 않도록 `setup.ps1`이 설계되어 있습니다.
