# AI 기반 MNQ 방향 예측과 DEMO 연동 구조

MNQ 가격, 뉴스, 거시 지표를 바탕으로 P·PN·PM·PMN 네 모델이 방향 점수를 계산합니다. 관측 시각을 맞춘 뒤 모델별 방향을 결합하고, FastAPI 읽기 전용 계약을 통해 ProgramGarden에 방향·계산 시각·신선도 정보를 전달하는 구조입니다.

## 구현 탐색

- [4계열 점수 결합](services/trading/bplus/work15/four_family_live.py)
- [FastAPI 연구 서비스](services/trading/bplus/work15/service.py)
- [ProgramGarden 읽기 전용 연동 계약](docs/WORK15_PROGRAMGARDEN_DIRECTION_READONLY_WIRING_20261025.md)
- [검증 단계 및 정의](docs/WORK15_FINAL_AUTOMATION_ACCEPTANCE_PLAN_20261025.md)

## 모델과 실행 계층

모델별 LONG·SHORT 예상 순수익 점수 차의 부호로 투표합니다. 동률에서는 점수 차의 합을 사용하고, 합계도 같은 경우 P의 방향을 따릅니다. FastAPI는 연구 방향과 시각 정보를 전달합니다. DEMO 계좌·미체결·포지션과 거래 상태는 별도 계층에서 대조합니다.

리뷰용 JSON은 24개 노드와 23개 연결을 담은 구조 참조본입니다. 주문 노드와 인증·접속 설정을 제거했습니다. 이 연구 구조는 주문 체결이나 투자 수익을 증명하는 자료로 사용하지 않습니다.
