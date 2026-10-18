# Work12 — 재현 가능한 MNQ 다중 모델 연구

실제 학습·1분봉 경로 순차 백테스트용 소프트웨어다. 승인 모델/전략0, 실제 주문/계좌 연결0, `execution_permitted=false`다. 기존 Work10·Draft PR #4·동결 Forward·사용자 Windows/Gold 폴더는 수정하지 않는다.

## 설치와 전체 실행

Python3.12의 새 폴더/가상환경을 사용한다. 입력은 사용자 제공 `Work12_MNQ_All_Available_Data_2026-10-18.zip`이다. 원본 ZIP·자료를 덮어쓰지 않는다. 이 결과 패키지에는 원본 뉴스/개인 채팅/사진/개인 DB를 재배포하지 않는다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-work12.txt
$env:PYTHONPATH='.'
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
.\.venv\Scripts\python.exe -m scripts.work12_benchmark --data-root 'D:\Data\Work12_MNQ_All_Available_Data_2026-10-18.zip' --out '.\new-run' --workers 2 --final-refit
```

Linux에서는 `.venv/bin/python`을 사용한다. 9개 모델군/5개 WFO/최대20,000개 시간 균등 가격 학습 표본/80개 안팎의 트리 및 작은 NumPy TCN으로 CPU 비용을 제한했다. GPU/유료 인프라/24시간 가동은 사용하지 않는다. 실행 시간은 PC에 따라 다르다. 새 output 폴더를 사용하고, 같은 코드·입력에서 중단을 이어갈 때만 `--resume --stage train|evaluate|extras|report`를 지정한다. `RUN_GUARD.json`이 데이터·학습 코드·시드 변경을 차단한다.

## 실제 산출물

- `models/<fold>/`: 학습된 가격 A15/A30/A60, 일봉 B1/B3/B5/B10/B20, OOF C gate, train-only TF-IDF 뉴스 전문가, F/D adapter,6개 다일 위험 헤드. `.json`에 학습 기간/특징/라벨 만기/cutoff가 있다.
- `registry.csv`/`experiments.csv`/`leaderboard.csv`: 전체756개 설정과1/2/4배 비용. `top_candidates.csv`는 사후 탐색 순위다. 무거래/손실/실패를 숨기지 않는다.
- `trades/*.csv.gz`, `equity/*.csv.gz`: 실제 관측 OHLC 기반 연구 거래·일별 MTM. 공백은 `CENSORED_RESEARCH_PENALTY`로 분리한다. 보지 못한 봉을 보간하거나 체결로 꾸미지 않는다.
- `balanced_ablation.csv`는 같은 과거 채널 활동 구간, `controlled_news_ablation.csv`는 같은 P 임계값까지 고정한 비교다. 뉴스 부재·모델 미학습·weight0은 확률/임계값 모두 P 폴백이다.
- `forecast_metrics.csv`, `calibration.csv`, `annual.csv`, `monthly.csv`, `regimes.csv`, `news_weights.csv`, `delay_sensitivity.csv`, `importance_weights.csv`, `hybrid_improvement.csv`, `hybrid_gate_behavior.csv`.
- `daily_only_ablation.csv`는 거친 일봉 OHLC의 별도 기준, `axis_ablation.csv`는 일부 비PIT 자료를 포함한 별도 연구 확장이다. 주분봉 비교의 검증된 실제 체결이라고 합치지 않는다.
- `reproduction.json`: 9개 모델군의 A30/B5를 다시 fit하여 저장 아티팩트 예측과 비교한다. `data_manifest.json`, `MANIFEST.json`에 원본/출력 SHA256이 있다.

## 학습 모델 실제 추론

패키지의 `feature_input.example.json`은 미래 라벨을 제외한 역사 특징 재생 예제다. 실제 현재 입력이라고 해석하지 않는다.

```powershell
.\.venv\Scripts\python.exe -m services.trading.bplus.work12.inference --artifacts '.\models\2025H2' --family lightgbm --model C --horizon 5 --policy D --input '.\feature_input.example.json'
```

입력은 완료 가격의 feature 문서와 별도 완료 일봉 feature 문서다. TCN의12개 lag는 A에서 분봉, B에서 일봉이다. 시각 정합성을 검사하고 버전/hash·결정·뉴스 가중치·보호 기준·risk blocker·주문false를 반환한다. 이 run이 생성한 아티팩트만 내부 MANIFEST로 검증해 로드한다.

`models/final_refit/`은 전체 가용 성숙 라벨을 사용한 별도 최종 재학습이다. A의 최신 분봉은2025-12, B 일봉은2026-10까지 가능하다. C/D는 과거 WFO의 진짜 OOF 예측을 새 학습 자료로 사용한다. 이 아티팩트의 새 독립 검증은 없으며 기존 WFO 성능을 그대로 승계하지 않는다. 기본 운영 모델로 설치하지 않는다.

## 시간·데이터·통계 경계

원본1분 `ET`를 START로 가정하고 완성5/15분봉을 사용한다. 완료+1초 신호 뒤 아직 열리지 않은 실제1분 open으로 진입한다. 뉴스 게시+5분/일봉 다음 ET 자정은 역사 가용 시각 연구 가정이며 실수신 증거가 아니다. 다음날에 나온 기사의 존재로 이전 시점 coverage를 채우지 않는다.

연속 NQ의 계약/롤·조정 가격과 실 MNQ 호가가 검증되지 않았다. 분기 롤 구간은 넓은 사전 선언 window로 차단한다. 2025는 기노출 자료이고 결과는 후향적 WFO다. 수수료·슬리피지·스프레드 기본 합계는 연구2포인트/$4, 추가2/4배를 비교한다. 동일1계약·새 연구 위험 cap$1,000/세션 손실$1,000/총손실$10,000을 적용한다. 원본 Work10 위험 정책을 수정한 것이 아니다.

ProgramGarden에는 이 sklearn/boosting/TCN 아티팩트를 CodeNode로 그대로 가져갈 수 없다. 별도 Python 연구 프로세스·새 feature/model schema pin·상태/리스크 정책 이관이 필요하다. 기존 Work10 포트와 동결 Forward는 유지한다. 외부 계좌·모의 주문·실주문·유료 배포는 이 CLI에 없다.
