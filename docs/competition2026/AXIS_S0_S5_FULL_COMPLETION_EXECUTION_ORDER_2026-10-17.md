# S0~S5 실제 개발·검증 100% 목표 — 2026-10-17 실행 계획

**상태: EXECUTION_STARTED · 완료 선언 아님.** 사용자의 목표는 ProgramGarden 이관(10/18) 전에 S0~S5 전체 기능·검증을 100%로 만드는 것이다. 현 시점 실제 전체 Stage 추정 70/80/85/20/80/5/45%, weighted59.5%. 기존 오프라인 이관 26/26은 별도 분모이며 전체 Stage 승인 100%와 동치가 아니다.

## 작업 브랜치 및 안전 경계

- 개발 기준: `beta-offline-20261017-programgarden-handoff@6fa8d91f85e95dc6f1dd9d4be725e165824e5420`, 4/4 CI success run `39020196815`, PR #3 Draft 보호.
- 신규 개발: `axis-s0-s5-evidence-hardening-20261017`, 별도 Draft PR. 기본 브랜치·동결 R1/W1/W2/W3 데이터·모델·기존 receipt·Gold 원자료는 덮어쓰지 않는다.
- 계좌·DEMO·실계좌 호출/조회/주문/취소/정정/청산 전부 금지. `execution_permitted=false`, 모델·전략 승인 0, G-INT3/4/5 차단 유지. 10/19도 자동 주문 활성화하지 않는다.
- 실제 새 독립 OOS 관측 0, NQ 연속선물 0, 실제 PIT 뉴스 0. 프로그램으로 이 사실을 '해결'했다는 거짓말 금지.
- 각 작은 작업마다 전체 S0~S6 막대, 현재 해당 작업의 **검증된 조건 / 고정 조건**, CI 상태 및 누락 외부 데이터 표시. Stage 전체 퍼센트 변경에는 실증 근거와 수용 조건 충족이 필요하다.

## 의존성 지도

`S0 NQ·macro PIT` + `S1 MNQ 정상 시각·roll` + `S3 news timeline` → `S2 feature/model OOS` → `S4 signed costs/RiskGate` → `S5 독립 봉인 평가` → `S6 ProgramGarden 실제 import·host 운영`.

소스가 없는 곳은 독립적으로 개발 가능한 데이터 adapter/contract, fail-closed replay, CI, 봉인 사전등록까지 진행하며 실제 관측 통과로 표기하지 않는다.

## Stage별 남은 핵심 작업, 증거 및 종료 조건

### S0 (70%) NQ·매크로
1. 실제 NQ 연속선물 원천별 명세·월물·roll/보정·분봉 completed 여부, 1/5/10/15/60분·일/주·MA200을 검증할 source contract. NQ 대용 Yahoo/Binance/QQQ를 CME 진짜 NQ로 표시하지 않음.
2. CPI/FOMC/NFP, 금리·DXY·VIX/VXN·sector 등 실제 `published/received/available_at`과 개별 수정 빈티지 시점. 모호하면 해당 특징 결측·NO_TRADE.
3. 오프라인 API 회귀와 사용된 값의 provenance·freshness·레짐 결과 해시를 하나의 진단서로 기록.

**완료 조건:** 실제 NQ/PIT 소스 커버리지, 롤·지연·결측 검증 통과, 분석/전략 타임스탬프 정합성 실제 증거. 외부 데이터가 없으면 BLOCKED_DATA.

### S1 (80%) MNQ·PIT
1. 기존 Stage1 31,809 실제 1분봉, CPI 2개 및 31세그먼트 결과 보존. LS 공식 시각·서머타임·무거래 봉·특별 휴장 및 계약 월물 롤 정책을 원문으로 판정.
2. 1m→5/10/15/60m 완성 봉, segment/roll 전파, 부분봉/누락/충돌 격리. 실시간 1차 수신과 retrospective recovery를 구별.
3. 새 원장·관측 분리. 데이터 승인과 연구 적격성/실주문 적격성을 별개 게이트로 둔다.

**완료 조건:** 정확한 제품별 session source+변경 이력+재현 데이터 QA, 공식 정책 인증. 정보 없으면 CONDITIONAL/BLOCKED.

### S2 (85%) 정량 ML
1. 기존 4모델×3 horizon·동결 저장모델과 학습/검증 경계를 그대로 보존; 성능평가에는 사용된 966 holdout 및 R1 2325 WFO 재사용 금지.
2. train-only calibration·feature validity·ensemble uncertainty, 확률 구간, 기준 모델 대비 비용·tail impact, roll/session별 안정성. leak-check/seed/serialized parity.
3. 모델 선택·가중치는 개발 데이터에만 고정하고 새 독립 평가 전에 policy+hash prereg.

**완료 조건:** frozen trained bundles의 오프라인 오차/보정 진단과 검증된 미래 독립 성능. 새 관측 전에는 연구용 보류.

### S3 (20%) 실제 뉴스 NLP
1. `services/trading/bplus/news_bridge/gold.py`의 Gold read-only typed export를 source+published+received+classified+corrected+first_seen provenance로 연결하고 실제 `NewsItem` raw export 및 body/licensing 사용 권한 확보.
2. 숫자·부정·정정·동일 이벤트의 본문-헤드라인 충돌 분류를 전문가 검수 세트로 평가. 기사 중요도는 상승 확률이 아니며 실패시 abstain.
3. 발표 전·후 1/5/15/30/60분 가격 shock/reversal 지표를 새 event/PIT aligned 기록으로 구축, 현재 live actual news0.
4. Gold 등 타인 브랜치는 read-only. 실제 source가 없으면 `UNKNOWN/PIT_NOT_VERIFIED` 유지.

**완료 조건:** 실제 기사·타임라인 및 최초 수신 실측, 경제 수치와 뉴스 충격의 금융적 타당성·분류/정정 검증, 각 이벤트의 사후 평가 누출 방지. 없으면 BLOCKED_DATA.

### S4 (80%) 전략·RiskGate·W3
1. PnL short sign v2 연구 정정 유지; TREND/BREAKOUT/PULLBACK/MEAN_REVERSION/NO_TRADE 공통 비용1/2/4x·유틸리티+CVaR+MDD 평가, 간접 지표로 임의 거래 활성화 금지.
2. E0 -6% soft / -10% hard, stop-first/TP/partial fill/UNKNOWN/dedup/fencing/C+ 한 번의 통합 QA. 모델이 오래 걸려도 보호 tick을 막지 않도록 독립 실행.
3. W3 전용 supervisor 기준 closed+audited+crash/owner recovery, 독립 영속 volume/24h는 S6 별도. W2 레거시 supervisor를 자동 교체하지 않음.
4. 브로커 차단/모델 승인0/새 정책 생성 시 source pins 불변 테스트.

**완료 조건:** 실제 시세/전략 이벤트 타이밍과 보호 상태를 검증, 위험 차단 우회0. 실계좌/모의계좌 연결은 별도 승인.

### S5 (5%) 독립 OOS·정책 승인 (가장 큰 외부 증거 병목)
1. 평가 이전에 데이터 윈도우·모델·feature/strategy/risk·비용1/2/4x·마진·표본수·승패 기준을 preregister (Git HEAD+hash). 다른 기간을 본 뒤 정책 튜닝 금지.
2. 기존 R1 2325 노출 WFO와 966 소비된 holdout이 아닌 **새 날짜·원시 데이터의 제3자 검증 가능한 첫 수신 기록**을 확보. 시험 시작 이후 실제 시간에 들어온 MNQ 봉을 append-only 적재.
3. 현재 추가하는 `quant/s5_evidence.py`는 해당 chronology/exposure를 형식상 검사할 뿐, JSON 셀프서술이 진정한 최초 수신·독립성을 증명하지 못하므로 어떤 결과에도 `approved_models=0` 및 `execution_permitted=false`를 고정한다.
4. 새 독립 관측에 충분한 샘플·시장 국면·비용 민감도·비교군·불확실성·다중 시험 보정을 적용하고 외부 custody/승인 심사 기록 생성.
5. 개발 시뮬레이터에서 비용1배 포트폴리오 -$97, 비용2배 -$262, 비용4배 -$592. 이 결과를 근거 없는 양수로 전환하거나 기존 holdout 재채점 금지.

**완료 조건:** 진짜 독립 OOS 데이터 + 비용 후 양의 근거 및 견고성 + 사전등록 정책 + 검토/승인. 데이터가 0이면 반드시 BLOCKED 및 승인0을 유지. '오늘 S5 100'은 기술적으로 일정 보장이 불가능.

## 오늘 실행 분할과 Work 인계

- **NOW_CHAT-P0**: GitHub 관련 Stage 문서·코드·CI 실측, 최신 브랜치 고정(완료).
- **NOW_CHAT-P1**: S5 prereg/forward chronology 초소형 도구·오탐 차단 unit CI/별도 PR (진행).
- **NEXT_WORK-A**: S0/S1 인프라·PIT adapter와 Stage3 Gold 뉴스 권한/read-only export, 실제 가능 소스에 한정한 신뢰성 측정. 문서/코드/실제 실험/테스트/데이터 해시, 작업 후 그래프.
- **NEXT_WORK-B**: S2/S4 단순 기준 모델/비용·C+·불확실성/후보 재연구, 원본 frozen hash 유지, 재학습/분할 후 새 독립 데이터 입력 전 정책 봉인.
- **NEXT_WORK-C**: S5 forward recorder/drift/eligibility, 물리 최초 수신 timestamp/custody, sealed independent test **설계·코드**. 실제 새 관측은 아직 발생하지 않음.
- **NEXT_WORK-D**: 통합 QA, GitHub 4/4 CI, 10/18 PG 이관 충돌 검증. 신뢰 가능한 원자료 부재·호스트 권한 부재는 원인을 남기고 수동 승인 요구.

### Work 반드시 지킬 규칙
- 결측/지연/PIT 불명 정보는 fail-closed/NO_TRADE.
- Run results: 파일, 행수, 새 데이터 여부, input/output hash, 갱신된 코드 SHA, 테스트 수·CI URL.
- 이미 성공한 26/26 오프라인 패키지·W3 full replay 반복으로 가짜 진척도 만들지 않음.
- 브로커·계좌·클라우드 외부 행위 X. 원본/동결 결과 변경 X. PR 병합 X.
- 전체 개발 퍼센트는 명시 근거가 있는 Stage 수용 조건 통과시에만 업데이트. 초기 기준 S0=70/S1=80/S2=85/S3=20/S4=80/S5=5/S6=45, 전체59.5%; 새 독립 OOS0, 뉴스0, NQ0, 승인0 유지.

## 2026-10-17 — 채팅 선행 보강 작업 (추가)
- 최초 S5 forward screening은 호출자가 `exposed_bar_ids`를 전달할 뿐 policy에 SHA로 **고정하지 않는 약점**이 있었다.
- 보강: `exposure_index_sha256`를 사전등록 정책 필수 값으로 고정. 실제 평가 때 노출 표본 목록 비어 있음·중복·변조 시 BLOCKED, 승인0/주문false 불변.
- `scripts/s5_preregister.py`는 코드 HEAD·모델/feature/risk/strategy/eval protocol 바이트 SHA와 기사용 표본 목록 해시를 묶어 **새 파일에만** 기록하고 기존 동결 파일을 덮어쓰지 않는다.
- 인위적인 JSON freeze 시각/본인 제공 source role은 제3자 최초 수신을 증명할 수 없다. 실제 독립 OOS 0; 이 단계 작업은 사전등록 및 누출 차단 기반 구축, S5 전체 진척 5% 변경 근거 아님.
