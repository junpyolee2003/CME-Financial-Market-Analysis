# Axis 2 Stage 2 B+ v2 — 실제 구현·실행 보고서

**판정: OFFLINE_IMPLEMENTED_AND_TESTED / REAL_STRATEGY_APPROVAL_BLOCKED.** 실제 코드를 실행한 결과이며, 승인된 실데이터 전략은 **0개**, 실제 주문·정정·취소·계좌 접근은 **0건**이다. 개막일 후에도 자동 활성화되는 코드·주문 노드는 없다. Stage 1 BLOCKED, research_approved=false, execution_permitted=false는 보존했다.

시작 HEAD `e185d10d41f2d88d94a23d653132223704e4d313`, 작업 중 추가된 최종 Work 지시서·체크포인트·인계 변경을 읽고 `adeb01643e2b021e63bfbb28705252e35ead9161`을 새 부모로 사용했다. 최상위 확정 B+ 명세, CHAT_CONTINUITY, WORK_HANDOFF, Stage1 최종 QA, IMPLEMENTATION_REPORT, 기존 v1 스키마와 엔진을 읽었다. NASDAQ100·팀원 브랜치·기존 동결 모델·실데이터 원본은 변경하지 않았다.

## 실제 구현 범위

| 요구 | 실행 가능한 구현 | 실제 검증/경계 |
|---|---|---|
| A 3계층·가격 책임 | `bplus/context.py`, `market.py`, `technical.py`, `engine.py` | 기존 Axis1 구조 매크로·교차자산/금리 전술·공통 뉴스 재사용. 당시 PIT는 false로 유지. 7개 프레임의 완료·최신성·해시, NQ 연속→동일 만기 MNQ 동기 offset 검증. 실패 NO_TRADE |
| 기술 지표 | MA20/50/100/200·기울기/이격, BB, ATR, MACD, 거래량, 확정 pivot 기반 Fibonacci/추세선 | 200개 미만이면 MA200 null. 보조 Yahoo 일봉은 관측일 라벨·비PIT·MNQ 체결 가격 아님. 실제 승인된 장기 NQ/분봉 피드는 아직 없음 |
| B 진입·이벤트 | `signals.py`, `events.py` | 최초 돌파에서 1/2/3개 정책·가격·ATR 버퍼 고정, 터치 WATCH, 완료 5분봉 경계 유지/갭/시간초과 무효화. 30일 상세·90일 중기 이벤트 구조, 발표/수신/정정 as-of. 되돌림 분류가 청산 명령으로 바뀌지 않음 |
| C 승인 선택 | `policy.py`, `engine.py` | 6전략군. 승인·레짐·G0-G5·동일 15분 horizon의 순비용 R 단위 기대 하한/CVaR/MDD/불확실성/상관·churn 비교. 충돌 자체 veto 없음, 음의 절대 우위 NO_TRADE, 다수 전략을 수량 합산하지 않음 |
| D 주간 규정 | `weekly.py` | 주문 요청 제외, 확인된 execution_id 중복 제거, 부분체결을 정책별 주문/완결 거래로 묶음. 공식 기준 미검증이면 count=null, RULE_UNVERIFIED. 부족 시 적격 후보 평가 빈도 우선, 한도 우회 없음 |
| E 위험·계약 수 | `risk.py`, `broker.py`, `policy.py` | E0 고정 -6% SOFT_PAUSE, -10% 영구 HARD_LOCKOUT. 별도 1% 일 손실 보호, 연속 손절 축소·중지, 조건부 제한 예산 재개. 7개 위험 비율은 연구 후보. $2/pt·.25tick·비용·스트레스·증거금·보유/미결 위험을 고려한 정수 수량 |
| 보호·체결 | v1 FakeBroker의 SQLite 트랜잭션/감사/스냅샷 재사용한 별도 `BPlusFakeBroker` | 실제 정수 부분체결, lot별 진입 전 고정 거리→체결 시 stop/최종TP 확정·불변, stop-first/gap, 즉시 tick 보호 우선. 승인 threshold/hash의 조기/부분 청산과 유리한 stop 조임만. 기존 v1 submit API로 v2를 우회할 수 없음 |
| F 승인·강등 | `validation.py`, `study.py`, engine 건강 상태 | G0-G5 판정, 순복리/CVaR/MDD, 기존 purged expanding folds 재사용·embargo 추가, 계획 hash 선등록·holdout 1회 소비. 운영 NORMAL→REDUCED→PAUSED→RETIRED, release 상태 별도. 자동 신규 승인 없음 |
| G C+ | `engine.py`·영속 consumed ledger | 모든 청산 후 체결 대사·후속 시각의 매크로/전술/뉴스+7프레임 재평가. 동일 setup/signal 재사용 차단, 원래 수준을 재통과해야 재무장. 고차 시간봉의 새 생성과 재평가는 구분 |
| 실행 소유·장애 | SQLite owner/expiry/증가 fencing token | 동일 DB에 대한 Python/PG 이중 소유·오래된 submit/cancel/fill 차단. UNKNOWN·단절·수량 불일치 시 신규 위험 차단. **서로 다른 호스트/DB 간 분산 fencing은 미구현/미검증** |
| H PG·관제 | 실제 2.6.5 CodeNode 12사례, FastAPI `/api/v1/trading/bplus`, Next `/trading` | Python과 같은 portable selector/sizing 소스. PG broker/credential 노드 0개. 전체 학습 모델/영속 coordinator의 hosted 이전 성공은 주장하지 않음 |

## v1/v2 호환성

기존 `decision.schema.json` 1.0.0, `RiskPolicy`의 1계약 불변 상한, v1 FakeBroker/OrderLedger 코드는 유지했다. `decision.bplus.v2.schema.json`은 FAKE_PAPER/외부 실행 false 전용이며 다계약 정수·설정 cap·스냅샷 간 일치를 별도로 검증한다. `portable.validate_decision`은 버전을 명시적으로 분기한다. v1 quantity=2 거절, v2 다계약 수용, 두 버전의 execution 잠금, 활성 v1 자동 마이그레이션 거부를 테스트했다. v2는 다른 DB에 저장한다.

## 테스트와 실제 실행

- Python `tests/trading` **191개 통과**: 기존 141개 + 새 B+ 50개. 기존 백엔드 회귀 **244개 통과**, 과거 Git 객체가 없는 로컬 동결 파일 비교 1개 제외. CI는 전체 이력으로 원래 비교를 다시 실행한다.
- Next.js **56개 테스트 통과**, 타입검사·프로덕션 빌드 성공. 새 관제는 인정 거래 미확인/null과 관측 체결 수, 연구·실제·가상 상태를 구별한다.
- 실제 ProgramGarden 라이브러리의 CodeNode **12개 dry-run PASS**, 선택·다계약·충돌·음의 기대·무승인·UNKNOWN·soft/hard·증거금·확대/0위험 사례의 Python 결과 전체 일치. 기존 9사례 패리티도 CI에서 유지한다.
- 통합 CLI를 두 번 실행해 초기 선택·다계약 예약·1계약 부분체결·이벤트 되돌림 중 유지·강제 stop·C+ 재분석 transcript가 일치했다. `bplus_qa_report.json`은 **SYNTHETIC_ENGINEERING_QA_NOT_PROFITABILITY**다. 합성 승인·가격·기대값으로 실제 수익성/전략 채택을 주장하지 않는다.
- 로컬 Chromium은 다운로드 ZIP 손상으로 설치에 실패했다. 브라우저 성공으로 보고하지 않았으며, 최종 GitHub CI에서 production Next/FastAPI를 대상으로 기존 2개+새 B+ 1개를 다시 검증한다.

### T01–T15 대응

T01 PIT/미래 뉴스·정정 차단; T02 월물/가격 bridge 거절; T03 1/2/3 확인·동결/무효화·재사용; T04 이벤트 되돌림 보유; T05 tick stop/최종TP 우선; T06 충돌/중복 노출·NO_TRADE; T07 주간 0/1/2·부분/중복·경계·규정 미확인; T08 비용·증거금·미결/현재 위험·정수; T09 E0 soft/hard·조건부 재개·갭 초과; T10 purge/embargo·계획 사전 고정·holdout 재소비 거절; T11 강등/퇴역·미승인·exit 정책; T12 부분/UNKNOWN/불일치/단절·재시작·이중 소유; T13 외부 submit/cancel/modify/flatten 잠금; T14 API·관제; T15 schema·CI·2회 해시 재현을 자동화했다. 이 목록의 통과 범위는 단위/Fake/오프라인 검증이며 실브로커 기능 인증이 아니다.

## 검증되지 않은 기능·외부 차단

1. Stage1 LS 시간 정의·봉 종료·특별 세션·무거래/롤 정책은 그대로 BLOCKED. 이를 true로 주입해 엔진을 여는 것도 거절한다. 실제 NQ 연속 장기/분봉·MNQ 동기 bridge·뉴스/이벤트 PIT 부족.
2. 현재 Axis1 레짐·뉴스는 설명 문맥이며 5분 수익 확률이 아니다. 새 학습 AI·실데이터 OOS 수익성·기준선 대비 B+ 5종 실제 ablation·이벤트 통계 검정은 **미완/INSUFFICIENT_EVIDENCE**. 연구 임계치·손절/ATR·수수료·증거금·resume 완충은 미승인 연구 가정이다. 실제 전략 자동 채택은 없다.
3. 공식 신규/청산/부분체결 인정 기준·주간 시작/종료·순위 산식 미확인. 사용자 제공 주당 2회 문구는 보존했다. 공개 검색과 공동 주최 발표(https://www.etnews.com/20260923000108)만으로 세부 규정을 인증하지 않았다. 기본 RULE_UNVERIFIED이며 두 번을 보장하거나 강제로 생성하지 않는다.
4. LS 대회 전용 데이터/계좌/주문/보호주문/부분체결 WS 권한, 실제 broker-authoritative 대사와 호스팅은 미검증. 주문 어댑터는 기존 LockedCompetitionBroker 그대로다. 실제 다중 호스트 fencing/단일 실행 배포도 별도 필요하다.
5. 빠른 1분 이벤트 전략의 실제 승인은 없으며 일반 엔진은 5분 확정봉만 사용한다. 전체 ML의 PG 네이티브 이식·대회 보드 import·Docker/상시 클라우드 운용 성공을 주장하지 않는다.

## 다음 작업 우선순위

P0: 공식 시간·세션·롤/PIT 및 주간 인정 규칙 증거 확보 → P1: 공통 사전등록 데이터와 고정 holdout에서 비용·CVaR/MDD·이벤트 ablation/WFO → P2: shadow 실시간 일치와 복구·다중호스트 실행 소유 검증 → P3: 대회 권한/보호주문 검증 후 별도 명시적 사용자 활성화 심사. **개막 전 외부 주문 0건, 개막 후도 별도 승인 전 0건**이다.

실행·복구 절차는 [B+ RUNBOOK](AXIS2_STAGE2_BPLUS_RUNBOOK.md), 최신 인계는 [구현 체크포인트](CHAT_CONTINUITY_CHECKPOINT_2026-10-16_BPLUS_IMPLEMENTED.md)를 참조한다. GitHub 커밋과 최종 CI 결과는 아래 검증 기록에 추가한다.

## 재현·코드 보호 확인

합성 통합 시나리오의 transcript SHA256: `c387221c2f2761c4861c641c6d74094f8869970cd509770e81c5337d465b5ad7`. 2회 결과가 동일하며 초기 가상 수량 3계약, 1계약 부분체결 후 이벤트 되돌림 보유·강제 손절과 C+ 10구성요소 재평가를 실제 실행했다. 실제 장기/분봉 데이터의 전략 성과가 아니다. 원격 변경 비교에서 보호된 모델/원본 실데이터/기존 v1 스키마 경로 변경은 0개였다. 기존 인증된 가상 비상정지 API도 v1/v2의 알려진 가상 미결 주문을 함께 중지하며, 보호와 UNKNOWN 대사는 유지한다.

## 최종 커밋·GitHub CI — 검증 완료

- 주 구현: `36d3313768ba8cd958a742a4df5ccc38c6310eab`.
- 최종 실행 코드: `8366aeb1196eb7f252a99252f095ae666da70337` — 실제 NQ/MNQ 월물 호가의 결측/비정수 틱(0.25)도 명시적으로 차단했다.
- [최종 CI 38782005919](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/actions/runs/38782005919) **4개 job 모두 SUCCESS**. Python 매매191 + Stage1 26 + 전체 이력 백엔드245, 프런트56, Chromium3 통과. 타입검사·프로덕션 빌드 성공. 기존 PG9 + B+12 사례의 실제 CodeNode 패리티 성공. 로컬에서 없던 Git 역사 비교와 브라우저 실행은 CI에서 모두 확인했다.
- 최종 문서/검증 메타데이터 저장은 별도 docs-only 커밋이며 실행 코드는 위 SHA와 같다. `bplus_ci_results_2026-10-16.json`과 `bplus_execution_manifest.json`에 근거를 고정했다.

이번 납품은 코드·가상 실행·관제·오류 회귀의 완료다. **훈련된 B+ 실데이터 전략 채택·수익성·대회 계좌 운용 준비의 완료는 아니다.** 실제 계좌 접근/주문/정정/취소는 0건이며 Stage1·규정·권한 차단은 유지한다.
