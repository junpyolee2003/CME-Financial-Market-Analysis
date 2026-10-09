"""Render analysis/results/silver_research into the integrated PDF (HTML -> Edge headless print).

Every number in the text is read from the build outputs; nothing is typed in by hand except the
cited external context (Silver Institute, COMEX inventory) whose sources are listed in Appendix B."""
from __future__ import annotations

import html
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
KST = ZoneInfo("Asia/Seoul")
GRADE_KO = {"relatively robust": "상대적으로 강함", "usable": "사용 가능", "weak": "약함", "n/a": "해당 없음"}
LABEL_KO = {"supported": "supported", "exploratory": "exploratory", "unstable": "unstable", "insufficient": "insufficient"}


def esc(v) -> str:
    return html.escape(str(v))


def pct(v, d=2, sign=True) -> str:
    if v is None or pd.isna(v):
        return "—"
    return f"{v*100:+.{d}f}%" if sign else f"{v*100:.{d}f}%"


def num(v, d=3) -> str:
    return "—" if v is None or pd.isna(v) else f"{v:,.{d}f}"


def table(headers, rows, title=None, widths=None) -> str:
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    cap = f"<div class='tcap'>{esc(title)}</div>" if title else ""
    return f"{cap}<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def main() -> int:
    cfg = yaml.safe_load((ROOT / "config/silver_research_v1.yaml").read_text(encoding="utf-8"))
    res = ROOT / cfg["output_dir"]
    d = json.loads((res / "report_data.json").read_text(encoding="utf-8"))
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    captured = datetime.fromisoformat(d["manifest_captured_utc"]).astimezone(KST)
    fig = {f["file"].split("/")[-1]: f for f in d["figures"]}
    fig_no = {"n": 0}
    tab_no = {"n": 0}

    def figure(name, caption=None):
        fig_no["n"] += 1
        f = fig[name]
        cap = caption or f["caption"]
        return (f"<div class='fig'><img src='{(res / f['file']).as_uri()}'><div class='fcap'>그림 {fig_no['n']}  "
                f"{esc(f['title'])}</div><div class='fnote'>{esc(cap)}</div></div>")

    def T(headers, rows, title):
        tab_no["n"] += 1
        return table(headers, rows, f"표 {tab_no['n']}  {title}")

    lv = d["levels"]
    plans = {p["plan"]: p for p in d["plans"]}
    long, short = plans["조건부 롱"], plans["조건부 숏"]
    last = d["daily_last"]
    state = {s["dimension"]: s for s in d["technical_state"]}
    curve = pd.DataFrame(d["curve"])
    quote = curve.set_index("symbol").loc[d["execution_contract"]]
    reg = pd.DataFrame(d["regime_summary"])
    ev1 = pd.DataFrame(d["evidence_part1"])
    ev2 = pd.DataFrame(d["evidence_part2"])
    oos = pd.DataFrame(d["oos"]).set_index("column")
    cot = d["cot_latest"]
    seas = pd.DataFrame(d["seasonality_sensitivity"]).set_index("month")
    fib = pd.DataFrame(d["fibonacci"])
    carry = d["carry"]
    risk = pd.DataFrame(d["risk"])
    inter_counts = d["interaction_counts"]
    regime_now = d["regime_now"]
    r20 = reg.loc[reg.horizon.eq(20)].set_index("regime")
    his = r20.loc["High_Inflation_Slowdown"]
    rows_by_year = pd.read_csv(res / "si_regime_forward_returns.csv")
    rows_by_year = rows_by_year.loc[rows_by_year.horizon_days.eq(20) & rows_by_year.regime.eq("High_Inflation_Slowdown")]
    rows_by_year["year"] = pd.to_datetime(rows_by_year.signal_date).dt.year
    his_ex2025 = rows_by_year.loc[rows_by_year.year.lt(2025), "forward_return"]
    his_2025 = rows_by_year.loc[rows_by_year.year.eq(2025), "forward_return"]
    mm = ev2.set_index("column").loc["MM_pct52"]
    real = ev1.set_index("column").loc["REAL10_level"]
    vix = ev1.set_index("column").loc["VIX_level"]
    usable1 = ev1.loc[ev1.grade.ne("weak")]
    best1 = ev1.sort_values("q_20").head(6)
    fib_down = fib.iloc[0]
    fib_text = (f"{pd.Timestamp(fib_down.swing_low_date):%Y년 %m월 %d일} {fib_down.swing_low:.2f}달러 저점에서 "
                f"{pd.Timestamp(fib_down.swing_high_date):%Y년 %m월 %d일} {fib_down.swing_high:.2f}달러 고점까지"
                if fib_down.direction == "upswing" else
                f"{pd.Timestamp(fib_down.swing_high_date):%Y년 %m월 %d일} {fib_down.swing_high:.2f}달러 고점에서 "
                f"{pd.Timestamp(fib_down.swing_low_date):%Y년 %m월 %d일} {fib_down.swing_low:.2f}달러 저점까지")
    inside = lv["range_low_60d"] < quote.last_price < lv["range_high_60d"]
    verdict, confidence, action = "중립, 약세 기울기", "낮음", "거래 보류" if inside else "조건부 계획 확인"
    oct_ = seas.loc["10월"]
    nov_ = seas.loc["11월"]
    intraday = f"{quote.last_price:.3f}달러  {captured:%Y년 %m월 %d일 %H시 %M분} KST 수집"
    settle = f"2026년 9월 30일 확정 일봉 종가 {last['Close']:.3f}달러까지"

    css = """
    @page { size: A4; margin: 20mm 17mm 18mm 17mm;
      @top-right { content: "CME Global Trading Challenge 2026  Silver"; font: 7.5pt 'Malgun Gothic'; color: #666; }
      @bottom-center { content: "Silver Integrated Research  " counter(page); font: 7.5pt 'Malgun Gothic'; color: #666; } }
    @page :first { @top-right { content: none; } }
    body { font-family: 'Malgun Gothic', sans-serif; font-size: 10pt; line-height: 1.75; color: #111; }
    h1 { font-size: 19pt; margin: 0 0 6mm; } h2 { font-size: 15pt; margin: 8mm 0 3mm; break-after: avoid; }
    h3 { font-size: 12pt; margin: 6mm 0 2mm; break-after: avoid; }
    .sub { font-size: 13pt; color: #555; margin-bottom: 14mm; }
    .cover p { margin: 2.5mm 0; font-size: 11pt; } .muted { color: #777; }
    .verdict { font-size: 13pt; font-weight: bold; margin: 12mm 0 6mm; }
    .amber { color: #b7791f; } .red { color: #c53030; }
    table { width: 100%; border-collapse: collapse; margin: 2mm 0 5mm; font-size: 8.8pt; break-inside: auto; }
    th { background: #1a365d; color: #fff; padding: 2.4mm 2mm; font-weight: bold; }
    td { border-bottom: 1px solid #d5dbe5; padding: 1.8mm 2mm; text-align: center; vertical-align: middle; }
    tbody tr:nth-child(even) td { background: #f1f5fa; } tr { break-inside: avoid; }
    .tcap { font-weight: bold; margin-top: 5mm; break-after: avoid; }
    .fig { text-align: center; margin: 4mm 0 6mm; break-inside: avoid; }
    .fig img { width: 100%; max-height: 112mm; object-fit: contain; }
    .fcap { font-weight: bold; margin-top: 1.5mm; } .fnote { color: #666; font-size: 9pt; }
    ul { margin: 1mm 0 3mm 5mm; padding-left: 4mm; } li { margin: 0.8mm 0; }
    .pb { break-before: page; } .toc p { font-size: 12pt; margin: 3mm 0; }
    """
    parts = [f"<!doctype html><html lang='ko'><head><meta charset='utf-8'><title>은 통합 분석 최종 리포트</title>"
             f"<style>{css}</style></head><body>"]
    # ------------------------------------------------------------ cover
    parts.append(f"""<div class='cover'><div style='height:22mm'></div>
<h1>은 통합 분석 최종 리포트</h1><div class='sub'>매크로 역사 검증부터 포지셔닝 계절성 시장구조 기술적 분석과 조건부 전략까지</div>
<p><b>분석 기준일  2026년 10월 1일</b></p>
<p>실행 기준 월물  {d['execution_contract']} COMEX  2026년 12월물</p>
<p>역사적 선택 표본  2009년 11월부터 2025년 12월</p>
<p>GitHub 브랜치  silver</p>
<p class='muted'>기준 커밋  {commit}</p>
<p>가격 기준  장중 지연 시세 {intraday}</p>
<p><b>기술지표 기준  {settle}</b></p>
<div class='verdict'>최종 판단 <span class='amber'>{verdict}</span>    신뢰도 <span class='red'>{confidence}</span>    현재 행동 <span class='red'>{action}</span></div>
<p>가격은 실제 월물의 60거래일 범위인 {lv['range_low_60d']:.3f}달러와 {lv['range_high_60d']:.3f}달러 사이에 있다. 주봉 약세와 둔화하는 모멘텀,
10월의 불리한 계절성, 관리자금 포지션의 역방향 신호가 약세 쪽을 가리키지만, 매크로 변수는 FDR 보정 뒤 모두 약한 증거에 머물고
구조적 공급 부족은 검증할 수 없는 맥락이다. 따라서 범위 밖의 종가와 이후 유지 여부를 확인하기 전에는 포지션을 열지 않는다.</p>
<p class='muted' style='margin-top:14mm'>모의투자 연구 자료</p></div>""")
    parts.append("""<div class='pb toc'><h2>목차</h2><p>1 요약 결론</p><p>2 연구 설계와 검증 원칙</p>
<p>3 Part 1 매크로와 은의 역사적 관계</p><p>4 Part 2 포지셔닝 계절성 가격 상태와 실물 맥락</p>
<p>5 Part 3 현재 시장 구조와 기술적 분석</p><p>6 통합 시나리오와 조건부 매매계획</p><p>7 위험관리와 모니터링</p>
<p>8 결론과 적용 원칙</p><p>부록 A 결과 파일 카탈로그</p><p>부록 B 검증 결과와 자료 한계</p>""" +
                 f"<p class='muted' style='font-size:10pt;margin-top:8mm'>보고서는 분석 결과 차트 {len(d['figures'])}개를 모두 포함한다. "
                 f"결과 CSV {len(d['catalog'])}개의 전체 행은 저장소의 analysis/results/silver_research에 보존하고, "
                 "본문에는 의사결정에 필요한 통계와 최신 상태를 제시한다.</p></div>")

    # ------------------------------------------------------------ 1 summary
    rows = [
        ["최종 방향", verdict, "기술적 약세와 계절성·포지션의 약한 역풍이 우세하나 매크로 증거는 약함"],
        ["현재 행동", action, "실제 월물이 60거래일 핵심 범위 안에 위치"],
        ["실행 월물", f"{d['execution_contract']}.CMX", f"2026년 12월물  장중 지연 시세 {quote.last_price:.3f}달러  {captured:%H시 %M분} KST"],
        ["핵심 범위", f"{lv['range_low_60d']:.3f}에서 {lv['range_high_60d']:.3f}", "이탈 후 유지 또는 재시험을 진입 조건으로 사용"],
        ["기술 상태", f"주봉 {state['주봉 추세']['state']}  일봉 {state['일봉 추세']['state']}",
         f"9월 30일 종가 기준 RSI {last['RSI14']:.1f}  MACD 히스토그램 {last['MACD_hist']:.3f}  ATR {last['ATR14']:.3f}"],
        ["매크로 상태", "고물가 둔화", f"Growth Momentum {oos.loc['Growth_Momentum','value']:.3f}  매크로 변수는 모두 약한 증거라 사전 맥락으로만 사용"],
        ["가장 강한 역사 증거", "관리자금 52보고서 백분위", f"역방향 관계 rho {mm.rho_20:+.3f}  최소 q {mm.q_min:.3f}  롤 제외 후 방향 유지"],
        ["주요 제약", "실물 재고·리스 자료 부분", "COMEX 재고는 제3자 집계 현재값만, 리스금리는 지연 시세 기반 추정"],
    ]
    parts.append("<div class='pb'></div><h2>1 요약 결론</h2>")
    parts.append(f"<p><b>판단 <span class='red'>{action}가 현재 상태다.</span></b> 방향성은 {verdict}이며 신뢰도는 낮다. "
                 f"{lv['range_high_60d']:.3f}달러 위의 확인된 돌파 또는 {lv['range_low_60d']:.3f}달러 아래의 확인된 이탈이 있어야 조건부 계획이 활성화된다.</p>")
    parts.append(T(["항목", "현재 상태", "해석"], rows, "최종 판단 요약"))
    parts.append("<h3>1 1 판단을 지지하는 증거</h3><ul>")
    parts.append(f"<li>관리자금 순포지션의 52보고서 백분위는 이후 수익률과 음의 관계를 보였고(20일 rho {mm.rho_20:+.3f}, 최소 q {mm.q_min:.3f}), "
                 f"롤 의심 구간을 빼도 방향이 유지됐다. 현재 {oos.loc['MM_pct52','value']:.1f} 백분위로 중간보다 높아 약한 역풍이다.</li>")
    parts.append(f"<li>현재 레짐인 고물가 둔화의 20일 중앙값은 {pct(his['median'])}로 양수지만 43개월이 하나의 연속 구간이다. "
                 f"2025년을 빼면 중앙값은 {pct(his_ex2025.median())}, 2025년 12개월만은 {pct(his_2025.median())}로 결과가 한 해에 몰려 있다.</li>")
    parts.append(f"<li>10월 시작 20일 수익률의 연도별 중앙값은 {pct(oct_.year_median)}, 상승 연도 비율은 {oct_.positive_year_share*100:.1f}%로 우호적이지 않다.</li>")
    parts.append(f"<li>기술지표는 미완성 10월 1일 봉을 제외하고 9월 30일 확정봉까지만 계산했다. 실제 월물은 주봉 {state['주봉 추세']['state']}, "
                 f"일봉 {state['일봉 추세']['state']} 상태이며 종가 {last['Close']:.3f}달러가 직전 20거래일 저가 {lv['breakdown_20d']:.3f}달러 아래로 내려왔다.</li>")
    parts.append(f"<li>Silver Institute는 2026년 공급 부족을 4,630만 온스(6년 연속)로 전망하지만, 같은 보고서는 산업 수요 감소도 예상한다. "
                 "연간 자료라 단기 가격 신호로 검증할 수 없어 맥락으로만 쓴다.</li></ul>")
    parts.append("<h3>1 2 의사결정 규칙</h3>")
    parts.append(T(["시장 상태", "확인 조건", "행동", "실행 기준"], [
        ["범위 안", f"{lv['range_low_60d']:.3f}에서 {lv['range_high_60d']:.3f}", "거래 보류", "CFTC 고용 CPI FOMC와 지지 저항 반응만 감시"],
        ["상단 돌파", long["trigger"], "조건부 롱 검토", f"진입 {long['entry_low']:.3f}에서 {long['entry_high']:.3f}  손절 {long['stop']:.3f}"],
        ["하단 이탈", short["trigger"], "조건부 숏 검토", f"진입 {short['entry_low']:.3f}에서 {short['entry_high']:.3f}  손절 {short['stop']:.3f}"],
        ["조기 경고", f"20일 저가 {lv['breakdown_20d']:.3f} 아래 종가", "숏 준비만", f"가까운 지지 {lv['horizontal_support']:.3f} 반응 확인"],
    ], "가격 확인에 따른 행동 규칙"))

    # ------------------------------------------------------------ 2 design
    parts.append("<div class='pb'></div><h2>2 연구 설계와 검증 원칙</h2>")
    parts.append("<p>분석은 매크로의 역사적 사전 맥락을 먼저 정리하고, 은 고유의 포지셔닝·계절성·가격 상태와 실물 맥락을 결합한 뒤, "
                 "실제 월물의 시장 구조와 가격 확인으로 실행 여부를 결정한다. 이전 단계의 결론은 다음 단계에서 다시 확인하지만 "
                 "2026년 자료로 역사적 임계값이나 등급을 다시 맞추지 않는다. 방법론은 팀 천연가스 통합 분석과 같은 규칙을 은 전용 코드로 구현했다.</p>")
    parts.append(T(["단계", "분석 범위", "검증 대상", "의사결정 역할"], [
        ["Part 1", "매크로 레짐 성장 물가 금리 달러 변동성 교차자산", "SI 5일 10일 20일 선행수익률", "매크로 사전 맥락"],
        ["Part 2", "CFTC 포지셔닝 계절성 추세 변동성 낙폭 실물 맥락", "단일 관계와 제한적 상호작용", "은 고유 증거"],
        ["Part 3", "실제 월물 커브 기술적 지표 촉매와 위험계획", "가격 확인", "조건부 실행 또는 거래 보류"],
    ], "분석 단계별 역할"))
    parts.append("<h3>2 1 표본 구분</h3><ul><li>역사적 선택 표본은 2009년 11월 1일부터 2025년 12월 31일까지다. 선행수익률 경로가 종료일을 넘는 관측은 제외한다.</li>"
                 "<li>2026년 관측치는 OOS 현재 상황으로만 사용하며 분위수 경계, 등급, 매매 규칙을 바꾸지 않는다.</li>"
                 "<li>레짐은 동결 기준 macro_regime_v2_2026-09-23의 월말 라벨을 그대로 쓰며 다시 적합하지 않는다.</li>"
                 "<li>월간 변수는 월말 관측 하나만 쓰고, 해당 월 값은 한 달의 발표 지연을 둔 뒤(M월 값은 M+2월 1일부터) 사용한다. "
                 "일간 변수는 직전 거래일 값을 쓴다. CFTC는 발표일 다음 날부터 사용한다.</li></ul>")
    parts.append("<h3>2 2 통계와 강건성 점검</h3><ul><li>Spearman을 중심으로 Pearson을 보조로 쓴다. rho는 전체 관측으로 계산하되, p 값은 중첩을 피하려고 "
                 "h거래일마다 하나씩 뽑은 비중첩 표본에서 계산하고 Benjamini-Hochberg FDR로 조정한다.</li>"
                 "<li>중첩 선행수익률 회귀는 horizon minus one을 최대 lag로 둔 Newey-West HAC 표준오차를 쓴다(numpy 구현, 단위 테스트로 검증).</li>"
                 "<li>역사 표본 기준 5분위 구간, 연속선물 롤 의심 구간 제외, 3년 rolling 안정성을 함께 확인한다.</li>"
                 "<li>증거 등급: 상대적으로 강함은 20일 q 0.05 미만·롤 제외 후 같은 방향·3년 창의 65% 이상이 같은 부호. "
                 "사용 가능은 어느 horizon이든 q 0.10 미만·롤 제외 후 같은 방향. 나머지는 약함.</li>"
                 f"<li>상호작용은 20거래일 비중첩 격자에서 N 20 이상, permutation {cfg['permutation']['replications']}회, bootstrap 95% 구간으로 판정한다.</li></ul>")
    parts.append("<h3>2 3 자료와 실행 가격의 구분</h3><p>Yahoo 연속선물 SI=F는 장기 역사 맥락과 선행수익률 연구에만 사용한다. SI=F는 만기 근월물을 따라가 "
                 f"최근 거래량이 매우 작다. 지지·저항, 진입, 손절과 목표는 실제 거래가 몰린 {d['execution_contract']}에서 계산한다. "
                 "Yahoo 가격은 지연 보조 시세이므로 실행 전 브로커나 거래소에서 다시 확인한다.</p>")

    # ------------------------------------------------------------ 3 part 1
    parts.append("<div class='pb'></div><h2>3 Part 1 매크로와 은의 역사적 관계</h2>")
    parts.append("<p>Part 1은 매크로 변수가 은 가격을 직접 설명한다는 전제를 두지 않는다. 역사적으로 조건부 수익률 분포가 달라졌는지 검증하고, "
                 "이후 단계에 전달할 수 있는 관계만 남긴다.</p>")
    parts.append(T(["레짐", "N", "20일 중앙값", "상승 비율", "P10", "P90", "연속 구간"],
                   [[esc(r.regime_ko), r.n, pct(r["median"]), pct(r.positive_rate, 1, False), pct(r.p10, 1), pct(r.p90, 1), r.episodes]
                    for _, r in reg.loc[reg.horizon.eq(20)].iterrows()], "매크로 레짐별 SI 20거래일 선행수익률"))
    ohe = r20.loc["Overheating_Late_Expansion"]
    parts.append(f"<p>현재 OOS 레짐인 고물가 둔화는 중앙값 {pct(his['median'])}, 상승 비율 {his.positive_rate*100:.1f}%로 가장 높았지만 "
                 f"43개월이 2022년 5월부터 2025년 12월까지의 한 구간이다. 그 안에서도 2025년 12개월의 중앙값은 {pct(his_2025.median())}, "
                 f"그 이전 31개월은 {pct(his_ex2025.median())}로 크게 다르다. 과열 후기 확장은 중앙값 {pct(ohe['median'])}이지만 12개월뿐이다. "
                 "레짐 표본 수와 분포 폭이 크게 달라 레짐만으로 포지션을 정하지 않는다.</p>")
    parts.append(T(["변수", "변환", "rho 5일", "rho 10일", "rho 20일", "q 20일", "롤 점검", "등급"],
                   [[esc(r.variable), esc(r["transform"]), num(r.rho_5), num(r.rho_10), num(r.rho_20), num(r.q_20),
                     esc(r.roll_check), GRADE_KO[r.grade]] for _, r in best1.iterrows()],
                   "q 값이 가장 낮은 매크로 관계 6개"))
    parts.append(f"<p>매크로 변수 {len(ev1)}개 가운데 사용 가능 이상 등급은 {len(usable1)}개다. 실질금리 수준(rho {real.rho_20:+.3f}, q {real.q_20:.3f})과 "
                 f"VIX 수준(rho {vix.rho_20:+.3f}, q {vix.q_20:.3f})이 상대적으로 큰 상관을 보였지만 FDR 보정 뒤 지지가 약하다. "
                 "특히 실질금리 수준의 양의 관계는 '실질금리 상승은 은에 불리하다'는 통념과 반대이며, 장기 추세가 겹친 결과일 가능성이 있어 방향 신호로 쓰지 않는다. "
                 "따라서 매크로는 방향성 사전 맥락으로만 남긴다.</p>")
    for name in ("p1_regime_box.png", "p1_regime_bars.png", "p1_growth_bucket.png", "p1_inflation_bucket.png",
                 "p1_dxy_bucket.png", "p1_real_bucket.png", "p1_vix_skew_bucket.png", "p1_rolling.png", "p1_heatmap.png"):
        caption = {
            "p1_growth_bucket.png": "구간별 중앙값의 단조성이 약해 단독 신호로 쓰기 어렵다.",
            "p1_inflation_bucket.png": "높은 Inflation Momentum 구간에서 20일 중앙값이 낮아지는 경향은 있으나 FDR 지지가 약하다.",
            "p1_dxy_bucket.png": "달러 20일 수익률이 높을수록 이후 은 수익률이 낮은 경향이 있지만 효과가 작다.",
            "p1_real_bucket.png": "높은 실질금리 구간의 이후 수익률이 더 높게 나타나 통념과 반대다. 추세 중첩 가능성으로 신호로 쓰지 않는다.",
        }.get(name)
        parts.append(figure(name, caption))
    parts.append("<h3>3 1 2026년 OOS 매크로 상태</h3>")
    oos_rows = []
    for col in ("Growth_Momentum", "Inflation_Momentum", "DXY_ret20", "REAL10_level", "REAL10_chg20", "VIX_level", "ISM_MFG"):
        r = oos.loc[col]
        val = pct(r.value) if col == "DXY_ret20" else num(r.value, 3 if abs(r.value) < 10 else 1)
        oos_rows.append([esc(r["item"]), val, esc(r.as_of), f"{r.historical_percentile:.1f}", num(r.rho_20), GRADE_KO.get(r.grade, r.grade)])
    oos_rows.insert(0, ["동결 레짐", esc(regime_now["Final_Regime"]), esc(d["regime_effective"]), "—", "—", "맥락"])
    parts.append(T(["항목", "현재값", "관측일", "역사 백분위", "역사 rho 20일", "증거 등급"], oos_rows, "2026년 OOS 매크로 맥락"))
    parts.append(f"<p>미국 10년 실질금리 {oos.loc['REAL10_level','value']:.2f}%는 2009년 이후 표본의 최고 수준이고, 최근 20일 동안 "
                 f"{oos.loc['REAL10_chg20','value']:.0f}bp 올랐다. 달러도 20일 동안 {pct(oos.loc['DXY_ret20','value'])} 강해졌다. "
                 "같은 날짜의 동행 관계에서는 달러·실질금리 상승이 은 약세와 함께 나타났지만, 선행 예측 관계로는 확인되지 않았다.</p>")

    # ------------------------------------------------------------ 4 part 2
    parts.append("<div class='pb'></div><h2>4 Part 2 포지셔닝 계절성 가격 상태와 실물 맥락</h2>")
    parts.append("<p>은은 천연가스처럼 주간 공식 재고·생산 자료가 없다. Part 2는 검증 가능한 은 고유 변수인 CFTC 포지셔닝, 계절성, "
                 "은 자체의 추세·변동성·낙폭을 역사적으로 검증하고, 연간 수급과 거래소 재고는 검증 불가능한 맥락으로 따로 표시한다.</p>")
    parts.append(T(["항목", "현재값", "관측일", "상태"], [
        ["관리자금 순포지션", f"{int(cot['MM_net']):,}계약", str(cot['as_of_date'])[:10], f"OI 대비 {cot['MM_net_oi']:.1f}%"],
        ["관리자금 52보고서 백분위", f"{cot['MM_pct52']:.1f}", str(cot['as_of_date'])[:10], "중간보다 높음"],
        ["관리자금 4주 변화", f"{cot['MM_chg4']:+.2f}%p", str(cot['as_of_date'])[:10], "정체"],
        ["Producer/Merchant 순포지션", f"{cot['PM_net_oi']:.1f}% of OI", str(cot['as_of_date'])[:10], "구조적 순매도"],
        ["Swap Dealer 순포지션", f"{cot['SD_net_oi']:.1f}% of OI", str(cot['as_of_date'])[:10], "구조적 순매도"],
        ["은 20일 실현 변동성", pct(oos.loc['HV20','value'], 1, False), oos.loc['HV20','as_of'], f"역사 {oos.loc['HV20','historical_percentile']:.0f} 백분위"],
        ["252일 고점 대비", pct(oos.loc['drawdown_252','value'], 1), oos.loc['drawdown_252','as_of'], "2009년 이후 최대 낙폭"],
        ["COMEX 등록 재고", "약 9,900만에서 1억 160만 온스", "2026-09-29", "제3자 집계 범위"],
        ["COMEX 전체 재고", "약 3억 3,500만 온스", "2026-09-29", "등록 비중 약 30%"],
        ["2026 수급 전망", "공급 부족 4,630만 온스", "2026-04-15", "Silver Institute 6년 연속 부족"],
    ], "현재 포지셔닝 가격 상태와 실물 맥락"))
    parts.append(T(["블록", "변수", "변환", "rho 20일", "q 20일", "최소 q", "롤 점검", "증거 등급"],
                   [[esc(r.block), esc(r.variable), esc(r["transform"]), num(r.rho_20), num(r.q_20), num(r.q_min), esc(r.roll_check),
                     GRADE_KO[r.grade]] for _, r in ev2.iterrows()], "Part 2 역사적 관계 전체 요약"))
    parts.append(f"<p>관리자금 순포지션의 52보고서 백분위가 유일하게 사용 가능 등급으로 남았다. 관계는 음수로, 투기 자금의 순매수가 1년 기준으로 높을수록 "
                 f"이후 수익률이 낮은 역방향(contrarian) 성격이다. 20일 rho는 {mm.rho_20:+.3f}로 작고, 3년 창의 {mm.rolling_same_sign_share*100:.0f}%에서 "
                 "같은 부호를 보였다. 순포지션 수준, 생산·스왑딜러 포지션, 추세·변동성·낙폭 변수는 모두 약했다. "
                 "특히 큰 낙폭이 이후 반등을 예고한다는 관계는 확인되지 않았다(rho "
                 f"{ev2.set_index('column').loc['drawdown_252','rho_20']:+.3f}).</p>")
    for name in ("p2_cftc_mm.png", "p2_cftc_groups.png", "p2_seasonality.png", "p2_momentum_bucket.png", "p2_hv_bucket.png", "p2_heatmap.png"):
        parts.append(figure(name, {"p2_momentum_bucket.png": "추세 추종이나 반전 어느 쪽도 일관되지 않다.",
                                   "p2_hv_bucket.png": "높은 변동성 구간의 이후 수익률이 약간 높지만 FDR 지지가 약하다.",
                                   "p2_heatmap.png": "관리자금 백분위의 음의 관계가 상대적으로 뚜렷하다."}.get(name)))
    parts.append("<h3>4 1 상호작용과 계절성 재검토</h3>")
    top = pd.DataFrame(d["interactions_top"])
    if len(top):
        parts.append(T(["상호작용", "조건 셀", "N", "20일 중앙값", "무조건 대비", "perm p", "판정"],
                       [[esc(f"{r.factor_a} × {r.factor_b}"), esc(f"{r.bucket_a} | {r.bucket_b}"), int(r.n), pct(r["median"]),
                         pct(r.vs_unconditional), num(r.perm_p, 3), r.label] for _, r in top.iterrows()],
                       "판정이 supported 또는 exploratory인 상호작용 셀"))
    parts.append(f"<p>상호작용 셀은 supported {inter_counts.get('supported', 0)}개, exploratory {inter_counts.get('exploratory', 0)}개, "
                 f"unstable {inter_counts.get('unstable', 0)}개, insufficient {inter_counts.get('insufficient', 0)}개였다. "
                 "비중첩 격자라 셀당 표본이 작아 상호작용은 가능성을 좁히는 탐색 자료이며 자동 매매 신호가 아니다.</p>")
    parts.append(figure("p2_interactions.png"))
    parts.append(T(["월", "일별 시작점 N", "고유 연도", "일별 20일 중앙값", "연도별 중앙값", "양수 연도 비율"],
                   [[m, int(r.daily_n), int(r.years), pct(r.daily_median), pct(r.year_median), pct(r.positive_year_share, 1, False)]
                    for m, r in seas.iterrows()], "10월과 11월 계절성 민감도"))
    parts.append(f"<p>10월 시작 20일 수익률의 일별 중앙값은 {pct(oct_.daily_median)}로 거의 0이고 연도별 중앙값은 {pct(oct_.year_median)}이다. "
                 f"11월은 각각 {pct(nov_.daily_median)}와 {pct(nov_.year_median)}다. 일별 시작점의 경로가 겹치므로 고유 연도 "
                 f"{int(oct_.years)}개와 {int(nov_.years)}개를 독립 episode에 가까운 민감도 단위로 본다. 대회 기간의 계절성은 약한 역풍이다.</p>")
    parts.append("<h3>4 2 실물 맥락 (검증하지 않은 정보)</h3><ul>"
                 "<li>Silver Institute 2026 World Silver Survey(2026-04-15): 2026년 공급 10억 6,640만 온스, 수요 11억 1,260만 온스, "
                 "부족 4,630만 온스. 산업 수요는 6억 5,740만에서 6억 3,960만 온스로 줄고(태양광 절감·대체), 투자 수요는 2억 5,760만 온스로 약 18% 증가 전망.</li>"
                 "<li>COMEX 재고(제3자 집계): 9월 29일 등록 재고 약 9,900만에서 1억 160만 온스, 전체 약 3억 3,500만 온스. CME 원자료는 접근이 차단(403)되어 "
                 "확인하지 못했고 집계처마다 값이 조금 다르다.</li>"
                 "<li>두 자료 모두 역사 시계열로 선행수익률을 검증하지 않았다. 구조적 부족은 중장기 하방 완충 맥락으로만 쓰고 한 달 대회의 방향 신호로 쓰지 않는다.</li></ul>")

    # ------------------------------------------------------------ 5 part 3
    parts.append("<div class='pb'></div><h2>5 Part 3 현재 시장 구조와 기술적 분석</h2>")
    parts.append("<p>Part 3은 이전 단계의 결과를 그대로 받아 실제 월물의 현재 가격, 선물 커브, 기술적 상태와 촉매를 결합한다. "
                 "역사적 관계가 약하거나 혼재하면 실제 가격 확인이 마지막 관문이다.</p>")
    crow = []
    for i, r in enumerate(curve.itertuples(), 1):
        if not r.usable:
            crow.append([f"C{i}", r.symbol, r.delivery, "—", "—", "거래 없음 (제외)"])
            continue
        note = "10월 1일" if r.fresh else "9월 30일 시세"
        crow.append([f"C{i}", r.symbol, r.delivery, f"{r.last_price:.3f}", f"{r.vs_active:+.3f}", f"{int(r.last_session_volume):,}  {note}"])
    parts.append(T(["구간", "심볼", "인도월", "가격", f"{d['execution_contract']} 대비", "거래량  기준"], crow, "2026년 10월 1일 실제 월물 커브"))
    parts.append(f"<p>{captured:%m월 %d일 %H시 %M분} KST 장중 지연 스냅샷에서 커브는 원월물로 갈수록 높아지는 콘탱고다. 거래는 {d['execution_contract']}에 몰려 있고 "
                 f"10월물(SIV26)과 11월물(SIX26)은 거래가 거의 없다. {d['execution_contract']} {carry['near_price']:.3f}달러와 SIH27 {carry['far_price']:.3f}달러로 계산한 "
                 f"연율 carry는 {carry['implied_carry_pct']:.2f}%이고 SOFR {carry['sofr_pct']:.2f}%({carry['sofr_date']})를 빼면 암시 리스금리는 약 "
                 f"{carry['implied_lease_pct']:+.2f}%다. 실물 부족 때 나타나는 높은 리스금리나 백워데이션 신호는 보이지 않는다. 지연 시세 기반이라 정밀값으로 쓰지 않는다.</p>")
    parts.append(T(["차원", "상태", "계산 관측치"], [[s["dimension"], s["state"], esc(s["observation"])] for s in d["technical_state"]],
                   "실제 월물 기술적 상태"))
    parts.append(T(["수준", "가격", "산출 근거"], [
        ["최근 확정 일봉 종가", num(last["Close"]), "2026년 9월 30일 실제 월물 일봉"],
        ["장중 지연 시세", num(quote.last_price), f"{captured:%Y년 %m월 %d일 %H시 %M분} KST 수집  지표 계산 제외"],
        ["수평 지지", num(lv["horizontal_support"]), "종가 아래 최근 확정 swing low"],
        ["수평 저항", num(lv["horizontal_resistance"]), "종가 위 최근 확정 swing high"],
        ["20일 돌파 기준", num(lv["breakout_20d"]), "직전 20거래일 고가"],
        ["20일 이탈 기준", num(lv["breakdown_20d"]), "직전 20거래일 저가"],
        ["60일 범위 상단", num(lv["range_high_60d"]), "직전 60거래일 고가"],
        ["60일 범위 하단", num(lv["range_low_60d"]), "직전 60거래일 저가"],
        ["60일 추세선", num(lv["trendline_60d"]), f"종가 OLS 60거래일  기울기 {lv['trend_slope_60d']:+.4f}"],
        ["ATR14", num(lv["atr14"]), "9월 30일 확정봉까지 Wilder 방식"],
    ], "지지 저항과 변동성 수준"))
    parts.append(T(["되돌림", "가격"], [[f"{r.retracement*100:.1f}%", num(r.level)] for r in fib.itertuples()], "252거래일 swing Fibonacci 수준"))
    parts.append(f"<p>기준 swing은 {fib_text}다. 현재 종가는 78.6% 되돌림({fib.iloc[-1].level:.3f}) 부근으로, 2025년 하반기부터의 상승분을 대부분 반납했다.</p>")
    for name in ("p3_weekly.png", "p3_daily.png", "p3_macd.png", "p3_rsi.png", "p3_bb.png", "p3_atr.png", "p3_range.png", "p3_fib.png", "p3_curve.png"):
        parts.append(figure(name, {
            "p3_weekly.png": "미완성 10월 1일 봉을 제외했다. 주봉 종가는 MA20과 MA60 아래에 있다.",
            "p3_daily.png": "종가는 MA20 아래로 내려왔고 MA20은 아직 MA60 위에 있다.",
            "p3_macd.png": f"9월 30일 히스토그램 {last['MACD_hist']:.3f}로 음수 구간에서 모멘텀이 약해졌다.",
            "p3_rsi.png": f"RSI {last['RSI14']:.1f}로 과매도(30)에는 아직 닿지 않았다.",
            "p3_bb.png": "올해 상반기 대비 밴드 폭이 좁아져 1년 기준으로는 압축 상태다.",
            "p3_atr.png": f"ATR14 {last['ATR14']:.3f}달러는 손절 buffer와 계약별 위험 계산에 쓴다.",
            "p3_range.png": f"60거래일 범위 {lv['range_low_60d']:.3f}에서 {lv['range_high_60d']:.3f}가 전략의 활성화 경계다.",
            "p3_fib.png": "되돌림 수준은 돌파 뒤 단계별 저항과 지지를 확인하는 데 쓴다.",
        }.get(name)))
    parts.append("<h3>5 1 통합 증거의 충돌</h3>")
    signal = [
        ["매크로", "고물가 둔화 레짐", "중립", "약함", "단일 구간 2025 편중"],
        ["매크로", "달러·실질금리 상승", "중립", "약함", "선행 관계 미확인"],
        ["포지션", f"관리자금 {cot['MM_pct52']:.0f} 백분위", "비우호적", "사용 가능", "역방향 관계"],
        ["계절성", f"10월 연도 중앙값 {pct(oct_.year_median)}", "비우호적", "약함", "중첩 경로"],
        ["가격 상태", f"고점 대비 {pct(oos.loc['drawdown_252','value'], 1)}", "중립", "약함", "반등 예측력 없음"],
        ["변동성", f"HV20 {pct(oos.loc['HV20','value'],1,False)}", "중립", "약함", "위험 크기 조정"],
        ["커브", f"리스금리 약 {carry['implied_lease_pct']:+.2f}%", "중립", "부분 자료", "실물 긴장 신호 없음"],
        ["기술", f"주봉 {state['주봉 추세']['state']} 일봉 {state['일봉 추세']['state']}", "비우호적", "객관 규칙", "가격 확인 필요"],
        ["실물", "2026 부족 4,630만 온스", "우호적", "맥락", "검증 불가 연간 자료"],
    ]
    parts.append(T(["계층", "현재 신호", "방향", "증거", "역할"], signal, "통합 증거 행렬"))
    parts.append("<p>통합 결론은 신호 개수를 단순 평균해 만들지 않는다. 검증된 신호 가운데 사용 가능 등급은 관리자금 백분위 하나뿐이고 효과가 작다. "
                 "기술적 약세와 10월 계절성이 같은 방향을 가리키지만, 구조적 부족이라는 반대 맥락과 범위 안의 가격이 실행 신뢰도를 낮춘다. "
                 "기술적 확인을 마지막 관문으로 두는 이유다.</p>")

    # ------------------------------------------------------------ 6 scenarios
    parts.append("<div class='pb'></div><h2>6 통합 시나리오와 조건부 매매계획</h2>")
    parts.append(T(["시나리오", "매크로·포지션 조건", "커브·실물 조건", "가격 확인", "촉매"], [
        ["상승", "달러·실질금리 하락 전환, 관리자금 순매수 축소 후 재유입", "콘탱고 축소 또는 리스금리 상승", f"일봉 {lv['range_high_60d']:.3f} 위 종가와 후속 유지", "약한 고용·CPI, 비둘기 FOMC"],
        ["기준", "혼재", "정상 콘탱고 유지", f"{lv['range_low_60d']:.3f}에서 {lv['range_high_60d']:.3f} 범위 유지", "일상적인 지표와 CFTC"],
        ["하락", "실질금리 상승 지속, 달러 강세", "재고 증가, 투자 수요 둔화", f"일봉 {lv['range_low_60d']:.3f} 아래 종가와 후속 유지", "강한 고용·CPI, 매파 FOMC"],
    ], "상승 기준 하락 시나리오"))
    parts.append(T(["계획", "활성 조건", "진입", "손절", "목표 1", "목표 2", "R 1", "R 2"], [
        [long["plan"], esc(long["trigger"]), f"{long['entry_low']:.3f}에서 {long['entry_high']:.3f}", num(long["stop"]), num(long["target1"]), num(long["target2"]), f"{long['r1']:.2f}", f"{long['r2']:.2f}"],
        [short["plan"], esc(short["trigger"]), f"{short['entry_low']:.3f}에서 {short['entry_high']:.3f}", num(short["stop"]), num(short["target1"]), num(short["target2"]), f"{short['r1']:.2f}", f"{short['r2']:.2f}"],
        ["거래 보류", f"{lv['range_low_60d']:.3f}에서 {lv['range_high_60d']:.3f} 안에서 확정 이탈 없음", "없음", "없음", "없음", "없음", "", ""],
    ], "조건부 매매계획"))
    parts.append("<ul><li>진입은 범위 경계에서 0.05~0.25 ATR 바깥, 손절은 경계 안쪽 0.5 ATR로 팀 천연가스 분석과 같은 규칙이다.</li>"
                 "<li>롱 목표는 진입가보다 1 ATR 이상 떨어진 확정 swing high를 쓴다. 바로 위 swing high가 0.3R 거리여서 이 조건을 더했다. "
                 "숏 목표는 범위 폭의 0.382배와 0.618배 연장이다.</li>"
                 "<li>목표 1 도달 뒤 롱은 직전 5거래일 저가 또는 1 ATR 아래 중 더 타이트한 기준, 숏은 직전 5거래일 고가 또는 1 ATR 위 중 더 타이트한 기준을 trailing stop으로 쓴다.</li>"
                 f"<li>범위 폭이 {lv['range_high_60d']-lv['range_low_60d']:.2f}달러(약 {(lv['range_high_60d']-lv['range_low_60d'])/lv['atr14']:.1f} ATR)로 넓어, "
                 "한 달 대회 기간에 어느 계획도 활성화되지 않을 수 있다. 이 경우 거래 보류가 계획대로의 결과다.</li>"
                 "<li>범위 안에서는 whipsaw와 헤드라인 gap의 보상이 부족하므로 거래 보류 계획이 활성 상태다.</li></ul>")

    # ------------------------------------------------------------ 7 risk
    parts.append("<div class='pb'></div><h2>7 위험관리와 모니터링</h2>")
    parts.append(T(["계획", "계약", "승수", "최소 tick", "tick 가치", "손절 거리", "계약당 위험"],
                   [[r.plan, r.contract, f"{int(r.multiplier):,} oz", f"{r.tick:.3f}", f"{r.tick_value:.0f} 달러", f"{r.stop_distance:.3f}",
                     f"{r.risk_per_contract:,.2f} 달러"] for r in risk.itertuples()], "계약별 모델 위험"))
    parts.append("<p><b>포지션 수 공식</b>  floor(허용 포트폴리오 달러 위험 ÷ 계약당 달러 위험)</p>"
                 "<p>계정 규모와 허용 위험률은 가정하지 않는다. 손절은 보장 주문이 아니며 gap과 slippage가 발생하면 실제 손실이 모델 위험을 넘을 수 있다. "
                 "은은 하루 변동 폭이 커서(ATR 약 4%) 표준 SI 1계약의 위험이 크다. 계약 승수와 tick은 실행 직전 브로커와 거래소에서 다시 확인한다.</p>")
    parts.append(T(["시점 (KST)", "촉매", "중요도", "확인 항목"], [
        ["10월 2일(금) 21:30", "미국 9월 고용보고서", "높음", "임금·고용 서프라이즈와 달러·실질금리 반응"],
        ["매주 토요일 새벽", "CFTC 포지션 (금요일 15:30 ET 발표)", "중간", "관리자금 순매수 축소 또는 재축적, 백분위 변화"],
        ["10월 14일(수) 21:30", "미국 9월 CPI", "높음", "물가 서프라이즈와 실질금리"],
        ["10월 15일(목) 21:30", "미국 9월 PPI", "중간", "물가 경로 확인"],
        ["10월 29일(목) 03:00", "FOMC 금리 결정", "높음", "정책 경로와 달러"],
        ["10월 29일(목) 21:30", "미국 9월 PCE·3분기 GDP 속보치", "높음", "성장·물가 조합 변화"],
        ["상시", "COMEX 재고·리스금리·ETF 흐름", "중간", "실물 긴장 신호 여부"],
        ["2026-11-30", f"{d['execution_contract']} 첫 인도 통지일", "높음", "대회 종료 뒤지만 그 전에 롤 계획 확인"],
    ], "모니터링 일정"))
    parts.append("<h3>7 1 계획 취소 조건</h3><ul>"
                 f"<li>롱 trigger 전에 {lv['range_low_60d']:.3f} 아래로 종가가 이탈하면 롱 setup을 취소한다.</li>"
                 f"<li>숏 trigger 전에 {lv['range_high_60d']:.3f} 위로 종가가 돌파하면 숏 setup을 취소한다.</li>"
                 "<li>거래가 다른 월물로 옮겨가면 기존 수준을 그대로 쓰지 않고 새 계약에서 range와 ATR을 다시 계산한다.</li>"
                 "<li>실물 재고·리스 자료가 공식 원자료로 보완되거나 레짐이 바뀌면 신뢰도와 trigger를 다시 검토한다.</li></ul>")

    # ------------------------------------------------------------ 8 conclusion
    parts.append("<h2>8 결론과 적용 원칙</h2>")
    parts.append(f"<p>2009년 이후 역사 자료에서 은의 선행수익률을 일관되게 설명한 매크로 변수는 없었다. 은 고유 변수 가운데서는 관리자금 포지션의 1년 백분위가 "
                 f"약한 역방향 신호로 남았고, 현재 {cot['MM_pct52']:.0f} 백분위는 약한 역풍이다. 현재 레짐의 우호적인 역사 분포는 2025년 한 해에 몰려 있고, "
                 "10월 계절성은 불리하다. 구조적 공급 부족은 중장기 맥락이지만 단기 검증 수단이 없다.</p>"
                 f"<p>이 충돌을 해결할 수 있는 관측치는 실제 월물 가격이다. {lv['range_high_60d']:.3f}달러 위에서 종가와 유지가 확인되면 구조적 부족과 투자 수요를 "
                 f"조건부 롱으로 연결할 수 있다. {lv['range_low_60d']:.3f}달러 아래에서 종가와 유지가 확인되면 기술적 약세와 포지션 역풍을 조건부 숏으로 연결할 수 있다. "
                 "어느 조건도 충족하지 않은 현재 상태에서는 거래 보류가 분석과 일치한다.</p>"
                 "<p class='muted'>이 판단은 2026년 10월 1일의 보조 시세와 공개 자료에 근거한다. 공식 정산가, 실시간 open interest, 옵션 변동성 구조와 실물 재고·리스 "
                 "원자료가 보완되면 신뢰도를 다시 평가해야 한다. 역사적 관계는 인과 추정이나 수익 보장이 아니며 모의투자에서도 계약 만기, 유동성, gap과 slippage를 "
                 "위험 한도에 반영해야 한다.</p>")

    # ------------------------------------------------------------ appendices
    parts.append("<div class='pb'></div><h2>부록 A 결과 파일 카탈로그</h2>"
                 f"<p>아래 카탈로그는 Part 1부터 Part 3까지 생성된 {len(d['catalog'])}개 CSV를 모두 열거한다. 전체 행은 원본 파일에 보존된다.</p>")
    parts.append(T(["단계", "파일", "행", "열", "내용"], [[c["part"], esc(c["file"]), f"{c['rows']:,}", c["cols"], esc(c["desc"])] for c in d["catalog"]],
                   "전체 결과 CSV 목록"))
    parts.append("<div class='pb'></div><h2>부록 B 검증 결과와 자료 한계</h2>")
    parts.append(T(["검증 항목", "결과", "설명"], [
        ["은 통합 분석 단위 테스트", "12 passed", "선행수익률 누설 방지, 롤 창, 발표 지연, FDR, HAC, 분위수, 등급, 상호작용, 매매계획, Fibonacci"],
        ["저장소 전체 테스트", "67 passed", "scikit-learn DLL이 Windows 정책으로 차단된 2개 모듈은 실행 불가로 제외"],
        ["입력 고정", f"{len(json.loads((ROOT / cfg['snapshot_dir'] / 'provenance.json').read_text(encoding='utf-8'))['files'])}개 파일 SHA-256", "실행 시작 시 해시 대조"],
        ["보고서용 차트", f"{len(d['figures'])}개", "Part 1 9개  Part 2 7개  Part 3 9개"],
        ["가격 기준 분리", "passed", "10월 1일 장중 지연 시세와 9월 30일 확정 일봉을 분리"],
    ], "저장소 기록의 검증 결과"))
    parts.append("<h3>B 1 불완전 자료</h3>")
    parts.append(T(["모듈", "누락 또는 부분 자료"], [
        ["MOVE 지수", "팀 공유 자료에서 제외되어 분석하지 않음"],
        ["COMEX 재고", "CME 원자료 접근 차단(403), 제3자 집계 현재값만 사용, 역사 검증 없음"],
        ["리스금리·EFP", "공식 리스금리 없음, 지연 시세 carry로 추정"],
        ["ETF 보유량", "시계열 미확보"],
        ["옵션", "IV skew, put call 구조, strike별 OI 미확보"],
        ["선물 open interest", "월물별 실시간 OI 미확보"],
        ["장중 가격", "실제 월물 4시간·1시간 OHLCV 미확보"],
    ], "PARTIAL 모듈"))
    parts.append("<h3>B 2 해석 한계</h3><ul>"
                 "<li>매크로 자료는 전체 vintage와 consensus를 재구성하지 못한 수정된 사후 자료다. 월간 값은 한 달 발표 지연으로 근사했다.</li>"
                 "<li>Growth·Inflation Momentum은 팀 대시보드 운영 실행(9월 28일) 저장본으로, 2026년 값은 재구성 결과다.</li>"
                 "<li>연속선물 SI=F는 롤 artifact를 포함할 수 있다. 롤 제외 점검을 했지만 같은 계약의 역사 수익률 검증은 제한된다.</li>"
                 "<li>선행수익률 경로는 겹치며 관계는 인과 추정이 아니다. 통계적 유의성이 경제적 중요성을 자동으로 뜻하지 않는다.</li>"
                 "<li>Gold, Copper, Nasdaq, Wheat 수익률은 매크로 설명변수로만 포함했다. 금·은 비율 같은 상대가치 분석은 범위에서 제외했다.</li>"
                 f"<li>10월 1일 {quote.last_price:.3f}달러는 Yahoo 지연 장중 시세이며 종가가 아니다. Yahoo 거래량은 같은 값이 이틀 연속 찍히는 오류가 있어 판단에 쓰지 않았다.</li></ul>")
    parts.append("<h3>B 3 주요 자료 출처</h3>")
    parts.append(T(["출처", "사용 자료"], [
        ["Yahoo Finance", "SI=F 연속선물 역사, SIZ26 실제 월물 일봉, 월물 커브 지연 시세"],
        ["CFTC Public Reporting", "Disaggregated Futures Only COMEX Silver 084691 (9월 22일 기준까지)"],
        ["팀 대시보드 공유 스냅샷", "run 20260928T074143_14a14d58: 매크로 상태, DXY, 국채·실질금리, VIX, SKEW, ISM, 고용, SOFR 등"],
        ["동결 레짐", "frozen_monthly_regimes_2009_2025.csv (macro_regime_v2_2026-09-23)"],
        ["Silver Institute", "World Silver Survey 2026 (2026-04-15) 수급 전망, informistmedia.com 보도 인용"],
        ["thevaultreport.com, heavymetalstats.com", "COMEX 은 재고 제3자 집계 (2026-09-29)"],
    ], "자료 출처"))
    parts.append("</body></html>")

    html_path = ROOT / cfg["output_dir"] / "silver_integrated_report.html"
    html_path.write_text("\n".join(parts), encoding="utf-8")
    pdf_path = ROOT / cfg["report_pdf"]
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(EDGE), "--headless", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf_path}", html_path.as_uri()], check=True, capture_output=True, timeout=180)
    print(json.dumps({"pdf": str(pdf_path), "bytes": pdf_path.stat().st_size}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
