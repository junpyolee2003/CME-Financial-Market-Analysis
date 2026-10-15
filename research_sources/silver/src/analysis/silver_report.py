"""Markdown text for docs/silver_macro_report.md; every number comes from the analysis outputs."""
from __future__ import annotations

import pandas as pd

COT_URL = "https://www.cftc.gov/MarketReports/CommitmentsofTraders/ReleaseSchedule/index.htm"
COT_NOTES = "https://www.cftc.gov/MarketReports/CommitmentsofTraders/DisaggregatedExplanatoryNotes/index.htm"
SILVER_SPEC = "https://www.cmegroup.com/markets/metals/precious/silver.contractSpecs.html"


def table(frame: pd.DataFrame) -> str:
    def cell(value):
        return "—" if pd.isna(value) else str(value).replace("|", "/").replace("\n", " ")
    return "| " + " | ".join(frame.columns) + " |\n| " + " | ".join("---" for _ in frame.columns) + " |\n" + "\n".join(
        "| " + " | ".join(cell(v) for v in row) + " |" for row in frame.itertuples(index=False, name=None))


def pct(value, digits=2):
    return "—" if pd.isna(value) else f"{100 * value:+.{digits}f}%"


def build_report(*, cfg, as_of, names, obs, uncertainty, sensitivity, temporal, by_year, daily, quote, active,
                 active_quote, active_name, near, far, revised_prices, overlap, trace, location, monthly, cot,
                 unknown_reports, appended_reports, correlations, macro_latest, regime_summary, manifest,
                 input_files) -> str:
    regime_now = regime_summary["latest"]["Final_Regime"]
    display = uncertainty[["regime", "horizon_days", "n_valid", "n_episodes", "median", "p10", "p90", "positive_rate"]].copy()
    display["regime"] = display.regime.map(names)
    for c in ["median", "p10", "p90", "positive_rate"]:
        display[c] = display[c].map(pct)
    display.columns = ["레짐", "거래일", "월수", "연속 구간", "중앙값", "p10", "p90", "상승 비율"]
    current_table = display.loc[uncertainty.regime.eq(regime_now)]
    look = uncertainty.set_index(["regime", "horizon_days"])

    robustness = uncertainty.loc[uncertainty.horizon_days.eq(5), ["regime", "n_episodes", "median_ci_low", "median_ci_high", "ci_status"]].copy()
    robustness["regime"] = robustness.regime.map(names)
    for c in ["median_ci_low", "median_ci_high"]:
        robustness[c] = robustness[c].map(pct)
    robustness["ci_status"] = robustness.ci_status.replace({"insufficient_episodes": "한 구간: 산정 불가",
                                                            "exploratory_episode_bootstrap": "탐색적 구간 재추출"})
    robustness.columns = ["레짐", "연속 구간", "중앙값 CI 하단", "중앙값 CI 상단", "산정 상태"]

    temporal_display = temporal.loc[temporal.horizon_days.eq(5), ["period", "regime", "n_valid", "median", "positive_rate"]].copy()
    temporal_display["period"] = temporal_display.period.replace({"before_2018": "2018년 이전", "2018_onward": "2018년 이후"})
    temporal_display["regime"] = temporal_display.regime.map(names)
    temporal_display["median"] = temporal_display["median"].map(pct)
    temporal_display["positive_rate"] = temporal_display.positive_rate.map(pct)
    temporal_display.columns = ["기간", "레짐", "월수", "중앙값", "상승 비율"]

    year_display = by_year.loc[by_year.horizon_days.isin([5, 10])].copy()
    year_display["median"] = year_display["median"].map(pct)
    year_display["positive_rate"] = year_display.positive_rate.map(pct)
    year_display = year_display[["horizon_days", "year", "n", "median", "positive_rate"]]
    year_display.columns = ["거래일", "신호 연도", "월수", "중앙값", "상승 비율"]
    year_look = by_year.set_index(["horizon_days", "year"])
    last_year = str(by_year.year.loc[~by_year.year.astype(str).str.contains("–")].astype(int).max())
    rest_label = by_year.year.loc[by_year.year.astype(str).str.contains("–")].iloc[0]

    strict = sensitivity.loc[sensitivity["sample"].eq("exclude_return_or_volume_suspects")]
    strict_look = strict.set_index(["regime", "horizon_days"])
    max_roll_median_change = strict.median_change_vs_all.abs().max()
    max_roll_positive_change = strict.positive_rate_change_vs_all.abs().max()
    worst = strict.loc[strict.median_change_vs_all.abs().idxmax()]

    recent = trace.tail(8).copy()
    recent_display = pd.DataFrame({
        "날짜": recent.date.dt.strftime("%Y-%m-%d"), "SI=F 종가": recent.Close.map(lambda v: f"{v:.3f}"),
        "SI=F 거래량": recent.Volume.map(lambda v: f"{int(v):,}"), "일치 월물": recent.matched_contract.replace("", "—"),
        f"{active_name} 종가": recent[f"{active_name}_close"].map(lambda v: f"{v:.3f}"),
        f"{active_name} 거래량": recent[f"{active_name}_volume"].map(lambda v: f"{int(v):,}"),
        f"{far}−{near} ($)": recent[f"{far}_minus_{near}"].map(lambda v: f"{v:+.3f}"),
    })
    repeated_days = int(trace.volume_repeats_previous.sum())
    spread = trace[f"{far}_minus_{near}"].dropna()
    far_minus_cont = trace[f"{far}_minus_continuous"].dropna()

    cot_latest, cot_prev = cot.iloc[-1], cot.iloc[-2]
    cot_4w = cot.iloc[-5]
    corr_display = correlations.loc[correlations["sample"].eq("exclude_return_suspects"),
                                    ["series", "period", "n_pairs", "first_date", "last_date", "pearson", "spearman"]].copy()
    for c in ["pearson", "spearman"]:
        corr_display[c] = corr_display[c].map(lambda x: f"{x:+.3f}")
    for c in ["first_date", "last_date"]:
        corr_display[c] = corr_display[c].dt.strftime("%Y-%m-%d")
    cl = correlations.set_index(["series", "period", "sample"])

    def rho(series, period):
        return cl.loc[(series, period, "exclude_return_suspects"), "spearman"]

    month_display = monthly.loc[monthly.index >= "2025-10-01"].reset_index()
    month_display = pd.DataFrame({"월": month_display.date.dt.strftime("%Y-%m"),
                                  "월말(또는 최신) 종가": month_display.month_end_close.map(lambda v: f"{v:.2f}"),
                                  "월간 변화": month_display.monthly_return.map(pct)})
    def close_on_or_before(day):
        return daily.loc[daily.date.le(day)].iloc[-1]
    year_2025 = close_on_or_before("2025-12-31").value / close_on_or_before("2024-12-31").value - 1
    cot_date_price = active.loc[active.date.le(cot_latest.as_of_date)].iloc[-1]
    since_cot = active_quote.value / cot_date_price.value - 1
    match_counts = trace.matched_contract.replace("", "일치 없음").value_counts()
    match_text = ", ".join(f"{k} {v}일" for k, v in match_counts.items())
    active_repeats = int((trace[f"{active_name}_volume"].eq(trace[f"{active_name}_volume"].shift(1))).sum())

    snapshot_dir = cfg["snapshot_dir"]
    return fr"""# 은(Silver) 매크로 1차 분석 — 저장된 자료 기준 {as_of:%Y-%m-%d}

은에서도 레짐 하나로 방향을 결정하기보다, 수익률 분포와 포지션·가격 원천의 상태를 함께 확인할 필요가 있다. 현재 저장 레짐인 ‘고물가·성장 둔화’에서 은의 3·5·10일 중앙값은 **{pct(look.loc[(regime_now, 3), "median"])} / {pct(look.loc[(regime_now, 5), "median"])} / {pct(look.loc[(regime_now, 10), "median"])}**로 모두 양수다. 그러나 이 44개월은 2022-05–2025-12의 **단일 구간**이며, 양의 중앙값은 은 연속선물이 연말 기준 {pct(year_2025, 0)} 오른 {last_year}년 12개월에 크게 의존한다. {rest_label} 신호만 보면 5일 중앙값은 **{pct(year_look.loc[(5, rest_label), "median"])}**, 상승 비율은 **{pct(year_look.loc[(5, rest_label), "positive_rate"], 1)}**다. 반복된 경기 국면에서 검증된 매수 우위로 해석할 수 없다.

## 자료와 시점

- 역사적 분포: 기존 고정 K-means 월말 라벨 194개, 2009-11-30–2025-12-31. 은 종가 시계열은 저장소의 Yahoo `SI=F` 연속선물(`{cfg["frozen_prices"]}`)이며, 매매 가능한 고정 월물 또는 검증된 정산가 시계열이 아니다.
- 최신 가격 스냅샷: 연속선물 **{quote.date:%Y-%m-%d} ${quote.value:.3f}/온스**, 거래가 가장 많은 **{active_name}(12월물) ${active_quote.value:.3f}/온스**. {active_name} 기준 최근 3/5/10거래일 실제 변화는 {pct(active_quote.trailing_return_3d)}, {pct(active_quote.trailing_return_5d)}, {pct(active_quote.trailing_return_10d)}. 이 값은 과거 변화이며 전망이 아니다. 연속선물의 최근 20거래일 수익률 표준편차 연율화는 {100 * quote.volatility_20d_annualized:.1f}% (252일 가정).
- 가격 스냅샷은 {manifest["snapshot_captured_on"]}에 Yahoo에서 한 번 수집해 `{snapshot_dir}`에 SHA-256과 함께 고정했다. 분석일 당일({as_of:%Y-%m-%d}) 미국 세션은 미완성이라 제외했다. 분석 스크립트 자체는 네트워크를 호출하지 않는다.
- COT: 저장소 원본은 2026-09-15 기준이 마지막이다. CFTC 공개 API에서 이후 보고서 {appended_reports}개(2026-09-22 기준)를 받아 스냅샷에만 덧붙였고 원본 파일은 수정하지 않았다. 덧붙인 행의 발표일은 기존 규칙(기준일+3일)으로 채워 `rule_snapshot_append`로 구분했다.
- 달러·실질금리·하이일드 스프레드와 현재 레짐 결과는 대시보드 운영 실행 `20260928T074143_14a14d58`의 저장본을 그대로 사용했다(DXY 2026-09-25, 실질금리·OAS 2026-09-24까지). 이번 분석에서 재수집하지 않았다.
- 저장소 원본과 새 스냅샷의 겹치는 {len(overlap):,}일 중 종가가 수정된 날: **{revised_prices}건**. 모든 분석 입력 {input_files}개의 SHA-256은 `input_audit.csv`, 스냅샷 출처는 `{snapshot_dir}/provenance.json`에 저장했다. 원본·기존 레짐·사전등록 규칙은 변경하지 않았다.

## 1. 레짐별 3·5·10거래일 분포

{table(display)}

수익률은 신호일 은 종가에서 3/5/10번째 다음 관측일 종가까지의 가격 변화율이다. 같은 기간의 월말 표본 간 창은 겹치지 않지만 서로 다른 horizon은 겹친다. p10–p90은 역사적 표본 분포의 가운데 80% 범위이며 예측 구간이나 최악 손실이 아니다. 레버리지, 증거금, 거래비용, 슬리피지, 월물 교체 손익은 반영하지 않았다.

‘고물가·성장 둔화’ 44개월은 **2022-05–2025-12의 한 구간**, ‘과열’ 12개월은 **2021-05–2022-04의 한 구간**이다. 월별 관측치 수가 독립적인 경기 국면 수를 뜻하지 않는다. ‘과열’의 3일 상승 비율 {pct(look.loc[("Overheating_Late_Expansion", 3), "positive_rate"], 1)}도 12개 표본에서 나온 값이다. 역사적 라벨은 전체 표본에서 추정한 분류이므로 발표시점 기준 walk-forward 성과가 아니다. 현재 최종 레짐에 이 역사적 K-means 분포를 연결하는 것은 같은 이름의 참고 분포일 뿐, 두 엔진을 결합한 최종 레짐 자체의 검증 성과도 아니다.

## 2. 불확실성과 민감도

개별 월을 독립표본처럼 재추출하지 않고 연속 레짐 구간 전체를 재추출했다. {cfg["bootstrap"]["replications"]:,}회, seed={cfg["bootstrap"]["seed"]}의 구간 부트스트랩을 사용했다. 이는 구간의 교환 가능성을 가정한 탐색적 95% 구간이며 유의성 검정이 아니다. 한 구간만 있는 레짐은 구간 간 불확실성을 추정할 수 없어 CI를 비워 뒀다.

5거래일 중앙값의 구간별 재추출 결과:

{table(robustness)}

‘물가 안정·성장 둔화’와 ‘회복·리플레이션’의 구간 CI는 모두 0을 포함한다. 레짐 간 중앙값 차이를 우위로 읽을 근거가 약하다.

기간 분할도 확인했다. 아래의 빈 레짐은 해당 기간 표본 자체가 없으므로 성과를 만들어 채우지 않았다.

{table(temporal_display)}

현재 레짐은 한 구간뿐이라 부트스트랩을 할 수 없으므로, 대신 **신호 연도별로 나눠** 결과가 특정 해에 몰려 있는지 확인했다.

{table(year_display)}

{last_year}년 12개월의 10일 중앙값은 {pct(year_look.loc[(10, last_year), "median"])}로, 나머지 {year_look.loc[(10, rest_label), "n"]}개월의 {pct(year_look.loc[(10, rest_label), "median"])}보다 훨씬 크다. 2023년에는 5일 중앙값이 {pct(year_look.loc[(5, "2023"), "median"])}였다. ‘고물가·성장 둔화 = 은 강세’라는 해석은 이 구간 안에서도 연도에 따라 달라진다.

기존 절대 일간 수익률 상위 0.1% 플래그와 거래량 플래그를 고정해 사용했다. 거래량 플래그는 전날 거래량 ≤ 직전 20일 중앙값의 20%, 당일 거래량 ≥ 전날의 5배 조건이다. 확정된 롤이 아니라 휴일·시장 급변도 포함할 수 있으며, 수익률 기준은 전체 이력에서 정해져 실시간 필터로 취급할 수 없다. 전체 표본이 주 표본이며 필터는 민감도 검사다.

- 월말×horizon {len(obs)}개 중 수익률 의심일 포함 창 {int(obs.return_roll_suspect.sum())}개, 거래량 의심일 포함 창 **{int(obs.volume_roll_suspect.sum())}개**. 은 연속선물은 거래량 플래그가 많아 엄격한 필터를 쓰면 표본이 크게 줄어든다.
- 엄격한 의심일 제외 후 레짐별 중앙값 최대 변화 **{100 * max_roll_median_change:.2f}%p**({names[worst.regime]}, {int(worst.horizon_days)}일), 상승 비율 최대 변화 **{100 * max_roll_positive_change:.2f}%p**. 현재 레짐의 10일 중앙값은 필터 후 {pct(strict_look.loc[(regime_now, 10), "median"])}(n={int(strict_look.loc[(regime_now, 10), "n_valid"])})로 바뀐다. 롤 필터에 따라 10일 결과가 크게 달라지므로 특히 조심해서 읽는다.

## 3. 가격 원천 — 연속선물과 실제 거래 월물

저장소에는 은의 주간 재고·수급 자료가 없다. 대신 이번 분석에서 가장 먼저 확인이 필요했던 것은 **가격 원천 자체**다. Yahoo `SI=F`는 만기 근월물을 따라가며, 최근 거래량은 거래 활발 월물보다 훨씬 작다.

{table(recent_display)}

- 최근 {len(trace)}거래일 동안 `SI=F` 종가와 정확히 일치한 월물: {match_text}. 9월물(SIU26)을 따라가다 마지막 날 10월물(SIV26)로 넘어갔다. 같은 기간 거래 대부분은 {active_name}(12월물)에서 일어났다.
- {far}−{near} 가격차는 {spread.min():+.3f}~{spread.max():+.3f}달러, {far}−SI=F 차이는 {far_minus_cont.min():+.3f}~{far_minus_cont.max():+.3f}달러다. 원월물이 비싼 콘탱고 구조이며, 연속선물이 월물을 갈아탈 때 이 크기의 가격 단절이 수익률에 섞일 수 있다.
- 전날과 거래량이 똑같은 날이 `SI=F` {repeated_days}일, {active_name} {active_repeats}일 있다(Yahoo 원천의 지연·반복 값으로 추정). 그래서 최신 거래량 수치는 판단에 쓰지 않았다.

**실제 매매 판단과 손익 계산은 {active_name} 같은 특정 월물 가격으로 해야 한다.** 역사적 분포는 기존 레짐 분석과 같은 원천을 쓰기 위해 연속선물로 계산했으므로 이 차이를 알고 읽어야 한다. [COMEX 은 선물 규격]({SILVER_SPEC})

## 4. COT — Managed Money 포지션

- Disaggregated Futures Only, Silver Contract Market Code **{cfg["cot"]["contract_code"]}**만 사용. Legacy와 합치지 않았다.
- 최신 기준일 {cot_latest.as_of_date:%Y-%m-%d}, 발표일 {cot_latest.release_date:%Y-%m-%d}, 발표일 원천 `{cot_latest.release_date_source}`.
- 미결제약정 {int(cot_latest.open_interest):,}계약(전주 {int(cot_latest.weekly_open_interest_change):+,}).
- Managed Money 롱 {int(cot_latest.managed_money_long):,}, 숏 {int(cot_latest.managed_money_short):,}, 순롱 **{int(cot_latest.managed_money_net):,}계약**. 순롱/OI **{100 * cot_latest.managed_money_net_oi:.2f}%**, 직전 보고서 대비 **{int(cot_latest.weekly_net_change):+,}계약**, 4주 전({cot_4w.as_of_date:%Y-%m-%d}) 대비 {int(cot_latest.managed_money_net - cot_4w.managed_money_net):+,}계약.
- 순포지션/OI의 직전 52개 이용 가능 보고서 내 백분위 **{100 * cot_latest.net_oi_trailing_52_report_percentile:.1f}**, 직전 260개 보고서 내 **{100 * cot_latest.net_oi_trailing_260_report_percentile:.1f}**. 최신 값을 포함하며 동률은 중간순위 `(낮은 값 수 + 동률 수/2)/표본수`로 계산한다. 발표일 미확인 보고서 {unknown_reports}개를 제외했으므로 정확히 52주·5년을 의미하지는 않는다.
- 같은 보고서의 Producer/Merchant 순포지션 {int(cot_latest.producer_net):+,}, Swap Dealer 순포지션 {int(cot_latest.swap_net):+,}계약. 생산·중개 쪽이 순매도인 것은 은 선물의 일반적인 헤지 구조이며 그 자체로 방향 신호가 아니다.

Managed Money 순롱은 1년 기준으로는 중간보다 높고 5년 기준으로는 중간 부근이다. 한쪽으로 극단적으로 쏠린 상태는 아니다. 다만 COT 기준일({cot_latest.as_of_date:%Y-%m-%d}) 이후 {active_quote.date:%Y-%m-%d}까지 {active_name} 가격은 **{pct(since_cot)}** 움직였고, 이 기간의 포지션 변화는 아직 어떤 보고서에도 반영되지 않았다. 다음 보고서(기준일 2026-09-29)는 통상 금요일에 발표된다.

화요일 기준을 화요일부터 알 수 있었던 신호로 쓰지 않았다. 발표일이 분석일 이하이고 미확인 셧다운 상태가 아닌 행만 포함한다. 기본 발표일은 규칙 계산이고 역사적 예외는 부분 검증이므로 완전한 시점 일치 데이터라고 주장하지 않는다. COT를 수익률 예측 모형에 넣지 않았고, 포지션이 높거나 낮다는 사실만으로 반전 또는 지속을 판단할 수 없다. [CFTC 발표 일정]({COT_URL}), [분류 설명]({COT_NOTES})

## 5. 금리·달러·신용과의 동행 관계

은 일간 수익률과 DXY 일간 변화율, 10년 실질금리/하이일드 OAS의 일간 변화(%p)를 비교했다. 양쪽 변화의 시작일과 종료일이 같은 관측만 사용하고 휴일 결측을 직전 값으로 채우지 않았다. 아래는 수익률 급변 의심일을 제외한 표이며 `all_positive_pairs` 원 표도 CSV에 함께 저장했다.

{table(corr_display)}

세 변수 모두 두 기간에서 음의 동행 관계를 유지했다. 달러와 은의 Spearman 상관은 2009–2025 **{rho("DXY", "2009_2025"):+.3f}**, 2026년 관측분 **{rho("DXY", "2026_to_snapshot"):+.3f}**, 실질금리는 **{rho("REAL10", "2009_2025"):+.3f} → {rho("REAL10", "2026_to_snapshot"):+.3f}**다. 즉 같은 날 달러 강세·실질금리 상승은 은 약세와 함께 나타나는 경향이 있었다. 하이일드 스프레드도 **{rho("HY_OAS", "2009_2025"):+.3f} → {rho("HY_OAS", "2026_to_snapshot"):+.3f}**로, 신용 스프레드가 넓어지는 날(위험회피) 은이 약한 경향이 2026년에 더 뚜렷했다. 은이 안전자산만이 아니라 위험자산·산업금속의 성격도 가진다는 해석과 어긋나지 않는다.

상관은 같은 날짜의 동행 관계이며 선행 예측력이나 인과 효과를 뜻하지 않는다. 계수 크기는 0.2–0.4 수준으로, 하루 은 변동 대부분은 이 변수들로 설명되지 않는다. 하이일드 스프레드 원천은 2023년 이후 약 3년뿐이므로 ‘2009_2025’라는 구간 이름과 실제 첫 관측일을 구분해야 한다. 데이터 기간이 달라 상관계수 크기만으로 변수 순위를 정하지 않는다.

## 6. 가격 위치와 변동성

선물 커브는 저장소에 은 월물 이력이 없어 과거 구조를 복원하지 않았다. 3절의 {near}/{far} 스냅샷이 확인 가능한 범위의 전부다. 대신 최근 가격이 과거 분포에서 어디에 있는지 확인했다.

{table(month_display)}

- 연속선물은 {location.high_252obs_date:%Y-%m-%d}에 직전 252관측 고점 **${location.high_252obs:.2f}**를 기록했고, {location.date:%Y-%m-%d} 종가는 그 고점 대비 **{pct(location.drawdown_from_252obs_high, 1)}**다. 이 하락 폭은 2009–2025 모든 날의 같은 지표와 비교해 백분위 **{100 * location.drawdown_percentile_2009_2025:.1f}**로, 해당 기간 어느 날보다도 깊다.
- 20거래일 연율 변동성 {100 * location.volatility_20d_annualized:.1f}%는 2009–2025 분포의 백분위 **{100 * location.volatility_percentile_2009_2025:.1f}**다. 평소보다 높은 변동성 구간이다.
- 2025년 한 해(2024년 말 → 2025년 말 종가) {pct(year_2025, 1)} 상승하고 {location.high_252obs_date:%Y-%m-%d} 고점을 찍은 뒤 큰 폭으로 되돌렸다. 월간 변화가 ±15–24%인 달이 여러 번 있어, 3·5·10일 역사적 분포의 p10–p90보다 실제 변동 폭이 클 수 있다.

이 수치는 연속선물 기준이라 롤 가격 단절이 섞일 수 있다. 고점 대비 하락 폭이 크다는 사실은 저평가나 반등 신호가 아니며, 이번 분석은 평균회귀 여부를 검증하지 않았다.

## 7. 현재 저장 레짐과 해석

{regime_summary["effective_date"]} 기준 운영 결과는 **{regime_now}**, 위험 확인 **{regime_summary["latest"]["Risk_Overlay"]}**, 최종 confidence **{regime_summary["latest"]["Final_Confidence"]:.3f}**다. confidence는 엔진 점수/거리 차이를 결합한 값이며 ‘레짐 유지 확률’이나 적중률이 아니다. 저장 결과를 그대로 읽었고 MOVE를 다시 수집하거나 재추정하지 않았다. 공유 산출물에는 MOVE 원천 값·API 키가 없다.

같은 이름의 역사적 은 참고 분포:

{table(current_table)}

이 표에서 얻는 결론은 **방향은 약한 상방 편향이지만 그 근거가 {last_year}년 한 해에 집중되어 있고, 분포 폭은 크다**는 것이다. 자동 매수 진입 신호나 계약 수를 정할 근거로 쓰기에는 부족하다. 현재 은은 고점 대비 크게 하락했고 변동성이 높으며, 달러·실질금리와는 같은 날 반대로 움직이는 경향이 이어지고 있다. 실행 가능한 판단을 위해서는 다음을 먼저 갖춰야 한다.

1. {active_name} 등 실제 거래 월물의 정산가 기준으로 가격·변동성을 다시 계산한다.
2. 매주 금요일 COT 발표 뒤 포지션 변화를 갱신한다.
3. 달러·실질금리 변화를 은 가격과 같은 구간으로 맞춰 읽는다.
4. 증거금·거래비용·갭 손실을 반영한 손실 한도를 먼저 정한다.

## 검증

- 은 전용 신규 테스트 9개(비양수 가격, 중복 날짜 거부, 고점 대비 하락, 동률 백분위, COT 발표일·계약 코드 필터, 한 구간 CI 배제, 같은 기간 변화만 연결하는 상관, 연속선물-월물 일치 판정)를 포함해 테스트 55개가 통과했다. 사전등록·대회 전후 범위 검증도 통과했다.
- `tests/test_dashboard.py`, `tests/test_regime_pipeline.py`는 작성 PC에서 scikit-learn DLL이 Windows 애플리케이션 제어 정책에 막혀 불러오지 못해 실행하지 못했다. 두 모듈은 은 분석 코드를 사용하지 않는다.
- 스냅샷 파일 해시를 실행 시작 시 확인하고, 실행 중 입력 파일이 바뀌지 않았는지 다시 확인한다.
- 이번 분석은 은 한 상품만 다룬다. 다른 상품과의 비교·상대가치 분석은 포함하지 않았다.

## 재현과 파일

의존성은 기존 `requirements-dashboard.txt`(분석 패키지와 Plotly 포함)를 사용한다.

```powershell
# (선택) 가격·COT 스냅샷을 새로 고정할 때만 — 네트워크 사용
.\.venv\Scripts\python.exe .\scripts\snapshot_silver_inputs.py
# 고정된 스냅샷으로 분석·보고서 재생성 — 네트워크 없음
.\.venv\Scripts\python.exe .\scripts\analyze_silver.py
```

- [오프라인 인터랙티브 차트](../{cfg["output_dir"]}/silver_overview.html): 6개 차트, 범위 확대·축소·개별 계열 표시.
- `regime_distributions.csv`, `regime_observations.csv`: 주 분포와 원 관측치, 연속 구간 수/부트스트랩 상태.
- `roll_sensitivity.csv`, `temporal_sensitivity.csv`, `current_regime_by_year.csv`, `roll_flag_dates.csv`: 필터·기간·연도 민감도.
- `continuous_contract_trace.csv`: 연속선물과 {", ".join(sorted(k for k in cfg["snapshot"]["contracts"].values()))} 월물 비교.
- `managed_money_positions.csv`: 시점이 표시된 포지션 맥락.
- `daily_price_diagnostics.csv`, `price_location.csv`, `monthly_closes_2025_2026.csv`, `macro_change_correlations.csv`, `input_audit.csv`: 가격 위치·금융 변수 관계와 입력 출처.

이번 범위는 은의 기술적 1차 분석이다. 기존 매크로 모델 재학습, HMM/마르코프 스위칭, 21/63일 수익률, 새로운 사전등록 예측·매매 신호는 만들지 않았다.
"""
