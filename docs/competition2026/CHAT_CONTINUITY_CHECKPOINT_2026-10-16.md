# 새 ChatGPT 대화 / Work 인계 체크포인트 — 2026-10-16 (KST)

## 최신 Work 구현 증거 — 2026-10-16 B+ v2 (먼저 읽기)

[구현 체크포인트](CHAT_CONTINUITY_CHECKPOINT_2026-10-16_BPLUS_IMPLEMENTED.md) → [실행 보고서·최종 CI](AXIS2_STAGE2_BPLUS_IMPLEMENTATION_2026-10-16.md) → [재현/복구 안내](AXIS2_STAGE2_BPLUS_RUNBOOK.md). 기존 설계와 새 Work 지시서 변경을 모두 보존했다. B+ v2 코드·Fake·PG·관제 검증을 구현했지만 Stage1 BLOCKED, 실데이터 전략 승인0, 외부 주문/계좌 접근0이다. 실제 OOS·대회 권한/호스팅·공식 주간 인정 기준은 아직 미검증이다. 아래 과거 체크포인트의 NOT IMPLEMENTED는 당시의 역사적 상태이며 최신 실제 범위는 위 보고서에 있다.


**저장소/브랜치:** junpyolee2003/CME-Financial-Market-Analysis / competition-mnq-2026 (비공개).
**설계 최상위 문서:** [Axis2 Stage2 B+ 통합 명세](AXIS2_STAGE2_BPLUS_DECISION_SPEC_2026-10-16.md).
**현재 구현 증거:** [Work 인계](WORK_HANDOFF.md) / [Stage1 QA](AXIS2_STAGE1_ABC_FINAL_2026-10-15.md) / [Implementation Report](IMPLEMENTATION_REPORT.md) / [결정 스키마](decision.schema.json).
이 문서는 **대화 합의와 인계 기록**이며 코드 구현, 모델 수익성 검증 또는 주문 승인을 증명하지 않는다.

## 1. 현재 위치 · 진행률

- 현재: **Axis 2 / Stage 2 / 질문 3 B+ 최종 통합 설계 완료, Work 실행·검증 인계 준비**.
- 사용자와 약속한 매번 표시할 주관적 추정치: **전략 상세 설계 약 85%, 전체 프로젝트 약 30%**. 수치가 실제 코드 완성도·운영 준비율이나 CI 성공률을 뜻하지 않음.
- 최신 확정사항은 B+ 통합 명세에 수록. 사용자가 이미 결정한 선택을 불필요하게 다시 질문하지 말 것.

## 2. 대화에서 사용자 확정한 내용

- 구조적 매크로 AI + 전술적 시장 AI + 상시 뉴스/이벤트 AI. **NQ 연속선물** 장기·단기 분석, **실제 MNQ 월물**에서 주문·체결·보호 가격 검증. 일봉 MA20/50/100/200, 볼린저밴드, 피보나치, 인과적인 추세선, 거래량, MACD. 5분봉 주력, 10/15분 보조, 1분/일봉/주봉/1시간 병행.
- 즉시 가격선 접근/터치 감시 → 일반 신규 진입은 레짐별 **완성된 5분봉 1~3개** 확인. 확인 정책은 미래 봉을 보고 사후 변경 금지. 별도 검증된 빠른 이벤트 전략 예외.
- 향후 **1개월 이벤트 상세 시나리오 + 최대 2~3개월 중기 전망**. 과거 PIT 이벤트 백테스트와 미래 가정 스트레스 테스트를 구별. 이벤트 직후 충격/되돌림에 일희일비하지 않고 기존 보유분의 임의 청산 금지. 하지만 사전 등록된 강제 Stop/최종 Take Profit/승인된 조기청산은 즉시 이행.
- 기존 포지션 청산·체결 대사 후 **C+ 전체 시장 분석**. 새로운 독립 setup_id/signal_id, 이미 사용한 signal 재사용 금지. 반복 손절·과잉매매 완충, 승인 이벤트 예외.
- 거래당 위험 비율 연구 후보: 현재 순자산 대비 기본 **0%, 0.05%, 0.10%, 0.15%, 0.25%**, 확대 **0.35% 및 0.50%**(엄격한 추가 OOS/손실분포/이벤트 검증). 연구 후보일 뿐 실제 주문 승인 아님.
- 대회 **초기 순자산 대비 -6% SOFT_PAUSE 및 조건부 재개, -10% HARD_LOCKOUT**. 강제 청산 트리거를 AI나 새 뉴스가 지연·무시하거나 손절을 넓히거나 목표를 이월할 수 없음. E0·손실 기록 재설정 금지.
- 전략군 TREND/BREAKOUT/PULLBACK/MEAN_REVERSION/EVENT/NO_TRADE. G0~G5 데이터/PIT, 논리·안전, 비용차감 Walk-forward OOS, CVaR·MDD, 이벤트/체결 스트레스, Shadow 검증. 연구/운영 승인 구분; NORMAL→REDUCED→PAUSED→RETIRED 성능 저하 자동 강등. 미승인 새 버전 자동 주문 승격 금지.
- 전략 최종 선택은 **B안**: 독립 안전 게이트 우선, 승인된 전략별 비용 차감 기대효용·위험 비교, 충돌 자체로 무조건 NO_TRADE하지 않음. 적격 롱·숏 중 나은 전략 선택을 평가하되 절대적 안전·기대성과 기준 불충족 시 NO_TRADE.
- 사용자 대회 안내 화면의 정확한 문구: **“수익률·MDD를 종합해 순위를 산정합니다. (주당 2회 이상 매매 필수)”**. Weekly Compliance Governor: 주초부터 주간 적격 **2회 이상 거래를 선제 관리**. 0/1/2+ 주간 상태와 잔여일을 감시, 충돌만으로 거래 기회 누락하지 않음. 공식 거래 인정 기준·주간 경계·점수 산식은 별도 검증 필요. 임의 체결 카운트/강제 비적격 거래/안전 게이트 우회 불가.
- 다수 승인 전략의 중복 신호·동일 방향 노출을 통제하고 기존 승인 버전 사이에서만 자동 교체 가능.

## 3. 실제 GitHub 코드/데이터 상태 — 혼동 금지

- Axis2 Stage1 QA는 PIT 결합 코드를 구현하고 최종 CI 성공, 실제 MNQZ26 1분 31,809행 및 완성 5/15분 자료 사용. 그러나 **Stage1 최종 BLOCKED**, research_approved=false, execution_permitted=false (LS 시간대·봉 의미·특별 세션·롤 등 외부 확인 미완).
- NQ 연속선물 장기 이력과 일봉 200MA / 실제 분봉·이벤트 PIT 데이터·롤 가격 연결 검증 부족. MNQZ26 단일 월물 = NQ 연속선물 아님.
- 기존 FakeBroker·기본 전략 연구·Next.js/FastAPI·ProgramGarden 오프라인 패리티는 있으나 실제 대회 DEMO 주문 라우팅/계좌·보호주문/호스팅 및 실데이터 OOS 수익성 검증이 완료됐다는 뜻은 아님.
- 현재 decision.schema.json v1.0.0은 수량 1계약 상한. 다계약 동적 정책은 **명시적 스키마 버전 업 + 코드/리스크/체결 테스트** 필요.
- **10월 18일까지 DEMO 주문·취소·정정·포지션 변경 금지.** 10월 19일 이후에도 검증·별도 사용자 1회 활성화 전 주문 불가. 실계좌/실자금은 절대 사용 금지.

## 4. 바로 다음 작업 — 개발/검증 순서

1. 통합 명세와 현재 코드의 gap analysis, 스키마 vNext 및 단위 안전 계약 설계. 현재 주문 잠금 해제 금지.
2. 전략 registry / release 및 runtime 상태 / 안전·기존 포지션 강제 청산 / 충돌 비교 / 주간 거래 인정 정책 / NO_TRADE 코드 구현.
3. 5분봉 1~3 확인과 이벤트 되돌림, C+ 전체 재분석, idempotent setup/signal, NQ 연속↔MNQ 가격 변환의 검증 가능한 모듈 작성.
4. 동적 위험 연구 비율과 -6/-10 상태기계, 실제 월물 기반 수량·수수료/슬리피지·브로커 보호·주문 대사 및 FakeBroker chaos 테스트.
5. 장기 PIT 자료 확보 후 G0~G5 OOS 실증 연구. 데이터 승인 불가면 차단/SHADOW 유지, 수익성 주장 금지.
6. Work 구현 후 CI/Chromium/ProgramGarden CodeNode parity 및 대시보드 관제. 실제 대회 클라우드/계좌·주문 연동은 별도 명시적 검증·승인 대기.

**앞으로 문서를 갱신할 때:** 날짜별 새 체크포인트 파일을 만들고 WORK_HANDOFF.md 최상단 최신 문서 포인터를 갱신. 사용자 확정 설계(DECISION), 코드/테스트 실증(EVIDENCE), 미해결(BLOCKER), 다음 단계(NEXT)를 반드시 구분.

## 5. 새 채팅 시작 텍스트 — 복사해서 사용

> GitHub 비공개 저장소 junpyolee2003/CME-Financial-Market-Analysis의 competition-mnq-2026 브랜치에 연결해 docs/competition2026/CHAT_CONTINUITY_CHECKPOINT_2026-10-16.md, docs/competition2026/AXIS2_STAGE2_BPLUS_DECISION_SPEC_2026-10-16.md, docs/competition2026/WORK_HANDOFF.md, Stage1 최종 QA 및 decision.schema.json을 먼저 읽어줘. 이전 채팅에서 합의한 CME MNQ 자동매매 Axis 2 Stage 2 B+의 결정사항을 이어가자. 이미 확정된 것을 재질문하지 말고 미확정/실제 구현된 사항을 구분해 Work 구현·검증 작업으로 진행해. 2026-10-19 전 대회 DEMO 주문 금지, 이후도 별도 실행 승인 전 주문 금지, 실계좌 금지. 매번 현재 위치, 전략 설계와 전체 프로젝트의 추정 진행률, 남은 단계를 짧게 표시해줘.

참고: 새로운 채팅에 이전 대화 전체가 자동 전달되는 것은 아니므로 GitHub 연결과 위 문서 조회로 문맥을 복구해야 한다.

## 6. 2026-10-16 이후 Work 실행 지시문 인계 추가

- **[AXIS2_STAGE2_BPLUS_WORK_EXECUTION_ORDER_2026-10-16.md](AXIS2_STAGE2_BPLUS_WORK_EXECUTION_ORDER_2026-10-16.md)**에 위 확정 B+ 설계를 실제 코드·테스트·CI·커밋으로 구현하라는 최종 Work 지시문을 보존했다.
- 이전 채팅에서는 이 지시문을 사용자에게 전달했고 Work에 복사·입력할 것을 안내했음. **Work가 실제 실행을 시작했는지, 어떤 코드를 커밋했는지, 클라우드에서 장시간 완료했는지는 확인되지 않음.** 새 채팅에서 GitHub 최신 커밋과 실제 Work 결과를 확인하라.
- 새 채팅은 위 **실행 지시문 + B+ 통합 명세 + 최신 CHECKPOINT + WORK_HANDOFF**를 함께 읽고 다음 구현을 재개. 한글로 진행하며 사용자 확인된 결정을 다시 묻지 말 것.
- 이 대화의 핵심 결정/현재 체크포인트를 저장한 것이며, 과거 채팅의 모든 문장을 원문 전사한 것은 아님.

