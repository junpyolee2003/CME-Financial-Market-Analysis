# 2026-10-17 — 자동매매 엔진 베타 / ProgramGarden 이관 전 작업 계획

> 범위: **계좌 비접근, 가상주문 전용, 연구 승인 0, execution_permitted=false.**
> 본 문서는 오늘 목표와 검증 기준을 정의하며 완료를 선언하지 않는다. 내일(10월 18일) ProgramGarden 실제 앱에서의 연동은 별도 실증 대상이다.

## P0 — 현재 시스템 상태와 완료 정의

- 고정 브랜치: `competition-mnq-2026` 코드 `69854724c4924b6714c0a6b0f2257ebd45f386b5` 기준. 이 작업은 별도 리뷰 브랜치에서 수행.
- 완료의 의미: 분석 입력 → 저장 모델 예측/후보 → B+ selector → RiskGate → FakeBroker → W3 감사/영속성 → 상태/복구를 **오프라인 연구/합성 QA에서 검증**하고 PG 이관용 계약/절차 확보.
- 완성이라고 칭할 수 없는 것: 진짜 Forward 0, NQ 연속 분봉 인증 0, 실제 뉴스 0, 독립 최종 OOS 0, 승인 모델/전략 0, LS/DEMO 주문 0. 실제 수익성·운영 준비·PC 종료 후 실행은 증명되지 않았다.
- Python W3 저장 정책은 `InstrumentedRuntime`에 적용되지만 현재 W2 `supervisor`/배포 이미지는 `ManagedRuntime`과 Python 3.11이므로 운영 통합이 별도 과제. ProgramGarden cloud는 자체 workflow 호스팅과 사용자 임의 Python/SQLite 호스팅을 혼동하지 않는다.

## 단계와 수용 기준

| 순서 | 작업 | 구체 산출물/완료 기준 |
| --- | --- | --- |
| P0 | 기존 소스·테스트 갭 감사 | 동결 계약, 위험/클라우드/브로커 차단점 기록 |
| P1 | 연구 전략의 SHORT 손익 부호 수정 | 롱/숏 수익·손실·비용 1/4배 회귀; 과거 W1 수익성 요약을 새 결과로 대체하지 않음 |
| P2 | 데이터·예측·선택·RiskGate 안전 통합 | 누락·지연·미승인/결측 입력은 NO_TRADE; 승인·계좌 접근·신규 학습 금지 |
| P3 | W3 운영 경로 보강 | 기존 원장 무단 이관 금지, 새 QA 원장, WAL/체크포인트·감사·fence·손절/익절 불변 검증 |
| P4 | 무인 유한 가상 실행기/상태 가시화 | fail closed, 자동 재주문/원장 초기화 금지, 안전한 종료 및 파일로 남는 증거 |
| P5 | CI·내일 PG 이관 문서 | 실제 테스트 수·SHA·미달 항목 기록; pg local/native/hybrid/hosted 차이와 내일 확인 절차 |

## 사용자 로컬에서 이미 수행한 검증 (새 CI 검증과 구분)

- WSL2 Ubuntu24.04 / ext4 / Python3.12.3 / SQLite3.45.1. R1 ZIP SHA256 `950474baa0a22c2820aa1afb1daf0240f789e4d45bda90ea5f745a2627e828e1`.
- W3 재생: 100회 smoke+감사 PASS; 2,325회 전체 재생 **2개 독립 새 로컬 원장 PASS**; 전체 첫 로그 307,041개 record, checkpoint 24회/미종료 트랜잭션0. 두 번째 전체의 별도 감사 검증은 미보고.
- 합성 장애 QA 9/9 PASS; 첫 원장 정상 WSL shutdown/reboot 이후 파일 SHA256 6/6 및 원장·스냅샷·복원본 logical hash 일치.
- 로컬 수행/사용자 제공 출력이지 원격 CI, 실제 24h soak, 전원 장애, 독립 물리 영속 volume 증거가 아니다. G-INT3 BLOCKED 유지.

## 사용자 확정 안전 불변 조건

- MNQ만 대상, NQ는 분석용. E0 -6% SOFT_PAUSE / -10% HARD_LOCKOUT, 보호 stop/TP 및 보호 tick 우선, 불명확한 주문·중복·C+·fencing 차단.
- 2026-10-19 자동 주문 활성화 금지. 별도 사용자 명시승인+독립 게이트 전 LS/DEMO 계좌 접근·주문·취소·정정·청산 금지.
- Stage 공학 진척: S0 70/S1 80/S2 85/S3 20/S4 80/S5 5/S6 45; 가중 59.5%. 검증률은 공통 기준 분모 부재로 임의 산출 금지.
- 클라우드 무료 쿠폰 없음. 현재 운영 서버 미선정 및 24h 검증 미실시.

## P1 연구 회계 수정 주의

`services/trading/bplus/w1/research.py` v1 종료 PnL에 포지션 방향 부호가 없어 SHORT 양/음이 뒤집힐 수 있었다. v2는 가격 차이에 `sign`을 곱하고 기존 fill/slippage 및 왕복 커미션을 유지한다. 과거 v1 55-trade/비용 시나리오 숫자는 **SUPERSEDED_FOR_STRATEGY_PROFITABILITY**, 원본 아카이브·과거 receipt는 변경하지 않는다. 실제 R1 재연구는 새로운 출력 경로에서만 실시하고 별도 검증 후 보고한다. W3 동결 핵심 no-trade/core/forecast 결과를 근거 없이 수정하지 않는다.

## 2026-10-17 Work 실행 규칙 추가

- 자세한 실행 지시: [BETA_ENGINE_WORK_ORDER_2026-10-17.md](BETA_ENGINE_WORK_ORDER_2026-10-17.md).
- 고정 수용 매트릭스: [BETA_READINESS_MATRIX_2026-10-17.json](BETA_READINESS_MATRIX_2026-10-17.json).
- 두 개의 다른 진행률을 표시: (1) 실제 S0~S6 전체 개발과 해당 검증 게이트, (2) 당일 'ProgramGarden 이관 전 오프라인 베타' 수용 체크리스트만 대상으로 한 정량 완료율. 외부 소스 부재/실제 Forward0/독립 OOS0/cloud 미배포를 전체 100%로 올리지 않는다.
- Work는 P0~P5 작업과 CI 테스트를 수행하되 LS·실계좌·모의계좌 호출/주문은 전부 0. PR 검토 없이 기본 브랜치 자동 병합 금지.
