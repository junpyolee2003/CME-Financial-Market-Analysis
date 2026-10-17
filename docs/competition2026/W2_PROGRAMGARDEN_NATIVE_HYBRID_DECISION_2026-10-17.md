# W2 ProgramGarden 네이티브·하이브리드 검증 — 2026-10-17

판정: **로컬 SDK 모델 이식 PASS / 호스팅 보드 BLOCKED_BY_HOST_ACCESS / 전체 구조 ARCHITECTURE_DECISION_PENDING**. Python Shadow 기본 경로를 유지한다. 호스트 접근 불가만을 이유로 하이브리드를 운영 승인하지 않는다.

요청 보드는 공개 홈페이지로 이동하고 로그인 링크가 표시됐다. 로그인·보드 수정·실행·credential 조회는 하지 않았다. [접근 증거](w2_pg_hosted_access.json). programgarden2.6.5/core2.6.2/finance2.0.2의 실제 WorkflowExecutor/CodeNode 및 HTTPRequestNode를 사용했다.

## 실제 저장 모델 이식

Ridge·Logistic·LightGBM·XGBoost × 5/15/60분 × 6 fold = **72개 Outer 모델 대표 추론 PASS**. 원본 최종 모델 12개는 해시만 확인하고 과거 학습 구간에 추론하지 않았다. JSON 선형·트리 산술, clipping/imputation/scaling/calibration과 동일 목표 4모델 앙상블을 이식했다. 예측·앙상블 해시 및 FLAT·0수량·거절 사유는 100% 일치한다.

완료된 5/15분 기술 특징 44개+CFA8, 6시점 **312개 셀**을 독립 재계산했다. 최대 절대 오차 4.384270724244743e-13은 사전 고정 1e-9 이내다. 실제 입력 없는 일봉·1시간·매크로·뉴스 전체를 다시 수집하거나 132개 모든 특징을 네이티브 생성했다고 주장하지 않는다. 원본 전체 모델 입력 snapshot은 변경하지 않았다. segment·완료봉·MA200 warmup·EMA seed·pivot 확인 지연을 지킨다.

6개 12-expert workflow 시간은 약 0.144~0.432초다. payload 약 0.53~0.56MB. 이는 데이터 로드·SDK·기준 계산이 포함된 로컬 프로세스 실험이며 호스팅 CPU/memory 제한이나 실제 수신 지연 SLA가 아니다. parent RSS는 high-water 관측이고 자식 RSS는 미측정 null이다.

기본 CodeNode sandbox는 numpy/pandas/LightGBM/XGBoost/sqlite3/pathlib/urllib/open을 차단했다. 우회하지 않고 순수 JSON 산술을 사용했다. 예외·0.05초 제한 timeout·worker respawn 후 복구를 실제 SDK에서 확인했다. 상태 영속성/주문 코디네이터 전체의 CodeNode 이식은 검증되지 않았다.

## 하이브리드

실제 SDK HTTPRequestNode → 127.0.0.1 전용 Python Coordinator의 STATUS/PROCESS/동일 PROCESS 재시도/KILL/SNAPSHOT **5/5 PASS**. 기존 BPlusEngine·RiskGate·정확한 FakeBroker를 재사용한다. 계좌·브로커 노드는 없고 private ephemeral QA capability만 메모리에 생성했다. 외부 계좌 요청 0, 외부 주문 0이다. SYNTHETIC_QA의 fake intent는 실제 데이터 전략 승인·실제 주문이 아니다.

RPC는 역할·월물·manifest·해시·request/event ID를 고정한다. 중복은 저장 결과를 반환하고 UNKNOWN은 재전송하지 않는다. 위험 정지·보호 tick은 느린 모델 계산과 분리한다. 원격 PG 호스트가 로컬 127.0.0.1에 접속 가능하다는 의미는 아니며 실제 배포 시 별도 검토된 private transport가 필요하다.

기존 PG QA46 + 신규 native13 + hybrid5 = **64 SDK QA**. 실제 시장 모델72/312셀은 이 합성 QA 수와 별도로 집계한다. [native 결과](w2_pg_native_report.json), [hybrid 결과](w2_hybrid_qa.json). 호스팅 import·모델 크기·실행 시간·상태 저장·복구와 사용자 보드 권한 확인 후에만 구조를 확정할 수 있다.
