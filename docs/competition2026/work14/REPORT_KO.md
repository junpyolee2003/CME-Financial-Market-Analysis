# Work14 — 선택적 진입·PIT 제한·4주 대회 집중 연구

작성일 2026-10-18. **승인 전략 0개. 독립 검증 0개. 실제 주문 0건. 운영 승격·유료 배포 0건.**

기존 세 후보의 Work13 수익은 정확히 재현했다. 그러나 PM에서 최신 스냅샷·추정 발표일 CFTC를 제거하고 기록된 빈티지로 재학습하면 4배 비용 수익성이 유지되지 않았다. 분봉 유래 특징과 보정된 기대수익을 사용하는 개선 정책은 대회 주별 거래 목표를 만족할 만큼 일관된 기회를 확보하지 못했다. **이번 실험은 실용적인 모델 개선 성공을 확인하지 못했다.**

대회는 2026-10-19~11-13, 4주다. 주 2회는 실용성 목표이며 음의 기대수익 거래를 강제하는 조건으로 사용하지 않았다. 총 8회와 매주 2회를 별도 지표로 계산했다. 미래 대회 실적을 생성하지 않았다.

| week | start_date | end_date | target_trades | status |
| --- | --- | --- | --- | --- |
| 1 | 2026-10-19 | 2026-10-23 | 2 | FUTURE_UNOBSERVED_NO_ORDER_AUTHORIZATION |
| 2 | 2026-10-26 | 2026-10-30 | 2 | FUTURE_UNOBSERVED_NO_ORDER_AUTHORIZATION |
| 3 | 2026-11-02 | 2026-11-06 | 2 | FUTURE_UNOBSERVED_NO_ORDER_AUTHORIZATION |
| 4 | 2026-11-09 | 2026-11-13 | 2 | FUTURE_UNOBSERVED_NO_ORDER_AUTHORIZATION |

## 실행 범위와 재사용

Work13 기준 커밋 `51a3328c62e30beb534dd9f8b9de1d2af3f863a1`에서 별도 브랜치 `work14-selective-pit-mnq-research-20261018`를 만들었다. Work12 모델·전체 거래 원장과 Work13 400MB 결과 ZIP을 복원했고, 이번 세 후보의 모델·예측·선택 이력을 재사용했다. 기존 Work12 756개 전략은 모두 기본 비용 손실이었던 연구 기반이며 성공 전략으로 재분류하지 않았다.

가격은 실제 확보된 연속 NQ 1분봉 1,048,575행과 공급자 일봉 6,972행, 과거 Telegram 74,702건을 복원했다. Work13의 동일 특징 생성기를 다시 실행했다. 세 집중 후보의 실제 입력은 P/PM이므로 뉴스는 이 세 후보의 신규 예측 입력으로 사용하지 않는다. 뉴스 전체를 재학습에 사용했다고 주장하지 않는다. 학습·평가는 15분 결정 시점 60,131개에서 가능하며 1분봉 전체로 순차 체결한다. 2026년 일봉·뉴스가 있어도 대응하는 장기 분봉이 없으므로 2023~2025 학습에 소급 연결하지 않았다.

원본 입력 ZIP·추가 11개 ALFRED 전 빈티지 파일의 SHA256과 실제 사용 특징·결측은 INPUT_ARCHIVES.json, audit/pit_sources.csv, audit/pit_training_usage.csv에 있다. 보유와 사용을 구분했다. Work12 data/backtest/models/pipeline 네 파일의 Git blob SHA가 원본과 일치한다. Work9/10·Draft PR #4·동결 Forward·Work12/13 파일을 수정하지 않았다. 이전 환경의 미커밋 변경은 확인할 수 없어 결과로 가정하지 않는다.

## 학습·선택·체결 방법

5개 테스트 fold는 2023H2, 2024H1, 2024H2, 2025H1, 2025H2다. 각 테스트 시작 90일 전까지 성숙한 라벨만 외부 학습에 사용한다. 내부 학습은 외부 학습 시간 범위 55% 이전, 이후를 OOF로 둔다. 라벨 종료는 최소 고정 유지시간+1분, 공백 청산이 더 늦으면 그 종료 이후로 보수적으로 정해 경계에서 purge한다.

EV 모델은 OOF의 앞 60%에서 메타 승리 확률과 비용 후 net-R을 학습하고 뒤 40%에서 Platt 확률 보정과 양·음 payoff 평균을 추정한다. 두 EV 추정치 모두 4배 비용을 충당하는 양의 값을 가져야 진입한다. 변동성 임계값은 학습 OOF 변동성 75% 분위수를 기준으로 고정된 추가 0.05R을 요구한다. 국면 변수는 관측된 과거 가격의 trend/vol이고 회고적 군집 라벨을 입력하지 않는다.

특징 축소는 내부 학습에서만 longR−shortR의 F 통계 상위 24개를 고르며 외부 학습에도 동일 목록을 사용한다. 전 기간 수익을 보고 특징·시간대·LONG만 고르지 않았다. 모델은 정규화 선형 회귀·로지스틱 계열을 유지했고 복잡한 신경망을 추가하지 않았다.

restricted_first/restricted_vintage는 원래 가격 65개를 유지해 매크로 제한 효과를 비교한다. minute_only·top24·모든 EV 개선은 공급자 일봉 d_ 특징 15개를 제거한 분봉 유래 가격 50개를 쓴다. PM에는 안전하게 제한한 빈티지 특징 44개를 추가한다. P의 restricted 두 대조군은 매크로가 없어 동일하며 학습 모델을 공유한다.

원형 제한 대조군은 Work13과 같은 3개 문턱을 기본 비용 검증에서 선택한다. EV 개선은 고정 문턱 0/0.05/0.10R을 4배 비용 검증 순손익−0.25×MDD로 선택한다. 비양수면 HOLD다. 검증에서 ev_cal/ev_vol/ev_target/ev_half 가운데 선택하는 selected 정책도 별도로 평가했다. 총 거래 수나 주별 할당량에 보상을 주지 않았다. 이는 현재 실행 전 고정한 실험군이며, 이미 노출된 2023~2025 전체를 새로운 사전 등록 독립 표본이라고 주장하지 않는다.

기본 청산은 ATR×1.5 손절·ATR×3 익절, 유지시간 60/240분이다. ev_target은 익절 ATR×2.25, ev_half는 유지시간 절반으로 별도 실행 라벨과 모델을 학습했다. 체결 엔진은 완성 봉+1초 뒤 첫 미시작 1분봉 시가, 0.25 tick 반올림, 같은 봉 손절 우선, 관측 공백 페널티, 분기별 보수적 롤 차단을 그대로 유지한다. 1계약·초기 $100,000·진입/세션 $1,000·계좌 $10,000 손실 제한을 공통 적용한다. 비용 1/2/4배는 왕복 2/4/8포인트($4/$8/$16)다. 연속 NQ 가격에 MNQ 승수 $2를 적용한 연구 프록시이며 실제 호가 체결을 확인한 수익이 아니다.

## 기존 후보 수익의 구조

| candidate_id | trades | net_usd | mean_trade_usd | profit_factor | sharpe | sortino | max_drawdown_usd |
| --- | --- | --- | --- | --- | --- | --- | --- |
| linear_PM_h240_meta | 270 | 4,306.500 | 15.950 | 1.173 | 0.669 | 1.337 | 2,340.500 |
| linear_PM_h60_meta | 239 | 4,065.000 | 17.008 | 1.238 | 0.746 | 1.533 | 2,230.500 |
| linear_P_h240_net | 156 | 2,862.500 | 18.349 | 1.241 | 0.604 | 1.024 | 2,403.500 |

| candidate_id | win_rate | payoff_ratio | mean_hold_minutes | max_consecutive_losing_trades | without_best5_net_usd |
| --- | --- | --- | --- | --- | --- |
| linear_PM_h240_meta | 0.393 | 1.814 | 138.722 | 9 | 18.500 |
| linear_PM_h60_meta | 0.531 | 1.092 | 50.552 | 5 | 774.500 |
| linear_P_h240_net | 0.429 | 1.648 | 93.744 | 11 | 530.000 |

PM h240은 낮은 승률을 큰 익절 수익이 보완하고, PM h60은 시간 청산의 양의 손익 비중이 크다. P h240도 승률보다 손익비에 의존한다. PM h240의 최고 5회 수익을 빼면 총 순이익이 $18.5에 불과하다. 한 거래당 비용 후 기대수익은 과거 표본 평균이지 보장된 진입 기대수익이 아니다.

방향별:

| candidate_id | value | trades | net_usd | win_rate | payoff_ratio |
| --- | --- | --- | --- | --- | --- |
| linear_PM_h240_meta | LONG | 205 | 5,268.500 | 0.395 | 1.938 |
| linear_PM_h240_meta | SHORT | 65 | -962.000 | 0.385 | 1.302 |
| linear_PM_h60_meta | LONG | 192 | 3,544.500 | 0.536 | 1.099 |
| linear_PM_h60_meta | SHORT | 47 | 520.500 | 0.511 | 1.083 |
| linear_P_h240_net | LONG | 77 | 1,880.000 | 0.506 | 1.358 |
| linear_P_h240_net | SHORT | 79 | 982.500 | 0.354 | 2.073 |

청산별:

| candidate_id | value | trades | net_usd |
| --- | --- | --- | --- |
| linear_PM_h240_meta | CENSORED_DATA_GAP | 1 | -324.000 |
| linear_PM_h240_meta | ROLL_WINDOW | 1 | -53.500 |
| linear_PM_h240_meta | SESSION_LOSS | 4 | -522.000 |
| linear_PM_h240_meta | STOP | 149 | -23,495.500 |
| linear_PM_h240_meta | TARGET | 82 | 26,967.500 |
| linear_PM_h240_meta | TIME | 33 | 1,734.000 |
| linear_PM_h60_meta | CENSORED_DATA_GAP | 1 | -389.500 |
| linear_PM_h60_meta | SESSION_LOSS | 1 | -101.000 |
| linear_PM_h60_meta | STOP | 72 | -14,186.000 |
| linear_PM_h60_meta | TARGET | 16 | 6,537.500 |
| linear_PM_h60_meta | TIME | 149 | 12,204.000 |
| linear_P_h240_net | CENSORED_DATA_GAP | 2 | -218.500 |
| linear_P_h240_net | SESSION_LOSS | 2 | -194.500 |
| linear_P_h240_net | STOP | 81 | -11,234.500 |
| linear_P_h240_net | TARGET | 44 | 12,333.000 |
| linear_P_h240_net | TIME | 27 | 2,177.000 |

국면별(0=낮은 추세·낮은 변동성, 1=큰 추세·낮은 변동성, 2=낮은 추세·높은 변동성, 3=큰 추세·높은 변동성; 절대 추세 2%, 20일 변동성 1.5% 기준):

| candidate_id | value | trades | net_usd |
| --- | --- | --- | --- |
| linear_PM_h240_meta | 0 | 13 | 2,171.500 |
| linear_PM_h240_meta | 1 | 42 | -555.500 |
| linear_PM_h240_meta | 2 | 57 | -964.000 |
| linear_PM_h240_meta | 3 | 158 | 3,654.500 |
| linear_PM_h60_meta | 0 | 70 | 728.000 |
| linear_PM_h60_meta | 1 | 95 | 569.500 |
| linear_PM_h60_meta | 2 | 12 | 589.500 |
| linear_PM_h60_meta | 3 | 62 | 2,178.000 |
| linear_P_h240_net | 0 | 97 | 4,731.500 |
| linear_P_h240_net | 1 | 33 | -2,023.000 |
| linear_P_h240_net | 2 | 8 | 19.000 |
| linear_P_h240_net | 3 | 18 | 135.000 |

시간대 진단의 수익 상위 3개 시각(ET 정수 시각, 사후 진단이며 진입 규칙으로 채택하지 않음):

| candidate_id | value | trades | net_usd |
| --- | --- | --- | --- |
| linear_PM_h240_meta | 9 | 15 | 2,352.000 |
| linear_P_h240_net | 11 | 36 | 1,699.000 |
| linear_PM_h240_meta | 13 | 14 | 1,621.500 |
| linear_PM_h240_meta | 21 | 23 | 1,256.500 |
| linear_PM_h60_meta | 12 | 13 | 1,200.000 |
| linear_PM_h60_meta | 15 | 11 | 1,179.500 |
| linear_PM_h60_meta | 21 | 5 | 1,140.500 |
| linear_P_h240_net | 12 | 12 | 771.500 |
| linear_P_h240_net | 16 | 10 | 513.500 |

경제지표 전후는 **실제 발표 수신 시각을 복원한 이벤트 연구가 아니다.** 저장된 최초 빈티지 날짜에 표준 08:30 ET(INDPRO 09:15 ET)를 배치한 근접 시각 프록시다. 고용·CPI 등 통상 시각은 공식 일정에서 확인했지만 날짜별 예외·수신·정정 전체를 검증하지 못했다. FOMC와 모든 시장 이벤트를 포함하지 않는다. 학습·문턱 선택에는 사용하지 않았다.

| candidate_id | value | trades | net_usd |
| --- | --- | --- | --- |
| linear_PM_h240_meta | OTHER | 222 | 3,438.500 |
| linear_PM_h240_meta | POST_60_240m_PROXY | 25 | 74.000 |
| linear_PM_h240_meta | POST_60m_PROXY | 8 | 330.000 |
| linear_PM_h240_meta | PRE_60_240m_PROXY | 10 | -203.500 |
| linear_PM_h240_meta | PRE_60m_PROXY | 5 | 667.500 |
| linear_PM_h60_meta | OTHER | 182 | 4,838.000 |
| linear_PM_h60_meta | POST_60_240m_PROXY | 53 | -1,071.500 |
| linear_PM_h60_meta | POST_60m_PROXY | 1 | 56.500 |
| linear_PM_h60_meta | PRE_60_240m_PROXY | 2 | 140.000 |
| linear_PM_h60_meta | PRE_60m_PROXY | 1 | 102.000 |
| linear_P_h240_net | OTHER | 119 | 1,322.500 |
| linear_P_h240_net | POST_60_240m_PROXY | 32 | 894.000 |
| linear_P_h240_net | POST_60m_PROXY | 5 | 646.000 |

후보별 거래 간격·연도·시간대·국면·청산·발표 프록시 전체는 trade_attribution.csv와 expectancy_and_concentration.csv, 확률 보정 구간별 자료는 probability_calibration.csv에 있다. 2025H2 방향 AUC는 PM h240 0.4999, PM h60 0.4913, P h240 0.5046으로 전반적 방향 우위는 강하지 않다.

거래가 적어 비용이 줄었기만 한 것인지 진단하기 위해 실제 선택된 진입 기회에서 LONG/SHORT을 무작위로 바꾸어 200회씩 같은 순차 엔진을 실행했다. 보유시간 차이로 포지션 중첩과 거래 수는 일부 달라지므로 동일 거래 수 무작위 대조라고 부르지 않는다.

| candidate_id | actual_net | random_side_mean | random_side_p025 | random_side_p975 | monte_carlo_one_sided_p |
| --- | --- | --- | --- | --- | --- |
| linear_PM_h240_meta | 4,306.500 | -1,340.525 | -7,881.087 | 4,898.913 | 0.055 |
| linear_PM_h60_meta | 4,065.000 | -3,343.685 | -7,673.812 | 541.075 | 0.005 |
| linear_P_h240_net | 2,862.500 | 620.000 | -3,239.075 | 4,430.050 | 0.090 |

PM h60에는 같은 선택 시점에서 방향 선택 우위의 단서가 있다. PM h240과 P h240은 이 단순 무작위 방향 분포에서도 강한 근거가 아니다. 이 p값은 기존 후보의 사후 선별과 전체 역사적 탐색을 보정하지 않았으며, 독립 검증·PIT 인증을 대체하지 않는다. 겹치는 모든 진입 가능 라벨과 선택 기회의 차이는 selection_uplift.csv에 별도 기록했다. 중첩 라벨의 평균 수익을 실제 포트폴리오 수익으로 합산하지 않는다.

## PIT 제한 대조와 개선 결과

원래 PM은 ALFRED 최초 공개 11개뿐 아니라 FRED/일반 스냅샷 9개와 발표일 규칙 CFTC를 포함했다. DGS10/DGS2/VIX/달러/기대인플레이션/하이일드/DFF/WALCL/VXN 및 CFTC는 원형 재현에만 남기고 제한 PM에서 전부 제외했다. 역사적 수정·공개 증거 없이 임의로 며칠 늦춘다고 PIT가 된다고 가정하지 않았다.

restricted_first는 기록된 최초 빈티지만, restricted_vintage는 11개 all_releases에서 **그 시점까지 기록된 버전**으로 최신 관측 상태를 재구성한다. 이전 관측의 수정이 최신 관측을 밀어내지 않는다. 사용 가능 시각은 빈티지 날짜가 완전히 지난 다음 ET 자정이다. 일 단위 빈티지의 미래 수정정보 유입은 차단했고 55개 prefix 대조를 통과했다. 다만 실제 최초 API 수신·발표 시각 전체의 증거가 없어 **분 단위 수신 PIT가 완전히 해결됐다고 선언하지 않는다.** 공식 FRED 설명도 발표일과 FRED/ALFRED 게시 가능 시각을 구별한다.

| candidate_id | variant | net_1x_USD | net_2x_USD | net_4x_USD |
| --- | --- | --- | --- | --- |
| linear_PM_h240_meta | ev_cal | 0.000 | 0.000 | 0.000 |
| linear_PM_h240_meta | ev_half | 0.000 | 0.000 | 0.000 |
| linear_PM_h240_meta | ev_target | 0.000 | 0.000 | 0.000 |
| linear_PM_h240_meta | ev_vol | -21.000 | -33.000 | -57.000 |
| linear_PM_h240_meta | minute_only | 367.500 | 339.500 | 283.500 |
| linear_PM_h240_meta | original | 4,306.500 | 3,342.500 | 2,083.000 |
| linear_PM_h240_meta | restricted_first | 0.000 | 0.000 | 0.000 |
| linear_PM_h240_meta | restricted_vintage | 1,545.500 | -407.000 | -4,498.500 |
| linear_PM_h240_meta | selected | 0.000 | 0.000 | 0.000 |
| linear_PM_h240_meta | top24 | 596.000 | 480.000 | 248.000 |
| linear_PM_h60_meta | ev_cal | 0.000 | 0.000 | 0.000 |
| linear_PM_h60_meta | ev_half | -9.000 | -21.000 | -45.000 |
| linear_PM_h60_meta | ev_target | 0.000 | 0.000 | 0.000 |
| linear_PM_h60_meta | ev_vol | 0.000 | 0.000 | 0.000 |
| linear_PM_h60_meta | minute_only | -902.500 | -5,047.500 | -10,008.000 |
| linear_PM_h60_meta | original | 4,065.000 | 3,129.000 | 1,741.500 |
| linear_PM_h60_meta | restricted_first | 0.000 | 0.000 | 0.000 |
| linear_PM_h60_meta | restricted_vintage | -693.500 | -2,173.500 | -5,133.500 |
| linear_PM_h60_meta | selected | 0.000 | 0.000 | 0.000 |
| linear_PM_h60_meta | top24 | -1,989.000 | -3,532.000 | -6,440.000 |
| linear_P_h240_net | ev_cal | 115.000 | 111.000 | 103.000 |
| linear_P_h240_net | ev_half | -101.000 | -137.000 | -209.000 |
| linear_P_h240_net | ev_target | 0.000 | 0.000 | 0.000 |
| linear_P_h240_net | ev_vol | 835.000 | 827.000 | 811.000 |
| linear_P_h240_net | minute_only | -582.000 | -2,980.000 | -7,776.000 |
| linear_P_h240_net | original | 2,862.500 | 2,294.500 | 1,158.500 |
| linear_P_h240_net | restricted_first | 2,862.500 | 2,294.500 | 1,158.500 |
| linear_P_h240_net | restricted_vintage | 2,862.500 | 2,294.500 | 1,158.500 |
| linear_P_h240_net | selected | 734.000 | 690.000 | 602.000 |
| linear_P_h240_net | top24 | -5,235.000 | -10,004.000 | -10,008.000 |

PM h240의 restricted_vintage는 539회 거래, 기본 비용 +$1,545.5지만 4배 비용 −$4,498.5다. 원형 대비 4배 비용 손익 차이는 −$6,581.5다. PM h60은 기본 −$693.5, 4배 −$5,133.5로 원형 대비 4배 −$6,875.0이다. restricted_first는 두 PM 모두 검증에서 HOLD를 선택했다. 제거한 변수들 전체와 가용 시각·개정 상태를 함께 바꾼 대조이므로 어느 특정 지표 하나가 수익을 만들었다는 인과 결론은 내리지 않는다.

P h240은 매크로가 없으므로 제한 대조 수익이 원형과 같다. 그러나 공급자 일봉 특징을 제거한 minute_only는 4배 −$7,776이다. 원형 P도 미검증 일봉 정합성에 민감하다. PM h240 minute_only의 7회 +$283.5, top24의 29회 +$248(4배)은 희소한 탐색 결과이며 주별 목표나 독립 우위를 입증하지 않는다.

검증 선택 정책의 결과:

| candidate_id | trades | net_usd | profit_factor | sharpe | max_drawdown_usd |
| --- | --- | --- | --- | --- | --- |
| linear_PM_h240_meta | 0 | 0.000 | — | 0.000 | 0.000 |
| linear_PM_h60_meta | 0 | 0.000 | — | 0.000 | 0.000 |
| linear_P_h240_net | 11 | 602.000 | 1.844 | 0.405 | 736.000 |

selected의 P는 2024H1 ev_half 9회와 2025H2 ev_vol 2회가 합쳐진 정책이다. PM 둘은 선택된 모델의 테스트 신호가 0이었다. ev_cal의 P 1회, ev_vol 2회 수익을 성공 모델로 승격하지 않았다. HOLD는 손실 방어 선택일 뿐 수익 전략이 아니다.

## 주별·4주 실용성

주 단위는 ET 기준 CME 세션 날짜다. 일요일 18시 이후는 월요일 세션 주로 매핑한다. 달력상 완전한 2023-07-03~2025-12-07의 **127주**를 사용하고 마지막 불완전한 주는 주별 확률 집계에서 제외했다. 공휴일·롤 차단·모델 HOLD·무거래 주를 그대로 포함한다. 과거 평균 거래 빈도를 미래 보장 확률로 해석하지 않는다. 대회 4주에는 주별 목표만 기록했고 실제 횟수는 아직 결측이다. ET DST 변화와 KST 대응은 competition_weeks.csv에 기록했다.

다음 비율 열은 모두 %다. weekly CI는 주별 목표 달성 지표를 4주 블록으로 600회 재표집한 참고 구간이다.

| candidate_id | weeks | mean_trades_week | weeks_2plus_fraction | weekly_block_CI_low | weekly_block_CI_high | fourweek_total8_fraction | fourweek_each2_fraction | zero_week_fraction | longest_zero_trade_weeks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| linear_PM_h240_meta | 127 | 2.126 | 8.661 | 1.575 | 16.555 | 8.065 | 4.032 | 86.614 | 81 |
| linear_PM_h60_meta | 127 | 1.882 | 22.047 | 11.811 | 32.283 | 28.226 | 6.452 | 68.504 | 30 |
| linear_P_h240_net | 127 | 1.228 | 15.748 | 5.492 | 27.559 | 16.935 | 8.871 | 83.465 | 104 |

PM h240은 주평균 2.13회여도 11/127주만 2회 이상이고 무거래 최장 81주다. PM h60은 28/127주, P는 20/127주만 충족한다. 124개 연속 4주 창에서 총 8회 조건은 각각 10/35/21개 창이지만 **매주 2회는 5/8/11개 창**뿐이다. 총 거래 수만으로 빈도를 판정하면 실용성을 크게 과장한다.

과거 10월에 시작한 4주 창만의 사후 계절 대조(독립 표본 아님):

| candidate_id | windows | total8_pct | each_week2_pct | mean_4week_net_USD |
| --- | --- | --- | --- | --- |
| linear_PM_h240_meta | 13 | 0.000 | 0.000 | 83.808 |
| linear_PM_h60_meta | 13 | 7.692 | 0.000 | 30.808 |
| linear_P_h240_net | 13 | 30.769 | 30.769 | -37.538 |

전체 계좌가 오래전 손실로 잠긴 효과를 분리하기 위해, 원형·restricted_vintage·selected를 각각 신규 $100,000 계좌로 시작하는 4주 창 124개×3후보×3정책×3비용 = **3,348개**를 별도 순차 실행했다. 모델과 시점별 WFO 신호는 동결하고 계좌만 재시작했다. 금요일 18시 이전까지 평가하며 토요일/금요일18시 이후 원본 분봉은 0개다. 다음은 4배 비용 신규 계좌 요약이다.

| candidate_id | windows | mean_trades | total8_fraction | each_week2_fraction | positive_fraction | mean_net | median_net | p05_net | worst_net | max_minute_close_drawdown |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| linear_PM_h240_meta | 124 | 8.645 | 8.065 | 4.032 | 16.129 | 65.472 | 0.000 | -79.000 | -2,259.500 | 2,950.500 |
| linear_PM_h60_meta | 124 | 7.710 | 28.226 | 6.452 | 31.452 | 56.177 | 0.000 | -587.525 | -739.500 | 2,036.500 |
| linear_P_h240_net | 124 | 4.371 | 16.935 | 8.871 | 11.290 | 23.778 | 0.000 | -269.875 | -2,005.500 | 2,475.000 |

무거래를 제외해 조건부로 계산하지 않았기 때문에 네 주 손익 중앙값은 원형 모두 $0이다. 4주별 각 주 횟수, 연속손실, 최장 무거래 주, 진입 간 최대 달력시간, 분봉 MDD와 보수적 봉중 adverse MDD는 fourweek_fresh_account.csv에 있다. 주말을 포함한 달력시간과 거래 가능한 시간은 다른 개념이다. 전체 연속 계좌의 겹치는 창·비중첩 4개 오프셋 자료도 별도 제공한다. **겹치는 124개 창을 독립 124회 대회로 간주하지 않는다.** 분기 롤 차단이 포함된 장기 평균과 롤이 없는 이번 10~11월 대회는 표본 조건이 다르고, 10월 대조도 적어 미래 빈도 보장은 불가능하다.

## 불확실성·연도 안정성

다음은 4배 비용, 5개 세션 블록 1,200회 재표집의 누적 손익 95% 구간이다. 원형 세 후보와 selected P는 모두 0을 포함한다. 현재 30개 정책만 보정한 근사 Sharpe p값도 제공했지만 Work12/13 전체 탐색량을 완전히 보정한 DSR이나 독립 p값으로 부르지 않는다.

| candidate_id | variant | daily5session_block_CI_low | daily5session_block_CI_high |
| --- | --- | --- | --- |
| linear_PM_h240_meta | original | -3,129.613 | 8,336.225 |
| linear_PM_h240_meta | restricted_vintage | -12,896.025 | 3,605.675 |
| linear_PM_h240_meta | selected | 0.000 | 0.000 |
| linear_PM_h60_meta | original | -3,074.475 | 7,853.375 |
| linear_PM_h60_meta | restricted_vintage | -9,749.925 | -814.000 |
| linear_PM_h60_meta | selected | 0.000 | 0.000 |
| linear_P_h240_net | original | -3,186.113 | 6,214.225 |
| linear_P_h240_net | restricted_vintage | -3,186.113 | 6,214.225 |
| linear_P_h240_net | selected | -1,169.562 | 2,593.300 |

원형 연도별 기본 비용 MTM:

| candidate_id | year | net_mtm_usd | data_status |
| --- | --- | --- | --- |
| linear_PM_h240_meta | 2023 | 0.000 | DEVELOPMENT_REUSED |
| linear_PM_h240_meta | 2024 | 0.000 | DEVELOPMENT_REUSED |
| linear_PM_h240_meta | 2025 | 4,306.500 | DEVELOPMENT_REUSED |
| linear_PM_h60_meta | 2023 | 0.000 | DEVELOPMENT_REUSED |
| linear_PM_h60_meta | 2024 | 1,604.500 | DEVELOPMENT_REUSED |
| linear_PM_h60_meta | 2025 | 2,460.500 | DEVELOPMENT_REUSED |
| linear_P_h240_net | 2023 | 0.000 | DEVELOPMENT_REUSED |
| linear_P_h240_net | 2024 | 0.000 | DEVELOPMENT_REUSED |
| linear_P_h240_net | 2025 | 2,862.500 | DEVELOPMENT_REUSED |

2023~2025는 전부 DEVELOPMENT_REUSED다. 원형 h240 PM의 거래는 2025년, P h240은 주로 2025H2에 집중된다. 거래가 없던 연도 0을 안정적인 수익으로 계산하지 않는다. 2025를 새 독립 홀드아웃으로 재명명하지 않았다. 새 Forward 원장을 열거나 수정하지 않았고 사후 튜닝에 사용하지 않았다. 독립 검증용으로 충분한 미노출 시계열을 확보하지 못했다.

## 실제 MNQ 계약·롤 검증

기존 Library의 LS_NQ_MNQ_sanitized_evidence.zip 원본을 복원해 SHA256 `9ef7511fcd7c2ae61453dcf6fdc227b03ee646de21e05c4bf20b22f91d0d74be`를 재계산했다. NQZ26 3,600개, MNQZ26 360개 분봉이며 MNQ 라벨은 2026-10-16 10:01~16:00 공급자 현지 시각이다. 두 JSON 바이트 해시가 Work3 감사 기록과 정확히 같고 OHLC·tick·중복 검사 이상 0개다. NQ 라벨 공백 2개/단순 누락 120분을 발견했으나 세션 종료인지 비정상 누락인지 공식 달력 없이 단정하지 않았다.

같은 공급자 분 라벨 360개에서 NQ−MNQ 종가 차이는 최소 −1.75, 최대 +2.25, 중앙값 0, 평균 +0.01806포인트, 절대 차이 95% 분위수 1.0포인트다. 이는 수익 기회나 스프레드 거래 신호가 아니다. Chicago END는 Work7에서 수용한 연구 규약이지 공급자의 공식 시계 인증이 아니며, 과거 봉의 실제 첫 수신은 2026-10-17의 소급 수집 시각이다.

실제 만기는 각 상품 Z26 한 개뿐이다. 여러 만기의 겹치는 거래량·호가·가격이 없어 연속 NQ의 롤과 실제 MNQ 계약 교체를 검증할 수 없다. 본 2023~2025 NQ 체결 원장을 실제 MNQ 원장으로 바꾸지 않았다. 공급자 일봉과 분봉 중첩 754일의 Work13 중앙 종가 차이 1,513.01포인트도 여전히 정합성 문제다. raw bid/ask·실제 계좌 체결 원장은 0개다.

저장소와 공식 LS 문서에는 계약 마스터 o3101, 현재가 o3105, 호가 o3106, 분봉 o3103/o3123, 틱 o3116/o3136, 체결/호가 스트림 OVC/OVH가 있다. **API 기능 존재와 현재 환경의 조회 성공은 구분한다.** DEMO 전용 자격정보가 없어 새 인증 조회는 BLOCKED_MISSING_DEMO_CREDENTIALS, 요청 0건이다. 실거래 키로 대체하거나 자격정보를 생성하지 않았다. 원시 단일 계약 자료 검증에는 진전이 있으나 장기간 MNQ 수익성·롤오버 정합성은 미검증이다.

## 재현·상태·인계

실제 신규 학습은 저장 모델 **290개**, 기록된 estimator.fit **750회**다. 별도 프로세스의 최신 WFO 3개 제한 대조 재학습 9회는 따로 집계했다. 기존 9개 모델 계열을 이번에 모두 새로 학습했다고 주장하지 않는다. 30개 정책 중 중복 입력 대조·모델 재사용을 아티팩트 메타데이터에 표시했다.

135개 fold별 예측 묶음을 원본/저장 모델을 다시 로드해 전체 시점에서 재계산했고 최대 수치 차이 0이다. 90개 본 백테스트는 전체 거래 수치 필드·손익이 정확히 일치했다. 원형 Work13 9개 비용 대조도 원장 수치 차이 0이다. 새로 학습한 3개 모델의 128행 재예측 차이도 0이다. 신규 계좌 4주 3,348개 중 첫·중간·마지막 81개를 다시 실행해 원장과 일치했다. **4주 전체 3,348개를 모두 재실행했다고 주장하지 않는다.** 나머지는 원장 전체와 SHA256 무결성 목록을 제공한다. PIT 빈티지 prefix 55개와 Work12/13/14 통합 시험 **33개 통과**. GitHub CI 실행을 로컬 시험으로 대체해 통과했다고 부르지 않는다.

| 결과 | IMPLEMENTED | TRAINED | BACKTESTED | REPRODUCED | INDEPENDENT_VALIDATED | APPROVED |
| --- | --- | --- | --- | --- | --- | --- |
| 원형 3개 | 예 | Work13 재사용 | 예 | 본 9개 전체 | 아니오 | 아니오 |
| 신규 제한·개선 모델 | 예 | 예 | 본 72개 비용/정책 | 예측·본 원장 전체 | 아니오 | 아니오 |
| selected 정책 | 예 | 학습 모델 재사용 | 예 | 본 원장 전체 | 아니오 | 아니오 |
| 신규 계좌 4주 대조 | 예 | 동결 모델 재사용 | 3,348개 | 81개 표본 재실행 | 아니오 | 아니오 |
| 무작위 방향 진단 | 예 | 해당 없음 | 600개 | 고정 seed/전체 원장 제공 | 아니오 | 아니오 |
| 실제 MNQ 원시 자료 | 품질 감사 | 해당 없음 | 수익 검증 안 함 | 원본 해시 재계산 | 아니오 | 아니오 |

핵심 파일: backtests.csv(비용/PF/Sharpe/Sortino/MDD), same_condition_comparison.csv, forecast_diagnostics.csv, probability_calibration.csv, selection_uplift.csv, trade_attribution.csv, weekly.csv, fourweek_rolling.csv, fourweek_nonoverlap.csv, fourweek_fresh_account.csv, fresh_account_summary.csv, uncertainty.csv, placebo_summary.csv, artifact_status.csv, MODEL_ARTIFACTS.json, selection.json, 모든 trades/fresh_window_trades/placebo_trades, 재현 CSV와 logs. 원장에는 건별 진입·청산·방향·손절·익절·비용·공백 페널티가 포함된다. source·raw 가격·캐시는 중복 포함하지 않고 Git 커밋·기존 원본 해시와 REPRODUCE.md로 복원한다.

GitHub 소스 커밋: `이 문서가 속한 브랜치 커밋; 결과 패키지 SOURCE_COMMIT.json 참조`. 브랜치 `work14-selective-pit-mnq-research-20261018`. 최종 SOURCE_COMMIT.json과 GitHub 비교 감사가 기준이다. 보호 브랜치는 Work12 `fcb4ae7244ab25d6eb002ad05cffa12a0e916f87`, Work13 `51a3328c62e30beb534dd9f8b9de1d2af3f863a1` 그대로이고 PR #4는 draft/open이다. 새 브랜치 추가 파일 외 기존 경로 변경을 허용하지 않았다.

현재 전달 모델은 WFO 연구 아티팩트다. 2026년 최신 분봉 전체로 운영 재학습·연결한 모델이 아니다. 독립 Forward와 연구 튜닝은 계속 분리해야 하며, 이 결과만으로 운영 모델을 승격하지 않는다.

## 공식 근거

- [ALFRED real-time 기간](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html): 당시 알려진 버전을 날짜 단위로 구분한다.
- [FRED 발표일과 게시 가능 시각의 차이](https://fred.stlouisfed.org/docs/api/fred/release_dates.html): 발표일이 웹사이트에서 사용 가능한 시각을 직접 뜻하지 않는다.
- [CME MNQ 계약 명세](https://www.cmegroup.com/markets/equities/nasdaq/micro-e-mini-nasdaq-100.contractSpecs.html): 승수 $2/포인트, 최소 tick 0.25포인트.
- [LS 공식 API 목록](https://openapi.ls-sec.co.kr/apiservice): 시세·차트·스트림 기능 목록. 현재 권한/원시 자료 확보와 구분한다.
- [BLS 2025 발표 일정](https://www.bls.gov/schedule/2025/), [Fed G.17 발표](https://www.federalreserve.gov/releases/G17/): 표준 시각 진단 근거이며 과거 모든 실제 수신 시각의 인증 자료가 아니다.
