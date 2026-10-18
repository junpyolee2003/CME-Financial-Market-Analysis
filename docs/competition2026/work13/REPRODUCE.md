# Work13 재현·인계

코드는 GitHub `junpyolee2003/CME-Financial-Market-Analysis`의 `work13-integrated-multimodal-research-20261018` 브랜치에 있다. ZIP의 SOURCE_COMMIT.json에 기록한 source_sha로 고정해 사용한다. 이 ZIP에는 저장소 코드·기존 가격/뉴스 원본·실행 캐시를 중복 포함하지 않았다.

1. GitHub Work13 소스를 받고 SOURCE_COMMIT.json의 source_sha로 checkout한다.
2. 기존 Work12 데이터 ZIP을 DATA 디렉터리에, 학습/백테스트 ZIP을 WORK12 디렉터리에 푼다. 정확한 입력 아카이브 해시는 INPUT_ARCHIVES.json에 있다.
3. DATA/news/telegram_2023_2025_two_channels.zip을 DATA/news/history/에 풀어 JSONL 2개를 둔다.
4. 저장소 루트에서 requirements-work13.txt의 환경을 설치한다. environment.json은 이 실행의 실제 패키지 버전이다.
5. 아래 OUT은 새 연구 결과 디렉터리다. 학습/재학습 전체를 다시 실행하려면 비어 있는 새 OUT을 사용한다. 이 결과 ZIP을 푼 OUT에 대해 verify만 실행하면 원자료로 특징 캐시를 복구한 후 저장된 모델/신호/원장을 검증한다.

```bash
python -m pip install -r requirements-work13.txt
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m scripts.work13_parallel --data DATA --repo WORK12 --out OUT --workers 3
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m scripts.work13_verify_parallel --data DATA --repo WORK12 --out OUT --workers 3
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m services.trading.bplus.work13.sensitivity --data DATA --repo WORK12 --out OUT
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m services.trading.bplus.work13.matched_training --data DATA --repo WORK12 --out OUT
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m scripts.work13_all_axis --axis GIT_CHECKOUT --out OUT --workers 2
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m services.trading.bplus.work13.verify_extras --out OUT
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m services.trading.bplus.work13.refit_verify --out OUT
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m services.trading.bplus.work13.usage --out OUT
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m services.trading.bplus.work13.finish --out OUT --axis GIT_CHECKOUT
```

GIT_CHECKOUT은 고정한 GitHub 소스의 루트다. 그 안의 data/raw에서 raw CSV 146개를 읽는다. 미확보였던 acm_daily.csv와 _meta CSV는 존재하더라도 모델 입력에서 제외해 이번 875개 확장 특징을 재현한다. ACM 월별은 포함한다. CSV 줄바꿈은 이 실행에서 LF로 정규화했으며 CSV 내용 파싱에는 변화가 없다.

예측 재현: 주 210개 묶음 ×64행, 전체 Axis 5개 묶음 ×64행. 신호·체결 재현: 전체 1,236개 시나리오. 제한적 신규 학습 재현: 지정한 3개 번들 ×64행. 검증용 신규 fit 11회는 유효 연구 fit 1,851회와 별도다. 702개는 저장 모델 파일 수이며 독립적인 모델 계열/전략 수가 아니다.

상태는 artifact_status.csv와 각 요약 CSV를 확인한다. 지연 민감도는 학습된 모형을 재사용하므로 새 TRAINED=false다. 신규 학습 재현은 별도 전체 백테스트 후보가 아니므로 BACKTESTED=false다. 독립 검증/승인 전략 0개, 외부 주문/배포 0건.

원본 Work12 최종 SHA에는 인계문의 한 글자 오기가 있었다. 실제 기준은 fcb4ae7244ab25d6eb002ad05cffa12a0e916f87이다. Work9/10, Draft PR #4, Work11/12 및 동결 Forward는 변경하지 않았다. audit/protected_refs.json과 audit/protected_local_core.json에서 확인할 수 있다.
