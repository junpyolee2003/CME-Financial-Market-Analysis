# Work15 — ProgramGarden 외부 Python 추론 이관 검증

**로컬 실제 모델·HTTP·SDK 연결은 구현·실행 검증했다. 외부 클라우드 이관 완료 상태는 아니다.** 최종 적용 기본 경로는 JSON 가져오기이며 AI 챗봇은 가져온 보라색 구성의 확인·정확한 수정, 또는 가져오기를 중단한 경우의 대체 경로로 사용한다.

승인 전략 0개, 실제 주문·취소·계좌 변경 0건, 유료 서버 생성·배포 0건이다. 파란색 검증 워크플로 및 동결 Forward에는 접근·변경 작업을 수행하지 않았다.

## 확인한 결과

| 검증 항목 | 상태 | 실제 근거와 한계 |
|---|---|---|
| 실제 모델 로딩 | PASS | 동결 아티팩트 1,022파일을 실제 joblib로 로딩하고 해시 확인 |
| 저장 예측 재현 | PASS | 360묶음 × 64행 = 23,040행, 최대 차이 1.7763568394002505e-15 |
| Python 추론 서비스 | PASS_LOCAL | 실제 인증 HTTP 요청·응답, 예측·원장 ID 대조 |
| ProgramGarden SDK JSON | PASS_LOCAL | SDK 2.7.1/core 2.7.0 구조 검증과 실제 실행, CodeNode sandbox 포함 |
| ProgramGarden 앱 실제 import | NOT_TESTED | 앱 UI를 조작하지 않았고 실제 보라색 ID도 제공되지 않음 |
| ProgramGarden AI 실제 노드 변경 | NOT_TESTED | 챗봇용 지시문 생성, 실제 앱 AI 실행은 하지 않음 |
| 실시간 MNQ 전달 | BLOCKED | 인증된 새 수신·시계·롤·20일 입력 맥락 미확보 |
| 새 가상 원장·재시작 | PASS_LOCAL_REPLAY | REPLAY Forward 1행, 전체 3개 저널 항목의 해시 재시작 전후 동일, 중복 삽입 방지 |
| FakeBroker 진입·청산·재시작 | PASS_SYNTHETIC_QA | 합성 단위 시험이며 실제 시장 성과 검증이 아님 |
| Python 프로세스의 PG 독립성 | PASS_SHORT_LOCAL_TEST | PG 실행 종료 후 별도 서버가 응답, SHADOW 백그라운드 루프가 PG 없이 동작 |
| 외부 Python 배포 | BLOCKED | 승인된 호스팅 환경·외부 HTTPS endpoint가 확보되지 않음 |
| PC 종료 후 클라우드 24시간 지속 | BLOCKED | 호스트·24시간 관측·PC 종료 시험 모두 미실시 |

로컬 재현은 Linux/Python 3.12.14에서 수행했다. Windows 실행 명령을 제공했지만 사용자의 Windows에서 실행 완료했다고 주장하지 않는다. 검증 프로세스는 시험 후 종료했다. 현재 상시 접속 가능한 외부 서비스가 배포돼 있는 것이 아니다.

## 원본과 검증 범위

첨부 Work13 ZIP의 SHA256은 `8ba2471a6e8ce4118ee24f5f0db36dada8a5416db7c4a32e44dcd84ea8efa1eb`, Work14 ZIP은 `743f9b7f059d825673334a35dd34463e3a29447651155777cbd67c24c284f61d`로 이전 산출물과 일치했다. 첨부 원본은 수정하지 않았다.

1,022파일은 Work13 702개와 Work14 320개다. Work14의 30개는 원형 대조 모델 복사본이므로 신규 모델 수로 중복 해석하지 않는다. Work15 신규 학습은 0회다. 모델 클래스는 기존 저장소의 동결 정의를 사용하며 임의 AI 판단이나 규칙으로 가중치를 대체하지 않았다.

Work13 본 실험의 선형/LightGBM × 7그룹 × 3시간대 × 5fold = 210개 예측 묶음을 재현했다. Work14 비중복 예측 묶음 135개와 검증 선택 정책 alias 15개를 포함해 총 360개다. 각 저장 배열의 첫 64행을 대조했고 허용오차는 1e-10이다. Work13 extra all-axis/matched 27개는 로딩에 포함되지만 추가 875개 특징 등의 전체 예측 맥락을 이 패키지에서 재현했다고 주장하지 않는다.

golden 입력은 이전에 복원한 원시 데이터 파이프라인의 실제 특징이다. 기대 예측에서 역산하거나 학습하지 않았다. 데이터 맥락은 원래 Work13/14 코드와 원본 가격·뉴스 패키지에서 생성했으며 source cache SHA256과 원본 ZIP 식별을 기록했다. 원래 모델 ZIP만으로 원시 특징 재생성이 완결되는 것처럼 가정하지 않고, 이관 패키지에 해당 golden 벡터와 일봉 입력을 제공했다. 미래 라벨 열은 제거했다. 과거 입력을 실시간 MNQ 자료로 표시하지 않는다.

분봉 유래 가격 특징 50개는 2024-06-03, 2025-04-02, 2025-11-03 세 시점에서 각 시점 이전 NQ 원본 prefix만 사용해 재계산했다. 결측 위치와 수치가 원래 특징과 정확히 같았다. 이는 연속 NQ 개발 자료의 특징 재현이며 실제 MNQ 실시간 전달 검증은 아니다.

## 구현 구조

별도 Python 서비스가 실제 모델·특징·PIT·가상 원장을 소유한다. ProgramGarden의 CodeNode는 응답 검사만 수행한다. ProgramGarden의 GitHub 자동 연동, requirements 설치, joblib/LightGBM 직접 로딩을 가정하지 않는다.

Python 서비스는 SHADOW에서 1초 간격 자체 관측 루프를 가진다. 검증된 새 MNQ 자료가 준비됐을 때 자체 snapshot→실제 추론→새 원장/FakeBroker를 수행하며 ProgramGarden 실행 종료로 Python 프로세스가 종료되지 않는다. 데이터 수신기는 별도로 필요하다. 현재 실제 수신기가 연결되지 않아 루프는 BLOCKED_DATA_OR_CIRCUIT 상태다. 루프 존재를 실제 24시간 실시간 관측 실적으로 계산하지 않았다.

캔버스 핵심 경로:

`StartNode → HTTPRequestNode(health) → CodeNode(health_guard) → IfNode → HTTPRequestNode(snapshot) → IfNode → HTTPRequestNode(infer) → CodeNode(response_guard) → IfNode → HTTPRequestNode(journal) → SummaryDisplayNode`

각 false 분기는 별도의 BLOCKED/HOLD 표시로 연결한다. 총 14개 노드, 13개 엣지이며 실제 SDK 등록 타입만 썼다. 주문·취소·계좌·브로커 노드는 0개다. 지원 여부를 확인하지 않은 CustomNode를 만들지 않았다. 기본 StartNode는 수동 1회 트리거이며 24시간 스케줄러가 아니다. 지속 처리는 별도 Python 서비스 책임이다.

SDK에서 올바른 런타임 입력 표현식은 `input.ai_service_base_url`이다. 초기 실검증에서 잘못된 복수형 입력 바인딩을 발견해 수정했다. 정적 구조 검증만으로 이 오류를 충분히 검출하지 못했으므로 실제 HTTP/CodeNode 실행 증거를 별도로 남겼다.

## HTTP 계약과 차단

실제 OpenAPI 및 JSON Schema를 제공했다. 모든 endpoint는 32자 이상 Bearer 토큰이 필요하다. 최종 JSON은 `work15_ai_service/http_bearer` 참조와 빈 token 입력만 포함한다. 실제 서비스 주소는 `{{ input.ai_service_base_url }}` 런타임 입력으로 받는다. URL·토큰을 JSON이나 챗봇에 하드코딩하지 않았다.

| 경로 | 역할 |
|---|---|
| GET /health | 준비 상태·지속 회로 차단·모델 manifest 해시·관측 루프·원장 상태 |
| POST /v1/observations | 완료 분봉/매크로 빈티지/뉴스 정정의 실제 수신 계약 검증 |
| GET /v1/snapshot | 서버 소유 특징 스냅샷과 event_id 반환 |
| POST /v1/infer | event_id로 실제 동결 모델 추론; 임의 모델 경로/특징 주입 없음 |
| POST /v1/journal | inference_id로 새 가상 원장 기록; 중복 방지 |
| GET /v1/ledger/status | REPLAY/SHADOW 분리·해시 체인·FakeBroker 상태 |

`/orders` 등 실제 주문 endpoint는 없다. 모델 버전·SHA256·특징 해시·결정 시각·생성/만료 시각을 응답한다. 모든 성공/차단 응답의 operational_side는 HOLD, operational_quantity는 0, execution_permitted는 false다. 연구 신호와 FakeBroker 상태는 별도 필드다. body의 실행 true 또는 임의 주문 필드는 허용하지 않는다.

HTTP timeout은 10초, 재시도는 비활성화했다. 30초가 지난 응답, 미래 시각, 비유한 예측, 누락/잘못된 모델 해시, SHADOW 분봉·결정 시각 120초 초과는 차단한다. 실제 연결 거부, 1초 timeout(별도 합성 지연 서버), 실제 CodeNode sandbox의 오래된 응답 차단을 시험했다. 데이터가 없는 SHADOW가 추론·원장으로 진행하지 않음을 확인했다.

REPLAY는 오래된 결정 시각을 허용하지만 mode/source에 역사 재현으로 표시한다. 새 응답 생성 시각이 현재라는 이유로 과거 결정이 실시간 관측이 되는 것은 아니다. SHADOW에는 별도의 데이터 시각 검사가 있다.

## PIT·실제 MNQ·뉴스

실제 입력은 계약을 명시한 MNQ 완성 분봉과 실제 received_at을 요구한다. 기본 계약은 MNQZ26이며 다른 계약으로 자동 롤하지 않는다. 계약 변경은 운영자가 별도 검증/설정해야 한다. 공급자 시계·롤 미확인, 연속 NQ의 MNQ 위장, 미완성·미래·stale 봉은 차단한다. 검증 플래그는 공급자 증거의 대체물이 아니다. 현재 증거가 없어 실시간 전달 상태를 BLOCKED로 유지했다.

새 SHADOW는 분봉 기반 Work14 변형으로 한정하며 기본은 `w14_2025H2_linear_P_h240_net_selected`다. 과거 20일 맥락이 없으면 HOLD/BLOCKED다. Work13 원형/공급자 일봉·매크로 스냅샷 의존 대조군은 REPLAY 전용이다. NQ로 학습한 모델을 MNQ에 적용할 때의 도메인 차이는 남으며 승격하지 않았다.

제한 PM은 ALFRED 빈티지 11개만 허용하고 available_at을 다음 ET 자정 및 실제 수신보다 앞당길 수 없다. 관측일·빈티지·수신·정정 버전을 분리하고 오래된 관측의 수정이 최신 관측을 밀어내지 않도록 상태를 재구성한다. 최신 스냅샷/CFTC 추정 발표일을 안전한 빈티지로 바꾸지 않는다. 날짜 빈티지와 분 단위 최초 수신 인증은 별개다.

Telegram은 published/received/available/edited 시각과 메시지 ID·revision을 검증해 별도 관측으로 보존한다. 이번 기본 P 및 제한 PM에 새 뉴스 본문 예측을 억지로 추가하지 않았다. Work13 뉴스 모델의 과거 TFIDF 예측은 동결 모델과 golden 맥락으로 재현했다. 새 live 뉴스 수신 성공이라고 표시하지 않는다.

## 가상 원장·재시작·FakeBroker

기존 동결 원장 대신 파일명이 work15_로 시작하는 새 DB만 허용한다. SQLite WAL·FULL 동기화, append-only 해시 체인, 동일 ID 충돌 차단, 시작 시 체인 검증을 사용한다. snapshot/infer/forward ID를 연결하고 REPLAY/SHADOW namespace를 분리했다.

실제 HTTP 시험에서 새 REPLAY Forward 1행과 연결 저널 총 3개를 만들었다. 서비스 프로세스를 종료·재시작한 뒤 행 수·tail hash가 같았다. 같은 inference_id의 원장 요청은 duplicate=true이며 행이 늘지 않았다. SHADOW 실제 Forward 행은 0개다. 예제 재현 행을 실시간 Forward 실적으로 소급하지 않는다.

FakeBroker는 네트워크·증권사 SDK·실제 주문 함수가 없는 별도 가상 체결 코드다. 1계약, tick 반올림, 기본 비용, 손절 우선, 시간 청산·공백 페널티·기본 위험 차단을 갖는다. 합성 단위 시험으로 진입/청산/재시작/중복 방지를 확인했다. Work13 전체 계좌·세션 위험 엔진과 완전히 동등한 새 수익 백테스트라고 주장하지 않는다. 데이터가 끊긴 동안의 체결을 임의로 생성하지 않는다.

모델 장애는 OPEN 회로로 저장되고 단순 재시작으로 자동 해제되지 않는다. 서비스 장애 복구와 승인 모델 승격은 별개다. 잘못된 입력이나 네트워크 오류를 AI가 임의 LONG/SHORT으로 대체할 수 없다.

## 클라우드 이관이 BLOCKED인 이유

프로세스가 ProgramGarden SDK 작업 종료 뒤에도 응답하는 것을 짧은 로컬 시험으로 확인했다. SHADOW 자체 루프도 ProgramGarden 없이 tick하며 데이터 부족으로 차단됐다. 실제 외부 호스팅 환경은 제공되지 않았고 사용자 승인 없이 유료 서버를 생성하지 않았다. 따라서 HTTPS 배포·ProgramGarden 클라우드 접근·24시간 유지·PC 종료 시험은 하지 못했다.

서비스는 loopback에만 bind한다. 이는 로컬 검증이나 외부 호스트 내부 TLS reverse proxy용이며 ProgramGarden 클라우드가 사용자의 localhost에 접속할 수 있다는 뜻이 아니다. 실제 배포는 운영자 소유 HTTPS origin·토큰 비밀 저장소·영속 볼륨·프로세스 supervisor·별도 MNQ/뉴스 수신기가 필요하다. systemd 템플릿은 제공했지만 설치·enable·재부팅 검증하지 않았다.

PC 종료 후 유지가 성립하려면 모델 서버뿐 아니라 수신기와 원장도 PC 외부에서 실행돼야 한다. 현재 로컬 PASS를 이 조건의 PASS로 바꾸지 않았다. 실제 24시간 관측 로그와 PC 종료 중 수신·원장 증가가 확인돼야 한다.

## 사용자가 적용할 순서

1. `Work15_Apply_Order_KO.txt`에 따라 GitHub Work15 코드와 모델/검증 assets를 별도 환경에 준비한다.
2. verify_models와 verify_service를 실행해 로컬 실제 모델·HTTP·SDK·재시작을 확인한다. 원래 자료를 덮어쓰지 않는다.
3. 외부 호스트가 없다면 로컬 데스크톱 시험까지만 진행하고 클라우드 배포는 BLOCKED로 남긴다.
4. 기존 보라색의 실제 ID·백업·가져오기 적용 범위를 확인한다. configure 명령은 JSON id만 관측한 ID로 바꾼다. 범위가 불명확하거나 중복 생성이면 가져오기를 중단한다.
5. 보라색 캔버스의 가져오기에 JSON을 등록한다. 실제 앱 import가 성공하기 전 호환성 PASS 금지. 14개 노드·13개 엣지·주문0을 대조한다.
6. 인증은 비밀 저장소, 주소는 런타임 필수 입력에 설정한다. CodeNode에는 모델이나 비밀을 넣지 않는다.
7. 한 번 실행하고 실제 모델 해시·원장 ID·REPLAY/SHADOW 구분을 확인한다. 두 TXT는 이 단계의 확인·정확한 수정에 사용한다.
8. JSON 적용이 실제로 불가능한 경우에만 AI 대체 경로로 기존 보라색을 수정한다. JSON과 AI 전체 생성을 동시에 적용하지 않는다. 미지원 기능은 BLOCKED다.

ProgramGarden 앱에서의 노드 수정/가져오기를 이번 Work에서 수행하지 않았으므로 파란색·보라색 UI 구성이 실제로 바뀌었다고 주장하지 않는다. 확인되지 않은 workflow ID나 앱 지원 기능을 추측해서 채우지 않았다.

## 파일과 상태

필수 TXT 두 개와 `ProgramGarden_Work13_Work14_Integrated_Workflow.json`, 적용 순서 TXT, OpenAPI·Schema, 노드 계약 CSV, 상태 CSV/JSON, 실제 모델/예측 재현 CSV, HTTP/SDK 실행·원장 재시작 증거, 특징 prefix 대조, 환경·해시를 제공한다. Runtime ZIP에는 모델·golden 벡터·증거를 담고 Git 소스는 중복하지 않는다. 소스는 별도 Work15 브랜치와 SOURCE_COMMIT.json의 SHA가 기준이다.

이번 Work15 상태는 IMPLEMENTED=true, TRAINED=기존 Work13/14 재사용(신규 fit 0), BACKTESTED=false(새 전략 수익 연구 아님), REPRODUCED=true(상기 예측·로컬 연결 범위), INDEPENDENT_VALIDATED=false, APPROVED=false다. 승인 전략 0개를 유지한다.

## 공식 확인 근거

- [ProgramGarden 공식 SDK 저장소](https://github.com/programgarden/programgarden) 및 PyPI의 programgarden 2.7.1/core 2.7.0 실제 패키지 스키마·실행 코드.
- [공식 라이브러리 문서](https://docs.programgarden.com/docs/library): 오픈소스 실행 환경과 앱 환경을 구분한다.
- [AI 워크플로 수정 안내](https://docs.programgarden.com/docs/dashboard/ai-assistant/chat-with-ai): 기존 워크플로 수정 기능과 단계적 요청 근거. 실제 사용자 캔버스 변경 증거는 아니다.
- [실행 환경 FAQ](https://programgarden.com/faq): 로컬 실행은 PC와 앱이 켜져 있어야 하며 클라우드 실행은 별도 환경 조건이 있다. 외부 모델 서버의 설치·상시 운영이 자동으로 따라오는 것은 아니다.
