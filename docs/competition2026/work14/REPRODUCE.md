# Work14 재현

연구 전용. 실제 주문·운영 승격·유료 배포를 수행하지 않는다. 모든 2023–2025 자료는 반복 노출된 개발 자료다.

1. `SOURCE_COMMIT.json`의 GitHub 커밋을 별도 디렉터리 `repo`로 체크아웃한다. 기존 Work9/10/12/13 체크아웃이나 Forward 원장을 덮어쓰지 않는다.
2. `python -m pip install -r repo/requirements-work14.txt`로 환경을 설치한다. 실제 실행 버전은 `ENVIRONMENT.json`에 기록했다.
3. Work12 가격·뉴스 패키지를 `data12`에 추출하고 `news/telegram_2023_2025_two_channels.zip`을 `data12/news/history`에 추출한다. 원본 입력 ZIP 식별자와 SHA256은 `INPUT_ARCHIVES.json`을 따른다.
4. Work13 결과 ZIP을 `work13`에 추출한다. 본 ZIP의 `frozen_controls`에는 이번에 사용하는 원본 모델·예측·선택·원장만 동일 바이트로 복사했다. 아래 명령의 `--old work13` 대신 `--old work14/frozen_controls`도 사용할 수 있다.
5. GitHub의 기존 `data/raw/alfred/*_all_releases.csv` 11개가 체크아웃돼 있어야 한다. 최신 스냅샷 10개 소스는 제한 PM에 입력하지 않는다. 전체 GitHub 저장소는 모델·원장 ZIP에 중복 포함하지 않았다.

아래는 저장소 **상위 디렉터리**에서 실행한다. 각 명령에 `PYTHONPATH=repo OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1`을 설정한다.

```bash
python -m services.trading.bplus.work14.research prepare --data data12 --repo repo --out work14
python -m services.trading.bplus.work14.research train --fold 2023H2 --old work13
python -m services.trading.bplus.work14.research train --fold 2024H1 --old work13
python -m services.trading.bplus.work14.research train --fold 2024H2 --old work13
python -m services.trading.bplus.work14.research train --fold 2025H1 --old work13
python -m services.trading.bplus.work14.research train --fold 2025H2 --old work13
python -m services.trading.bplus.work14.research replay --old work13
python -m services.trading.bplus.work14.analysis all
python -m services.trading.bplus.work14.analysis fresh
python -m services.trading.bplus.work14.analysis placebo
python -m services.trading.bplus.work14.analysis mnq --raw ls_raw
python -m services.trading.bplus.work14.diagnostics
python -m services.trading.bplus.work14.verify verify --old work13
python -m services.trading.bplus.work14.verify refit
python -m services.trading.bplus.work14.finish
python -m pytest repo/tests/trading/bplus/test_work12_research.py repo/tests/trading/bplus/test_work13_research.py repo/tests/trading/bplus/test_work14_research.py -q
```

`prepare`는 원본을 읽어 캐시를 생성한다. 캐시는 이 ZIP에서 제외했으므로 먼저 실행한다. 5개 fold 학습은 서로 다른 출력 폴더에서 실행하므로 일반 프로세스로 병렬 실행할 수 있다. `replay` 이후 분석·검증을 실행하고, `finish`는 fresh·placebo·verify·refit 완료 후 실행해야 한다. 원본 입력과 Work13 결과 폴더는 읽기만 한다.

LS 원시 자료: 별도의 기존 `LS_NQ_MNQ_sanitized_evidence.zip`, SHA256 `9ef7511fcd7c2ae61453dcf6fdc227b03ee646de21e05c4bf20b22f91d0d74be`를 `ls_raw`에 추출한다. 이는 Work3/7에서 이미 노출된 360개 MNQ 분봉의 품질 감사다. 2023–2025 백테스트 체결 가격을 대체하지 않으며, 독립 수익 검증이 아니다. API 자격정보가 없으면 새 조회를 실행하지 않고 명시적으로 차단 사유를 기록한다.

`trades`는 본 90개 백테스트 전체 원장, `fresh_window_trades`는 3,348개 신규 계좌 4주 백테스트 전체 원장, `placebo_trades`는 방향 무작위 진단 600개 전체 원장이다. 각 원장의 entry_i/exit_i는 해당 시뮬레이션 분봉 배열의 위치이며, 실제 시각도 함께 기록한다. `fourweek_nonoverlap.csv`는 4개 오프셋을 따로 기록하므로 오프셋 간 표본을 독립 표본으로 합치지 않는다.

`selected`는 90일 검증 구간의 4배 비용 순손익−0.25×MDD가 가장 큰 EV 변형을 고른 정책이다. 모든 검증 후보가 비양수이면 HOLD다. 본 결과를 보고 원장을 재선택하지 않는다. `original`은 Work13 재사용이며 신규 학습 횟수로 세지 않는다. P의 restricted_first/restricted_vintage는 매크로가 없는 동일 입력 대조군으로 모델을 공유한다.

모델은 각 WFO 학습 시점의 아티팩트다. 2026년 운영용 전체 재학습·배포 모델로 승인하지 않았다. 새로운 Forward를 튜닝에 사용한 뒤 같은 구간을 독립 검증으로 표시해서는 안 된다. 결과 파일은 `MANIFEST.json`으로 무결성을 검증하고 최종 실행 로그를 확인한다. 초기 경로·메타데이터 검증 오류 로그도 삭제하지 않았다. `*_final.log`, `tests_combined.log`, 각 reproduction CSV가 최종 성공 증거다.
