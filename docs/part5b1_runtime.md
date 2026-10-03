# Part 5B-1 로컬 실행

## 역할 분리

- `terminal/`: 한국어 우선 Next.js UI, 자동 상태 polling, 향후 SSE/WebSocket 클라이언트 경계.
- `services/api/`: FastAPI `/api/v1` 분석 API. 동결 거시·NQ 연구 파일은 읽기만 하며 시작 시 재연구하지 않는다.
- `data/runtime/`, `data/cache/terminal/`: 첫 실행 때 자동 생성되는 Git 제외 운영 경로.

## Windows clean-machine 절차

Node.js 22.12 이상과 Python 3.11 이상을 준비한다.

```powershell
git clone https://github.com/junpyolee2003/CME-Financial-Market-Analysis.git
cd CME-Financial-Market-Analysis
powershell -ExecutionPolicy Bypass -File .\setup.ps1
Copy-Item .env.example .env
powershell -ExecutionPolicy Bypass -File .\run_dashboard.ps1
```

`run_dashboard.ps1`은 `.env`의 이름이 알려진 변수만 현재 프로세스로 전달하고 값을 출력하지 않는다. Python API와 Next.js 개발 서버를 시작하고, 둘 중 하나가 종료되거나 Ctrl+C를 누르면 자식 프로세스를 정리한다. CQG/CME/Telegram이 없어도 터미널은 실행되며 해당 모듈만 `권한 필요`, `라이선스 필요`, `공급자 미연결`로 표시한다.

## 개별 개발 명령

```powershell
.\.venv\Scripts\python.exe -m uvicorn services.api.app:app --host 127.0.0.1 --port 8000
cd terminal
npm run dev
```

검증:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_part5b1_api.py -q
.\.venv\Scripts\python.exe -m pytest -q
cd terminal
npm run typecheck
npm test
npm run build
```

브라우저 API 오류에는 안전한 상태 코드만 노출한다. 원시 스택, 키, 토큰, Telegram 세션 경로는 응답하지 않는다. 실제 계약 가격 공급자가 연결되기 전에는 보조 연속선물을 실행 가능한 현재 계약으로 승격하지 않는다.
