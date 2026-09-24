# 레짐 전환 위험 오버레이

## 목적

전환 위험은 다음 레짐을 예측하는 확률 모형이 아니다. 고정된 K-means와 Economic Engine이 현재 판정에 얼마나 합의하는지, 각 판정의 1·2위 차이가 얼마나 작은지를 운영상 경고로 표시한다.

## 규칙

- `KMeans_Weak_Margin`: K-means 거리 신뢰도가 0.10 미만
- `Economic_Weak_Margin`: Economic Engine 1·2위 점수 차이가 0.02 미만
- `High`: 두 엔진의 레짐이 다름
- `Elevated`: 두 엔진은 같지만 한 개 이상의 마진이 약함
- `Low`: 두 엔진이 같고 두 마진 모두 기준 이상

경계와 같은 값은 약한 마진으로 보지 않는다. 두 신뢰도는 서로 단위가 다르고 확률도 아니므로 합산 점수를 새로 만들지 않았다. 이 단계에서는 포지션 배수도 정하지 않는다.

## 2026년 결과

2026년 1~8월은 두 엔진이 서로 달라 모두 `High`다. 2026-09-23에는 두 엔진이 `High_Inflation_Slowdown`으로 일치했지만 Economic Engine의 1·2위 차이가 0.001390에 불과해 `Elevated`다.

이 결과는 9월에 불일치가 해소됐다는 점과 Economic Engine의 최상위 두 시나리오가 사실상 경합 중이라는 점을 함께 보여준다. 9월은 부분월이므로 월말 전에 확정 판정으로 사용하지 않는다.

고정 결과는 [`analysis/snapshots/2026_transition_risk_2026-09-23.csv`](../analysis/snapshots/2026_transition_risk_2026-09-23.csv)에 있다.
