# 대회 후 분석 범위

다음 작업은 2026 CME University Trading Challenge 종료 다음 날인 2026-10-31 전에는 시작하지 않는다.

## 확률형 레짐

HMM과 Markov Switching은 현재 상태의 유지·전환 확률을 추정하는 후보로 둔다. 실행 전에 월별 매크로 상태를 매 시점까지의 정보만으로 다시 적합하는 walk-forward 이력을 만들어야 한다. 상태 수 선택과 전환확률 보정 기준도 결과를 보기 전에 고정한다.

## FOMC 이벤트

단순 금리 변경폭만으로 FOMC surprise를 정의하지 않는다. 회의 직전 기대를 나타내는 자료와 target surprise, path surprise 정의가 필요하다. 기대 데이터가 없으면 CPI 단계와 같은 방식으로 결과 생성을 차단한다.

## 21일·63일 수익률

대회 중 주력 horizon은 3·5·10거래일로 유지한다. 21일과 63일은 대회 후 연구에 포함한다. 월별 신호에서 horizon이 겹치는 경우 Newey-West 표준오차를 사용하고, 겹치지 않는 하위표본으로 결과를 교차 확인한다. 가능하면 Yahoo 연속선물보다 실제 월물 또는 검증된 연속계열을 사용한다.

## 머신러닝과 딥러닝

비교 순서는 Elastic Net, LightGBM+SHAP, LSTM, Transformer다. 모든 모델은 같은 walk-forward 분할과 같은 평가 지표를 사용한다. 딥러닝은 단순 모델보다 추가 가치가 있을 때만 채택한다. 어텐션 가중치만으로 변수 중요도를 주장하지 않고 SHAP 또는 순열 중요도를 병행한다.

이 범위 잠금은 [`config/postcompetition_scope.yaml`](../config/postcompetition_scope.yaml)에 기계 판독 형태로 저장했다.
