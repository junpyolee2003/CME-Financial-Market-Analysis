# 대회 전 분석 1단계: 레짐 기준선 고정

## 목적

후속 분석에서 결과가 좋아 보이도록 레짐 정의, 군집 수, 라벨 또는 신뢰도 규칙을 바꾸지 않도록 현재 모델을 `macro_regime_v2_2026-09-23` 기준선으로 고정한다. 기준선의 기계 판독 명세는 [`config/regime_baseline_v2.yaml`](../config/regime_baseline_v2.yaml)에 있다.

이 단계에서는 모델을 다시 적합하거나 과거 레짐을 재분류하지 않는다. 이후 추가할 성장×물가 2×2 시계, 전환 위험, 자산 수익률 분포와 이벤트 반응표는 이 기준선의 하위 산출물로 취급한다.

## 고정된 모델

- 원본 구현: `CME Market Analysis.ipynb`, 마지막 분석 변경 커밋 `0749175b3a671c7b238307ee22adb183890460c8`
- 분석 기준 스냅숏: 2026-09-23
- 월간 보정 표본: 2009-11-30~2025-12-31, 194개 관측치
- 목표연도: 2026년. PCA, 표준화와 K-means 적합에서 제외
- 입력: 31개 원시 시리즈에서 Level/Direction/Momentum 93개 특징 생성
- Statistical Engine: 성장 4개, 물가 3개, 금융여건 4개 주성분으로 구성한 11차원 공간에서 K-means `k=4`, `random_state=42`, `n_init=50`
- Economic Engine: 성장, 물가와 금융긴축의 고정 보정기간 z-score를 경제적 부호에 맞춰 동일가중 집계
- 최종 판정: 두 엔진이 같으면 공통 레짐, 다르면 `Transition: K-means ↔ Economic Engine`
- 최종 신뢰도: 두 엔진 신뢰도의 50:50 평균. 불일치 시 0.70을 곱함

K-means 라벨도 다음과 같이 고정한다.

| Cluster | Label |
|---:|---|
| 0 | Reflation_Recovery |
| 1 | High_Inflation_Slowdown |
| 2 | Disinflationary_Slowdown |
| 3 | Overheating_Late_Expansion |

`k=4`는 순수 군집지표의 최적값이어서 선택된 것은 아니다. `k=3`의 silhouette이 0.2905로 `k=4`의 0.1980보다 높았지만 저물가 국면을 하나로 합쳤다. `k=4`는 최소 군집 12개월, 최대 군집 71개월, seed 안정성 ARI 1.0을 유지하면서 Reflation/Recovery와 Disinflationary Slowdown을 분리한다는 경제적 이유로 채택됐다.

## 고정 시점 결과

노트북에 저장된 2026-09-23 부분월 결과는 다음과 같다.

| 항목 | 값 |
|---|---|
| K-means | High_Inflation_Slowdown |
| Economic Engine | High_Inflation_Slowdown |
| Final Regime | High_Inflation_Slowdown |
| Risk Overlay | Mixed_Neutral |
| Final Confidence | 0.166199 |
| Stagflation Score | 0.541 |
| Reflation Score | 0.457 |
| Data Status | Partial_Month_Snapshot |

이 값은 완결 월 판정이 아니다. 9월 말 및 이후 발표 데이터가 들어오면 현재 판정은 바뀔 수 있지만, 판정 규칙 자체는 이 기준선에서 바꾸지 않는다.

## 후속 단계의 경계

후속 분석에서 허용하는 변경은 다음과 같다.

1. 같은 매크로 상태값으로 성장 모멘텀×물가 모멘텀 2×2 보조 시계를 만든다.
2. 엔진 불일치와 K-means 거리 마진으로 전환 위험을 표시한다.
3. 고정된 월별 레짐에 자산의 3·5·10거래일 전방 수익률 분포를 붙인다.
4. 이벤트 직전 시점에 알려진 레짐을 사용해 조건부 반응표를 만든다.

후속 결과를 근거로 `k`, 군집 라벨, 보정기간, 입력 특징, Economic Engine 식 또는 결합 규칙을 바꾸려면 새 `baseline_id`를 만들고 기존 기준선과 성과를 별도로 비교해야 한다.

## 재현성 한계

현재 저장소의 기준선 고정은 **소스와 저장된 노트북 출력에 대한 고정**이다. 완전한 clean-clone 재실행 보장은 아직 아니다.

- 노트북이 사용하는 `data/master`, `data/processed`, `data/update_cache`, `data/models`, `data/results`는 `.gitignore` 대상이다.
- 노트북은 한 개의 대형 코드 셀에서 데이터 갱신과 분석을 함께 수행하며 FRED API 키와 네트워크 호출을 요구한다.
- 새로 버전 관리한 `data/raw` 수집물은 기존 노트북의 입력 경로에 아직 직접 연결되지 않았다.
- 과거 월별 레짐은 2025년 말까지의 전체 보정 표본으로 한 번에 적합한 in-sample 라벨이다. 전략 성과를 주장할 때는 별도 walk-forward 검증이 필요하다.
- release-aware 결합을 사용하지만 모든 과거 입력값이 완전한 실시간 빈티지로 복원된 것은 아니다.

따라서 이 기준선은 모델 선택의 이동을 막는 출발점이다. 후속 단계에서는 기준선을 수정하지 않고 별도 모듈과 산출물을 추가한다.

## 무결성 확인

Windows PowerShell에서 다음을 실행한다.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\verify_regime_baseline.ps1
```

검증기는 파일을 쓰거나 노트북을 실행하지 않는다. 노트북·inventory 해시, 핵심 상수, 라벨, 결합 규칙과 저장된 2026-09-23 결과를 확인한다.
