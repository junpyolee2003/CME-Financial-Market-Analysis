# 레짐별 3·5·10거래일 자산 분포

## 표본과 시점

노트북에 저장된 K-means 29개 연속 구간을 NQ 월말 거래일로 확장해 2009-11-30~2025-12-31의 194개 월별 신호를 복원했다. 레짐별 관측치는 다음과 같다.

| 레짐 | 월수 |
|---|---:|
| Reflation_Recovery | 71 |
| Disinflationary_Slowdown | 67 |
| High_Inflation_Slowdown | 44 |
| Overheating_Late_Expansion | 12 |

각 월말 신호일 종가에서 해당 자산의 3·5·10번째 다음 거래일 종가까지 단순수익률을 계산했다. 세 자산 모두 신호일과 진입일이 정확히 일치했으며 총 관측치는 1,746개다. 월말 신호 간 간격이 10거래일보다 길어 같은 horizon의 수익률 창은 서로 겹치지 않는다.

이 결과는 2025년 말까지의 전체 표본으로 한 번에 적합한 K-means 라벨을 사용한 기술적 조건부 분포다. 실시간으로 재적합한 walk-forward 백테스트가 아니며 경제적 인과나 미래 성과를 주장하지 않는다.

## 주요 결과

수익률 수치는 중앙값이며 괄호는 양(+)의 수익률 비율이다.

| 자산·레짐 | 3일 | 5일 | 10일 |
|---|---:|---:|---:|
| NQ 전체 | 0.52% (58.8%) | 0.59% (61.9%) | 1.23% (62.4%) |
| NQ Disinflationary Slowdown | 0.74% (62.7%) | 0.93% (65.7%) | 1.52% (64.2%) |
| NQ High Inflation Slowdown | 0.37% (52.3%) | 0.56% (63.6%) | 1.18% (61.4%) |
| NQ Overheating | -0.23% (41.7%) | 0.55% (58.3%) | -0.95% (41.7%) |
| CL 전체 | -0.22% (47.4%) | -0.44% (46.4%) | 0.25% (52.6%) |
| CL Overheating | 2.04% (75.0%) | 3.98% (66.7%) | 6.76% (75.0%) |
| NG 전체 | -0.28% (47.9%) | -0.68% (46.4%) | 0.34% (51.0%) |
| NG High Inflation Slowdown | 0.46% (52.3%) | -0.39% (47.7%) | -3.41% (47.7%) |
| NG Reflation Recovery | -0.16% (49.3%) | 0.39% (52.1%) | 1.79% (59.2%) |

Overheating 표본은 12개뿐이다. CL과 NG의 큰 중앙값을 안정적인 기대수익으로 취급하면 안 된다. 상품의 10일 p10/p90 폭은 NQ보다 훨씬 넓어, 방향 신호보다 꼬리 위험과 포지션 크기에 더 직접적으로 반영해야 한다.

CL의 2020-04-20 음수 종가는 원본에 그대로 남아 있다. 월말 진입 구조에서는 해당 날짜가 진입 또는 청산 가격에 포함되지 않아 비양수 가격으로 제외된 수익률은 0건이었다. 계산기는 향후 비양수 진입·청산 가격이 생기면 해당 수익률을 결측으로 만들고 플래그를 남긴다.

## 산출물

- [`frozen_regime_runs_2009_2025.csv`](../analysis/snapshots/frozen_regime_runs_2009_2025.csv): 노트북 출력에서 고정한 29개 구간
- [`frozen_monthly_regimes_2009_2025.csv`](../analysis/snapshots/frozen_monthly_regimes_2009_2025.csv): NQ 월말 기준 194개 라벨
- [`forward_return_observations.csv`](../analysis/results/forward_return_observations.csv): 월·자산·horizon별 원 관측치
- [`conditional_forward_returns_summary.csv`](../analysis/results/conditional_forward_returns_summary.csv): 중앙값, 분위수, hit rate, ES10, 왜도와 꼬리 비대칭

재생성 명령은 다음과 같다.

```powershell
.\.venv\Scripts\python.exe .\scripts\build_conditional_returns.py
```
