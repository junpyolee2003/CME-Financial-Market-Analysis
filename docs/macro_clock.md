# 성장×물가 2×2 매크로 시계

## 역할

매크로 시계는 [`macro_regime_v2_2026-09-23`](precompetition_baseline.md)의 보조 해석층이다. 고정된 Economic Engine의 `Growth_Momentum`과 `Inflation_Momentum`만 사용하며 K-means 또는 최종 레짐을 다시 적합하거나 덮어쓰지 않는다.

이 시계가 답하는 질문은 “성장과 물가의 **방향**이 현재 어느 조합인가?”이다. 기존 최종 레짐은 수준, 방향, 금융긴축, PCA 군집을 함께 반영하므로 두 결과가 다를 수 있다.

## 분류 규칙

두 입력은 2025-12-31까지의 고정 보정기간으로 표준화된 z-score다. 경계는 정확히 0이며, 0과 같은 값은 Rising으로 분류한다.

| 성장 모멘텀 | 물가 모멘텀 | 코드 | 시계 |
|---|---|---|---|
| `>= 0` | `>= 0` | G+_I+ | Reflation |
| `>= 0` | `< 0` | G+_I- | Goldilocks_Disinflation |
| `< 0` | `>= 0` | G-_I+ | Stagflation_Pressure |
| `< 0` | `< 0` | G-_I- | Disinflationary_Slowdown |

`Clock_Boundary_Distance`는 두 축 중 가까운 축까지의 거리다. 이 값이 0.10 이하이면 `Clock_Near_Boundary=True`로 표시한다. 0.10은 판정을 바꾸는 중립 구간이 아니라 작은 수정이나 다음 발표로 사분면이 바뀔 가능성을 보여주는 경고 기준이다.

## 2026년 적용 결과

저장된 노트북 출력의 상태값을 사용한 결과는 [`analysis/snapshots/2026_macro_clock_2026-09-23.csv`](../analysis/snapshots/2026_macro_clock_2026-09-23.csv)에 고정했다.

| 기간 | 시계 | 경계 근접 | 해석 |
|---|---|---:|---|
| 1~3월 | Goldilocks_Disinflation | 3월 | 성장 개선·물가 둔화 |
| 4월 | Reflation | 예 | 성장·물가 동반 가속 |
| 5월 | Stagflation_Pressure | 예 | 성장 둔화·물가 가속 |
| 6~7월 | Reflation | 7월 | 성장·물가 동반 가속 |
| 8~9월 | Goldilocks_Disinflation | 아니오 | 성장 개선·물가 둔화 |

2026-09-23 시계는 `Goldilocks_Disinflation`이지만 기존 최종 레짐은 `High_Inflation_Slowdown`이다. 이는 오류가 아니다. 2×2 시계는 물가 **모멘텀의 하락**을 표시하고, Economic Engine과 K-means는 여전히 높은 물가 수준, 금융긴축과 더 넓은 상태공간을 반영한다. 따라서 운용 시에는 “높은 물가 레짐 안에서 물가 압력이 둔화하는 방향”으로 읽는다.

9월 행은 `Partial_Month_Snapshot`이므로 월말 확정치로 취급하지 않는다.

## 사용 예

```python
from src.regime.clock import classify_frame

clock = classify_frame(macro_state)
```

함수는 입력 행을 삭제하지 않는다. 두 모멘텀 중 하나가 결측이면 시계 관련 열도 결측으로 남긴다.

## 검증

현재 환경에서 Python을 실행하지 않고도 고정 스냅숏을 독립적으로 확인할 수 있다.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\verify_macro_clock.ps1
```

검증기는 각 행의 부호로 사분면과 경계 근접 여부를 다시 계산하고, 최신 행의 부분월 표시를 확인한다.
