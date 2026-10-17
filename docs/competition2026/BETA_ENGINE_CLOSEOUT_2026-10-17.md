# Beta 오프라인 이관 수용 결과 — 2026-10-17

**정해진 ProgramGarden 이관 전 오프라인 수용 조건은 P0~P5 23/23, S0~S6 26/26 통과했다. 전체 시스템 개발·실제 검증 완료율은 100%가 아니며 기존 공학 진척 59.5%를 유지한다.** G-INT3 BLOCKED / G-INT4 BLOCKED_BY_HOST_ACCESS / G-INT5 CLOUD_HOSTING_PENDING_COUPON. 운영 승인 모델·전략0, execution_permitted=false, 실계좌·LS DEMO 접근0, 외부 주문·정정·취소·청산0, 유료 클라우드 생성0이다.

시작 HEAD `99f3d422d4aaa2a114e6a048d2004617b17ee625`의 작업 지시서·고정 매트릭스·W3 인계/실패 조사·W2 supervisor·결정 스키마·위험 테스트를 검토했다. [Draft PR #3](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/pull/3)의 `beta-offline-20261017-programgarden-handoff`만 갱신했다. 원래 작업트리는 보존하고 원격 blob과 대조한 별도 검증 소스를 사용했다. production/팀원/NASDAQ100/gold 브랜치 병합·변경은 하지 않았다.

구현 커밋 [89e5eb0](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/commit/89e5eb0df316bd19d45373c907833174de82c6c8), 종료 관측 보강 [2634a3c](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/commit/2634a3c9a3f0e2a0c74325ac0685377c42b43355). [데이터 패키지 소스 CI 39019114235](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/actions/runs/39019114235) **4/4 SUCCESS**. 파일별 hash와 소스 범위는 [manifest](BETA_IMPLEMENTATION_MANIFEST_2026-10-17.json), 정확한 CI는 [receipt](BETA_TEST_CI_2026-10-17.json), 데이터 패키지는 [식별](BETA_PACKAGE_2026-10-17.json)을 따른다. 후속 문서/결과 커밋은 테스트한 실행 소스를 변경하지 않는다.


## 후속 CI·lease 시계 검증 — 최종 소스 3a1b8b6

문서 납품60686a3의 CI39019690016에서 기존 W2 짧은 lease 테스트1개가 실패(583pass/1fail)했다. 운영 source 변경 없이 발생했지만 무시하지 않았다. 이 시험은 0.8초 lease의 ACTIVE 관측 후 다시 현재 시각을 읽어 owner 배제를 단정했다. 만료 상세 로그가 없어 당시 타이밍 원인을 확정하지 않는다. 536fe64에서 **관측된 heartbeat 시각의 미만료 lease 배제**를 검사하도록 바꿨고 runtime fencing은 완화하지 않았다.

3a1b8b6은 감사 preflight가 길어지더라도 초기 lease를 미리 소모하지 않도록 검증 후 current UTC를 읽어 owner를 획득한다. 가상 replay/QA의 명시적 시각은 변경하지 않는다. 순서 회귀와 실제 finite RPC lifecycle을 포함한 local63, SDK5가 통과했다.

[후속 최종 CI 39019970270](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/actions/runs/39019970270) **4/4 SUCCESS**: trading585+Stage1 26=611,backend245,Next66/type/build,Chromium8,기존PG64+W3 RPC5. Beta39/handoff10은 포함 suite다. 앞부분의 source2634/CI39019114235/610개는 실제 데이터 재생 패키지의 동결 당시 근거이며 삭제하지 않는다. 최신 실행기 source는3a1b8b6, 전체 재생에 사용된 replay/storage/model 소스는 그대로다. 데이터 패키지는 source2634/기존SHA 그대로 보존하며 후속 소스를 실행해 새 시장 데이터나 수익성을 생성했다고 주장하지 않는다.

고정 오프라인 수용23/23·26/26,전체59.5%,G-INT3/4/5 차단,승인0/executionfalse/계좌·외부주문0은 동일하다. 후속 검증의 실패·수정·최종 CI는 [CI receipt](BETA_TEST_CI_2026-10-17.json)와 manifest에 버전 구분해 기록했다.

## 완료한 코드·실행

| 작업 | 판정 | 실제 근거 |
| --- | --- | --- |
| P0 동결·분리·불변조건 | PASS offline | 지정 HEAD·Draft PR 확인, R1 ZIP/226 manifest hash, 명시적 구현/결과 파일 목록 반영, 기존 registry·원본 불변 |
| P1 회계 재검증 | PASS accounting / profitability INSUFFICIENT_EVIDENCE | 실제 MNQ R1 4301 개발행, 2325 평가시점, 6개 노출된 WFO, 37개 사전 정의 실험; 원래 12 final/72 outer model 검증, 재학습0 |
| P2 기존 예측·선택·위험 통합 | PASS offline | 실제 동결 27900 예측·11625 후보, 기존 selector/RiskGate가 전부 FLAT/0으로 거부; 미래/지연/누락/PIT 미확인 계약 시험 |
| P3 W3 실행 경로 | PASS finite local / G-INT3 BLOCKED | 새 versioned supervisor, W3 lifetime/FULL/audit/명시 checkpoint/close, 기존 ledger 자동 이관 금지, 실제 RPC·소유권 인계·stop/TP·E0·UNKNOWN·손실파일·고장 QA |
| P4 유한 shadow | PASS offline | 실제 저장 모델로 20시점 두 새 실행·동일 lineage, operator stop0시점, atomic status/immutable terminal proof/읽기 전용 health; 무한·자동복구·외부 transport 없음 |
| P5 이관 계약·CI | PASS offline | 실제 W3 원장·audit·backup/restore 결합 handoff, 기존 decision.schema 검증, SDK export 정상/변조/실행잠금3시험, SDK W3 RPC5시험, CI4/4, 내일 절차 |

실제 R1 ZIP SHA256 `950474baa0a22c2820aa1afb1daf0240f789e4d45bda90ea5f745a2627e828e1`, 226개 payload manifest를 검증했고 추출 원본을 읽기 전용으로 두었다. MNQ1분53994/5분8568/15분2535 원본 아카이브와 개발4301행을 재사용했다. NQ 연속선물·실뉴스·새 Forward·새 독립 최종 OOS는 모두0이며 MNQZ26을 NQ 연속선물로 바꾸지 않았다. 기존966 holdout을 신규 검증으로 사용하지 않았다.

## 발견·수정한 결함

1. **SHORT 연구 손익**: 이전 Beta 수정의 방향 부호·fill 내 slip·왕복 commission을 실제 연구로 재확인했다. v1 결과는 `SUPERSEDED_FOR_STRATEGY_PROFITABILITY`이며 옛 파일을 수정하지 않는다. 가격 손익에 sign×$2×정수 계약 수, 왕복 commission을 반영한다.
2. **소유권 인계 후 감사 체인 분기**: 두 AuditedSQLite 인스턴스가 같은 audit의 이전 hash를 따로 기억하면 이전 owner의 stale-fence 거부/close 로그가 새 owner의 chain을 깨뜨리는 경로를 실제 재현했다. 감사 append에 로컬 flock 및 새로 추가된 record 검증·연속 sequence·파일 inode 확인을 적용했다. 인계/교차 writer 회귀가 통과했다. 이는 감사 결함의 재현·수정이며 옛 W1/W2 SQLite 파일 손상의 원인 규명은 아니다.
3. **종료 상태 관측**: 한 초기 실행은 완료 stdout과 달리 replaceable 상태 파일에서 ACTIVE가 관측됐다. 원인·실제 호스트 영속성의 해결을 단정하지 않는다. 원본 상태/stdout을 보존하고 새 runner에 한 번만 쓰는 fsync/hash terminal receipt를 추가했다. health는 terminal proof를 우선하고 오래된 ACTIVE는 BLOCKED_STALE_OBSERVABILITY로 돌린다. 최종 두 실제 실행은 별도 terminal proof와 lineage가 일치했다.
4. 첫 새 QA에서는 테스트 fixture lease1초와 5분 event 간격이 맞지 않아 stale fence로 거부됐다. 시험 시계/lease를 수정했고 최종38개 Beta QA가 통과했다. 위험 gate를 완화하지 않았다.

W3 전용 `open_runtime`은 기존 audit 검증을 owner bootstrap **이전**에 수행한다. DB/audit/정책 누락·원래 W2 원장·불완전 감사 TX·손상은 새 파일 생성/repair/retry 없이 거부한다. 별도 CLI만 W3를 사용하고 W2 supervisor/compose는 바꾸지 않았다. 새 Python3.12 Dockerfile은 준비 파일이며 build/run/영속 mount/배포 PASS는 아니다.

## 수정된 실제 연구 손익

모두 **이미 공개된 개발 WFO**, 다음 봉 open 진입·보호 stop/TP·정수 sizing·수수료/slippage 가정이다. 학습/신규 독립 OOS/운영 승인 근거가 아니다. 비용 stress는 1배 거래 경로·수량을 고정하고 계약당 추가 비용을 차감한 결과다.

| 고정 정책 | 거래 | 비용1배 | 비용2배 | 비용4배 |
| --- | ---: | ---: | ---: | ---: |
| TREND | 49 | $132.50 | −$14.50 | −$308.50 |
| BREAKOUT | 8 | −$68.00 | −$92.00 | −$140.00 |
| PULLBACK | 8 | −$133.50 | −$157.50 | −$205.50 |
| MEAN_REVERSION | 4 | −$123.00 | −$135.00 | −$159.00 |
| PORTFOLIO | 55 | **−$97.00** | **−$262.00** | **−$592.00** |
| NO_TRADE | 0 | $0 | $0 | $0 |

EVENT는 실제 뉴스 이력이 없어 UNAVAILABLE다. 포트폴리오1배의 최대 fold MDD 약0.2055%, CVaR95 loss $65, 3/6 losing folds다. fold마다 초기100k로 별도 실험한 합산이며 연속 한 계좌·실제 운용 성과가 아니다. 고정 경로 비용 stress의 MDD는 closed-trade 기준이고 기본 simulator의 event mark MDD와 구분한다. 비용 변경으로 eligibility/sizing도 재실행한 별도 포트폴리오는 2배22거래 −$71.50,4배3거래 −$57.50이며 같은55거래 stress와 혼합하지 않는다. 상세 [수정 결과](BETA_RESEARCH_V2_RESULTS_2026-10-17.json), report hash `02a5f6005183cdd119667093578860d6e14b1594ef035b0fb24f3ea93f2b67e7`.

## 실제 재생·복원·가상 실행

새 전체 재생 **2회 성공/0회 실패**다. 첫 실행은 감사 writer 보강 전, 두 번째는 보강된 최종 저장소 소스 실행 **1회**이며 이를 세 번이나24시간 검증이라고 세지 않는다. 두 실행 모두2325시점/27900예측/11625후보, 전부 NO_TRADE/0qty/0orders/0fills, 감사307041/24 checkpoint, 미종료 TX0/main shrink0, backup→새 offline QA restore logical hash 일치다. 최종 실행의 source·회계·시점 및 유한 scope는 [재생 receipt](BETA_PERSISTENT_REPLAY_RECEIPT_2026-10-17.json)에 있다.

- core `5205eea4e7981583399cf2fbaacca97b6881b6610243d559691a94bbe594cd57`
- forecast `df33ee7150e5f897d74a6a94023cda89a6d7de423941601bbebdcfaf7f0bd1d9`
- 최종 full report `e1f18e67e87f92176c78ca69791c01f4c5baedd86a2f3ccbee0460cdd9b6879f`

full 최종 실행은89e5eb0 시점 시작했고2634a3c는 실행되지 않은 shadow 관측/테스트만 변경했다. 실행된 replay/storage/model 소스는 동일함을 manifest로 검증했다. 이 소스 범위를 숨기지 않으며 이후 handoff에는2634a3c를 pin했다. Work overlay는 별도 최종 영속 호스트가 아니다. 예전 사용자 WSL ext42회와 이번 Work 결과를 합쳐 최종 호스트 soak 성공으로 표시하지 않는다.

최종 유한 shadow는 각각20시점/240예측/100후보, 같은 lineage `82550cbd7b1760133b243e138117c55dba621079dda3334c57b6f392fac63da3`, STOPPED terminal proof를 기록했다. 별도 operator stop은0시점 안전 종료했다. 시간 한도는 이벤트 사이에서 확인하며 SQLite syscall의 강제 선점 보장이 아니다. [결과](BETA_FINITE_SHADOW_RECEIPT_2026-10-17.json).

## 회귀와 이관 검증

최종 source CI: **trading584 + Stage1 26 =610**, backend/API245, Next66·타입검사·production build, 실제 Chromium8 통과. PG 기존64 case 그룹+W3 로컬 SDK RPC5 통과. 실제 W3 handoff CodeNode3시험은 별도 Work SDK 실행이며 Windows 앱/hosted 검증으로 세지 않는다. 새 Beta38 + handoff10은 전체 집계에 포함된 중복 suite이므로 더해 부풀리지 않는다. 로컬 앞선 combined608은 최종2테스트 추가 전 실행이며 최종 remote610으로 구분한다.

W2 58개 실제 강제종료 지점/58 recovery +15 추가 오류 회귀, W3 spawn8개 os._exit(91) checkpoint/commit crash+두 writer200갱신1 case =9/9 통과. 모두 SIGKILL로 부르지 않는다. stop-first·부분체결·UNKNOWN 재전송 금지·C+·E0−6/−10·fencing·중복 RPC·파일 소실·감사 대조를 유지했다. 외부 계좌·주문 transport는 없다.

[실제 handoff](BETA_ACTUAL_HANDOFF_2026-10-17.json)는 전체 재생/동결 해시/audit/backup manifest/logical state를 새로 검증한 후에만 생성한다. 기존 output 덮어쓰기도 실제 거부했다. 기존 decision.schema.json의 RESEARCH/MNQZ26/FLAT/0/false를 유지한다. [내보낸 workflow](beta_programgarden_no_trade.workflow.json)는 StartNode/CodeNode만 있고 feed·HTTP·broker·account 노드/credentials가 없다. 실제 결과 동일성 및 변조·실행잠금 변경 거부가 [SDK3 receipt](BETA_ACTUAL_HANDOFF_SDK_2026-10-17.json)에 있다.

## 전체 진행률과 별도 오프라인 수용률

| Stage / Axis 소속 | 전체 공학 진척(기존) | 고정 pre-PG 수용 항목 | 실제 검증의 남은 범위 |
| --- | ---: | ---: | --- |
| S0 / Axis1 분석 | 70% | 3/3 100% | 실제 최신 NQ/매크로 입력·PIT 별도 |
| S1 / Axis2 데이터 | 80% | 3/3 100% | 시간/세션/roll/PIT 최종 게이트 유지 |
| S2 / Axis2 모델 | 85% | 4/4 100% | 승인 모델0, 독립 예측력 미입증 |
| S3 / Axis2 뉴스 | 20% | 3/3 100% | 실제 뉴스0; unavailable 계약만 수용 |
| S4 / Axis3 위험·가상체결 | 80% | 5/5 100% | 실제 계좌/브로커 검증 미수행 |
| S5 / Axis2 독립 평가 | 5% | 3/3 100% | 독립 Forward/OOS0; 개발회계 검증만 수용 |
| S6 / Axis3 저장소·이관 | 45% | 5/5 100% | 최종 호스트24h/실제 앱/클라우드 미검증 |

전체 가중치는15/15/20/15/15/10/10 → **59.5%**다. Axis 자체의 별도 확정 분모가 없으므로 Axis1/2/3 종합 숫자를 임의 계산하지 않는다. P0 3/3, P1~P5 각4/4 → **23/23**; Stage 수용 항목 합계 **26/26**. 매트릭스의 항목 이름/분모는 시작 대비 같고 freeze identity는 `c8e53a6e562f3227196ccf5b9a9dafc8e08b29454c18bacd5700d7600f9aebb4`이다. 수용률100%는 누락 실데이터를 명확히 차단한다는 기준까지 포함하며 전체 Stage 검증·독립 수익성·거래 승인을 뜻하지 않는다. [매트릭스](BETA_READINESS_MATRIX_2026-10-17.json) / [단계 기록](BETA_PROGRESS_2026-10-17.json).

## 미해결·내일 순서

G-INT3: 과거 W1/W2 손상 원인은 각각 UNDETERMINED. 이번 감사 결함 수정·유한 replay/fault 성공이 과거 파일 손상 또는 실제 호스트 영속성을 인증하지 않는다. 실제 최종 저장소+통합 owner+장기24h+관련 recovery 증거가 필요하다. G-INT4: Windows ProgramGarden 앱 import/실제 executor localhost 경로는 미검증. G-INT5: 쿠폰·호스팅 권한이 없으며 실제 배포/유료 자원 생성0이다.

내일은 [2026-10-18 이관 절차](PROGRAMGARDEN_HANDOFF_2026-10-18.md)에 따라 JSON/CodeNode import → 버전/NO_TRADE 대조 → 허용된 데스크톱 executor의 loopback STATUS → 별도 새 QA ledger RPC/종료/복구 확인 순으로 진행한다. localhost가 원격 hosted executor를 가리키면 중단하고 공개 tunnel로 우회하지 않는다. 실제 데이터·독립 평가·모델 승인·계좌 접근·주문 활성화는 이번 완료 범위 밖이며 명시적 후속 승인을 대신하지 않는다.
