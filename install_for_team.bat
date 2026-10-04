@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

title CME 모의투자 대회용 대시보드 - 팀원 설치

echo ============================================================
echo   CME 모의투자 대회용 대시보드 - 팀원 자동 설치
echo ============================================================
echo.
echo 이 설치 프로그램은 기존 setup.ps1을 실행합니다.
echo Python 3.12.x 및 Node.js 22.12 이상이 필요합니다.
echo.

if not exist "%~dp0setup.ps1" (
    echo [오류] setup.ps1을 찾을 수 없습니다.
    echo GitHub 저장소 전체를 다운로드한 뒤 이 파일을 실행하세요.
    goto :failed
)

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
if errorlevel 1 goto :failed

echo.
echo [설치] 바탕화면 바로가기를 생성합니다...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install_dashboard_shortcut.ps1"
if errorlevel 1 (
    echo [주의] 대시보드 설치는 완료되었지만 바로가기 생성에 실패했습니다.
    echo 대신 run_dashboard.bat 파일을 더블클릭해 실행할 수 있습니다.
) else (
    echo [완료] 바탕화면에 "CME 모의투자 대회용 대시보드" 바로가기를 만들었습니다.
)

echo.
echo ============================================================
echo 설치가 완료되었습니다.
echo.
echo API 키가 필요한 경우 프로젝트 폴더의 .env 파일에 입력하세요.
echo .env 파일이나 API 키는 GitHub에 업로드하지 마세요.
echo.
echo 실행 방법:
echo   1. 바탕화면의 "CME 모의투자 대회용 대시보드" 바로가기 더블클릭
echo   또는
echo   2. 이 폴더의 run_dashboard.bat 더블클릭
echo ============================================================
echo.
pause
exit /b 0

:failed
echo.
echo ============================================================
echo 설치에 실패했습니다.
echo 위 오류 메시지를 확인하세요.
echo.
echo 필수 환경:
echo   - Windows 10/11
echo   - Python 3.12.x
echo   - Node.js 22.12 이상
echo.
echo 설치 환경을 준비한 뒤 install_for_team.bat을 다시 실행하세요.
echo ============================================================
echo.
pause
exit /b 1
