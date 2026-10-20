# Work15 — 새 Work 인계 (2026-10-21)

## 목적
기존 ProgramGarden 프로젝트 **「JPLEE의 AI 자동매매 알고리즘」**의 실제 저장된 워크플로우를 원격 브라우저에서 열어, Work15 네 AI 모델(P, PN, PM, PMN)의 통합 연구 API를 기존 신호 수신/분석 표시/HOLD 분기에 연결하고 **기존 프로젝트에 저장**한다. 기존 주문, 인증, 손절/익절, 보호청산 경로는 변경하지 않는다.

## 현재 완료된 항목
- GitHub 작업 브랜치: `work15-programgarden-model-inference-20261018`.
- 네 모델이 동일 기준 시점에서 **연구용 조기 추론**을 실행함. 조기 추론은 보존된 전처리기의 결측 대체를 쓰며 아직 실거래용 입력 검증이 완료되지 않았다.
- 네 모델 통합 결과 처리: `scripts/work15_o3103_four_family_research.py`.
- HOLD-only ProgramGarden JSON: `scripts/work15_four_family_pg_research_handoff.py`.
- 15분 간격 연구 결과 게시: `scripts/work15_publish_four_family_research.py`.
- 서비스에 읽기 전용 `GET /v1/research/four-family` 추가: `services/trading/bplus/work15/service.py`.
- 사용자가 확인한 VM 상태: 연구 게시 완료, 모델 타이머 활성, API 서비스 활성, 연구 JSON 파일 존재, 연구 게시 systemd oneshot 종료코드 0.
- API에서 **실제 인증 HTTP GET 성공을 직접 출력한 증거는 아직 없다**. 엔드포인트의 코드 반영과 서버 실행은 별도 확인됨.
- 이전 Work 원격 브라우저가 `unavailable`로 중단되었으며 **ProgramGarden 노드 수정/저장은 아직 0건**.

## 새 Work의 3단계 작업
1. 원격 브라우저 가용성부터 확인. `unavailable`이면 중단 후 장애만 보고한다.
2. 기존 프로젝트의 **현재 저장된** 워크플로우 버전, 노드, 연결을 읽는다. GitHub의 기존 workflow.json은 참고자료이지 UI 최신 버전이 아니다.
3. 기존 Bearer 인증/서버 주소를 그대로 사용하여 `GET /v1/research/four-family` 수신 노드를 연결한다. 비밀 토큰을 메시지, GitHub, 보고서에 기록하지 않는다.
4. 응답: `status=FOUR_FAMILY_RESEARCH`, `research_freshness`, `research_decision_at`, `four_family_comparison`, `programgarden_research_handoff`, `pg_signal`을 파싱하고 네 모델별 비교 점수/결측 기술지표/시점을 표시한다.
5. `analysis_complete=true`는 **연구 완료**일 뿐 주문 승인이 아니다. `ready=false`, `HOLD`, 수량 0, `execution_permitted=false`를 유지한다. 오류, 오래된 데이터, 파싱 실패는 HOLD 처리.
6. 기존 주문·체결·claim·journal·보호·청산 노드 유지. 실제로 저장 후 변경한 노드와 연결, 저장 버전을 보고한다.

## 중요한 최종 계약 수 정책
**MNQ 최대 1계약을 최종 운영 정책으로 적용하지 않는다.** 사용자의 최종 요청은 DEMO 계좌의 실제 가용증거금, 계약당 현재 필요증거금, 손절 거리별 손실 한도, 기존 보유 포지션과 미체결 주문의 노출을 고려한 **동적 계약 수 산정**이다. 현재는 HOLD 수량 0과 주문 잠금을 유지하며 임의 수량 생성 금지.
기존 서버 코드 중 `signal_contract.py`의 `le=1`, `protective_executor.py`의 `quantity!=1` 등은 **4단계에서 위험관리·진입·부분/전량 청산 전체와 함께** 수정해야 한다. 3단계에서는 고정 1계약을 전제로 새 분기를 만들지 않는다.

## 이후 4단계
기존 `research_order_bridge.py`, `cloud_order_loop.py`, `protective_supervision.py`, `protective_executor.py`, 계좌/미체결 주문 조정 모듈을 활용해 승인 가능한 AI 전략 판단, 위험 예산, 동적 수량, 실제 주문, 손절·익절·청산을 연결한다. 기존 코드/계좌를 재구축하지 않는다. 조기 연구 점수를 실거래 승인으로 자동 승격하지 않는다.

## 참고
- `docs/WORK15_STEP3_PROGRAMGARDEN_HANDOFF_20261019.md`
- `docs/competition2026/work15/ProgramGarden_Work13_Work14_Integrated_Workflow.json`
- `docs/competition2026/work15/ProgramGarden_Node_Contracts.csv`
- `deploy/systemd/work15-o3103-model-research.service`

## VM 반영
이 인계 문서는 GitHub에 저장한다. VM은 이 채팅에서 직접 SSH 할 수 없으므로, 사용자가 VM에서 `git pull --ff-only origin work15-programgarden-model-inference-20261018`을 실행하면 동일 문서가 내려받아진다. 문서 동기화만으로 API 재시작은 필요 없다.
