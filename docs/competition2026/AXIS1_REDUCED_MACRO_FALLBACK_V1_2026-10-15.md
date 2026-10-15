# 1축: 일부 소스 누락 시 축소형 매크로 운영 분석 v1

**2026-10-15 · 브랜치:** `competition-mnq-2026`.

## 목표 및 모델 경계

일부 공급자 수집에 실패했다고 전체 매크로 분석이 중단되면 안 된다. 그러나 기존 frozen 31-input PCA/K-means 레짐 모델에서 임의로 피처를 제거하면 학습 당시 모형과 달라진다. 따라서 기존 검증 모델을 보존한 상태로, **별도 `reduced_macro_descriptive_v1` 운영 분석 엔진**을 개발한다.

**주의: 이 버전은 표본외 수익 예측력, PIT 정확성 또는 거래 성과가 검증되지 않은 설명적 규칙 모델이다.** 정규 레짐과 동일 수준의 confidence, 상승 확률, 당일 MNQ 매매 지시로 해석할 수 없다. 정상 수집이 이뤄졌다는 사실도 역사 공표시각의 PIT 검증을 뜻하지 않는다.

## 분석 피처 설계 (FRED 런타임 공식 원천)

| 영역 | 데이터 | 방법 | 현재 입력 최대 허용 관측 연령 |
|---|---|---|---|
| 성장·고용 | GDPC1 | 최신 실질 GDP 분기 수준 변화의 방향 | 140일 |
| 성장·고용 | UNRATE | 최신 실업률 변화의 역방향 | 65일 |
| 성장·고용 | ICSA | 최근 청구건수와 4주 전의 차이 역방향 | 21일 |
| 물가 | CPILFENS | 연간 핵심 CPI 상승률(12개월 변화)의 직전 월 대비 증감 | 75일 |
| 물가 | PCEPILFE | 연간 핵심 PCE 상승률(12개월 변화)의 직전 월 대비 증감 | 75일 |
| 물가 기대 | T10YIE | 최근 5관측 대비 10년 기대물가 변동 | 12일 |
| 금융 긴축 | DGS10 | 최근 5관측 대비 10년 국채금리 변화 | 12일 |
| 금융 긴축 | DFII10 | 최근 5관측 대비 10년 실질금리 변화 | 12일 |
| 금융 긴축 | BAMLH0A0HYM2 | 최근 5관측 대비 하이일드 신용스프레드 변화 | 12일 |

**수집시간 검증:** 최근 48시간 안의 성공 수집이며, 실제 원천 관측일이 각 지표 허용 범위 내이고, 해당 공식 FRED 런타임 원천인 경우에만 투표에 반영. 미래 관측일, 현재 데이터 아닌 frozen 및 시계열 빈칸은 불허. CPI/PCE는 정확히 1·12·13개월 전 데이터의 월별 연속성을 확인, 서로 다른 달을 비교하지 않음.

**최소 분석 커버리지:** 성장·고용 2/3, 물가 2/3, 금융 긴축 1/3. 각 영역에서 충족하면 동일가중 방향 투표와 네 가지/다섯 가지 설명 국면을 산출한다. 미충족 또는 동률이면 **`INSUFFICIENT_CURRENT_INPUTS`**(새 레짐 분류 중지), 분석에 성공한 개별 영역의 방향 점수·누락 지표만 표시. 금융 위험 표시는 실제 신용스프레드+실질금리 두 입력 모두 신뢰할 때만 `Risk_On`/`Risk_Off` 또는 `Mixed_Neutral`을 낸다.

**MOVE/ISM은 모델 원천으로 없으므로** 해당 공급자가 불능이어도 위 9개 지표 중 충족한 공식 FRED의 분석은 진행된다. 이는 과거 MOVE/ISM 기반 frozen 예측 모델을 '검증된 그대로 이용'한다는 뜻이 아니다.

## 자동 연결

- `services/runtime/reduced_macro.py`: 독립 분석 엔진, `DATASET_ID=REDUCED_MACRO_CONTEXT`.
- `services/runtime/update_manager.py::update_fred`: FRED 6시간 주기 수집의 성공/부분 실패 뒤에 새 읽기 전용 축소형 결과를 `regime/REDUCED_MACRO_CONTEXT`에 저장. 모델 산출 실패가 공급자 공식 수집 성공을 덮어쓰지 않음.
- `services/integration/live_analysis.py::operational_regime_overlay`: 최근 48시간 내 검증 정규 레짐이면 최우선. 없거나 낡았으면 충분한 최신 원천으로 산출한 축소형 설명 결과를 표시. 두 계층 모두 불충분하면 과거 verified는 오직 stale 참조로 보존, 최신 국면은 판단 보류.
- `GET /api/v1/macro/reduced-regime`: 최신 런타임 FRED 관측을 읽기 전용으로 재계산한 결과 제공. 기존 `/api/v1/macro/operational-regime`과 엄격히 분리.
- `terminal/components/macro-workspace.tsx`: 「일부 데이터 누락 시 대체 매크로 분석」에서 유효 데이터 비율·성장/물가/금융긴축 영역별 유효 수·결측 ID·미검증 표시. 정규 모델이 유효해도 축소형 분석 현황은 별도 열람 가능.
- 다른 팀원 골드/은/WTI/NG 연구나 Part 6B/C/7 frozen 모델은 전혀 재학습/변경하지 않음.

## 명시적 안전 제한

1. `source_mode = REDUCED_FEATURE_MACRO_CONTEXT_V1`, `evaluation_status = NOT_BACKTESTED_OR_PIT_VALIDATED`.
2. `confidence=None`, `forecast_probability=None`, `trade_signal=None`, `execution_permitted=False`.
3. 과거 ALFRED 빈티지 및 원천 최초 발표시각을 검증한 예측 전략이 아니며, CME NQ/MNQ 1m·5m 실측 시세로 직접 추론하지 않는다.
4. 시점과 특징 정의가 다른 기존 frozen K-means를 '축소 상태에서 실행했다'고 주장하지 않는다.
5. 부분 수집 실패 시에도 실제 날짜/수치가 부족하면 `INSUFFICIENT_CURRENT_INPUTS`를 명시적으로 표시한다.
6. 모의·실계좌 주문 접근 절대 금지. 10/19 이전 LS 대회 모의계좌 주문은 금지.

## 테스트와 후속 합격 게이트

- `tests/test_axis1_reduced_macro.py`: MOVE/ISM 부재·FRED 일부 소스 부재에도 유지되는 설명 국면, 영역별 최소 커버리지, CPI/PCE 실제 YoY 변화·12/13개월 월 차이, 미래/오래된/연구원천 차단, API 비밀 필드 부재, 수집 후 자동 저장, 오래된 정규 모델 대비 축소형 선택.
- `terminal/tests/full-auto.test.tsx`: UI 영역별 결측·미검증 안내.
- GitHub Actions 백엔드+Next.js 체크 결과를 최종 커밋 기준으로 확인할 것.
- **아직 필요한 검증:** 자료의 실제 최신 수집/정규 모델 블로커 ID/배포된 로컬 UI, 당시 공표 가능 빈티지로 재생한 종단간 표본외 검증, 충분한 데이터의 물가/성장 성과 검증. 이 게이트가 끝나기 전까지 투자전략 후보에 사용 불허.

## 사용자 확인 방법 (최신 개발 브랜치 로컬 반영 후)

1. CME 통합 대시보드 → **매크로 레짐** → 「일부 데이터 누락 시 대체 매크로 분석」.
2. 현재 표의 growth/inflation/financial_tightness 사용 가능 비율, 결측 계열 ID, 전체 상태를 확인.
3. 기존 **데이터 상태** → 「검증 매크로 레짐 · 자동 산출 장애 진단」에서 31개 필수 입력 문제를 별도로 확인.
4. 로컬 코드 업데이트 전 화면에는 신규 기능이 표시되지 않음. 로컬 .env/계좌정보/키를 공유하지 말 것.
