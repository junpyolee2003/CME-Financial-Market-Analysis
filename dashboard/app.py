"""CME local market monitor. No network requests run in this UI process."""
from pathlib import Path
import sys
from datetime import datetime, date, timedelta
import html

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.dashboard.common import load_config, read_json, read_table, save_json
from src.dashboard.metrics import load_bundle, overview, yield_curve, snapshot
from src.dashboard.charts import label, style, line_chart, regime_chart, add_regime_bands
from src.dashboard.jobs import job_state, start_refresh, record_regime

st.set_page_config(page_title="CME 시장 대시보드", page_icon="◈", layout="wide", initial_sidebar_state="expanded")
config = load_config()
cache = config["cache_root"]
viewer = config.get("mode") == "viewer"

st.markdown("""<style>
.block-container {padding-top: 1.8rem; padding-bottom: 2rem; max-width: 1680px;}
[data-testid='stSidebar'] {border-right: 1px solid #233044;}
[data-testid='stMetric'] {background:#101B28; border:1px solid #26354A; border-radius:8px; padding:16px 20px;}
[data-testid='stMetricLabel'] {color:#94A7BC; font-size:.82rem;}
[data-testid='stMetricValue'] {font-size:1.65rem; font-variant-numeric:tabular-nums;}
h1 {font-size:2rem !important; letter-spacing:-.045em;}
h2 {font-size:1.35rem !important;}
h3 {font-size:1.12rem !important;}
.eyebrow {font-size:11px; letter-spacing:.2em; color:#5FBFFF; font-weight:700; margin-bottom:5px;}
.muted {color:#8193A9; font-size:13px;}
.regimebox {border:1px solid #32445B; border-left:3px solid #EE7186; border-radius:7px; padding:15px 20px; background:#101B28; margin:14px 0 20px;}
.regimebox strong {font-size:20px;}
.chip {display:inline-block; padding:3px 8px; border:1px solid #34465D; border-radius:5px; font-size:12px; margin-left:10px; color:#ADBED1;}
button {font-weight:500 !important;}
[data-testid='stDataFrame'] {border:1px solid #233044; border-radius:8px;}
</style>""", unsafe_allow_html=True)

STATUS = {"ok":"정상", "stale":"지연", "failed":"갱신 실패", "missing":"자료 없음",
    "not_refreshed":"갱신 확인 전", "component_issue":"구성 지표 확인", "manual_update_required":"수동 갱신 필요"}


def fmt(value, digits=2):
    return "—" if value is None or pd.isna(value) else f"{value:,.{digits}f}"


@st.cache_data(show_spinner=False)
def cached_bundle(run_id, raw):
    return load_bundle(config, run_id, raw_ratios=raw)


def display_time(value):
    return pd.Timestamp(value).tz_convert('Asia/Seoul').strftime('%Y-%m-%d %H:%M KST') if value else '아직 없음'


def latest_regime(as_of):
    pointer = read_json(cache / "last_regime.json", {})
    if pointer:
        run_dir = cache / "runs" / pointer["run_id"]
        history = read_table(run_dir / "regime/history")
        summary_path = (run_dir / "regime/records" / pointer["record_id"] / "summary.json") if pointer.get("record_id") else (run_dir / "regime/summary.json")
        summary = read_json(summary_path, {})
    else:
        run_dir = cache / "baseline"
        history = read_table(run_dir / "regime")
        summary = read_json(run_dir / "verification.json", {})
    if history.empty:
        return history, summary, run_dir
    history = history.rename(columns={history.columns[0]: "date"})
    history["date"] = pd.to_datetime(history.date)
    return history.loc[history.date <= pd.Timestamp(as_of)].reset_index(drop=True), summary, run_dir


def render_regime_card(as_of):
    history, summary, _ = latest_regime(as_of)
    if history.empty:
        st.info("선택일 이전 레짐 산출 자료가 없습니다.")
        return
    row = history.iloc[-1]
    tag = "운영 기록" if summary.get("status") == "ok" else "검증된 동결 기준선"
    if str(row.date.date()) != str(summary.get("effective_date", summary.get("snapshot"))):
        tag = "월별 재구성"
    st.markdown(f"""<div class="regimebox"><div class="eyebrow">MACRO REGIME · {row.date:%Y-%m-%d}</div>
    <strong>{html.escape(label(row.Final_Regime))}</strong><span class="chip">{tag}</span>
    <div class="muted" style="margin-top:8px">통계: {html.escape(label(row.KMeans_Macro_Regime))}　 ·　경제: {html.escape(label(row.Economic_Engine_Regime))}
   　·　{html.escape(label(row.Risk_Overlay))}　·　신뢰도 점수 {row.Final_Confidence:.3f} (확률 아님)</div></div>""", unsafe_allow_html=True)
    latest = read_json(cache / "latest.json", {})
    current = read_json(cache / "runs" / latest.get("run_id", "none") / "manifest.json", {})
    if current.get("regime", {}).get("status") == "blocked":
        st.warning("새 레짐 산출이 차단되었습니다. 위에는 이전에 검증된 결과를 표시합니다. " + current["regime"].get("message", ""))
    elif current.get("regime", {}).get("status") == "ready":
        st.info("새 데이터의 레짐 후보는 계산됐지만 아직 운영 기록으로 등록되지 않았습니다. 위에는 마지막으로 기록한 레짐을 표시합니다.")


@st.dialog("지표 자세히", width="large")
def detail(key, series, definitions, statuses, metrics, as_of):
    item, metric = definitions[key], metrics[key]
    st.subheader(item["name"])
    description = item.get("description")
    if not description:
        if "maturity" in item:
            description = f"미국채 {item['maturity']:g}년 고정만기 수익률. 채권 가격과 반대로 움직이며 실제 특정 채권의 쿠폰금리와는 다릅니다."
        elif item.get("symbol", "").endswith("=F"):
            description = "Yahoo 연속선물의 일봉 종가입니다. 롤오버 보정이 불명확하며 특정 인도월 정산가·투자가능 수익률과 다를 수 있습니다."
        else:
            description = f"{item['name']}의 원천 관측값입니다. 수정치가 반영될 수 있으므로 발표 당시 값과 구분합니다."
    st.write(description)
    meta = read_json(cache / "metadata" / f"{key}.json", {})
    if meta.get("title"):
        st.caption(f"원천 명칭: {meta['title']} · {meta.get('units','')} · {meta.get('seasonal_adjustment','')}")
    st.caption(f"빈도 {item.get('frequency','D')} · 관측일 {metric['date']} · 수집 {statuses[key].get('collected_at','없음')} · {STATUS.get(metric['status'], metric['status'])}")
    if metric["message"]:
        st.caption(metric["message"])
    for component in ([item["numerator"], item["denominator"]] if "numerator" in item else [key]):
        source_url = statuses[component].get("source_url") or definitions[component].get("source_url")
        if source_url:
            st.markdown(f"[{definitions[component]['name']} 원천 페이지]({source_url})")
    cols = st.columns(3)
    cols[0].metric("현재값 · " + item["unit"], fmt(metric["value"], 4 if "numerator" in item else 2))
    cols[1].metric("1년 원값 백분위", fmt(metric["percentile"], 1))
    cols[2].metric("스트레스 방향 백분위", fmt(metric["stress_percentile"], 1))
    if pd.isna(metric["percentile"]):
        st.caption(f"백분위 미표시: 일별 최근 1년 관측이 최소 {config['percentile_min_daily_observations']}개여야 합니다. 현재 {metric['percentile_n']}개.")
    elif not item.get("stress"):
        st.caption("스트레스 방향은 정의하지 않았습니다. 상승·하락을 일률적으로 위험 신호로 색칠하지 않습니다.")
    frame = series[key].copy()
    frame = frame.loc[frame.date <= pd.Timestamp(as_of)]
    period = st.radio("차트 기간", ["1개월","3개월","1년","5년","전체","직접 선택"], index=2, horizontal=True, key="detail_period")
    if not frame.empty:
        end = pd.Timestamp(as_of)
        starts = {"1개월": end-pd.DateOffset(months=1), "3개월":end-pd.DateOffset(months=3), "1년":end-pd.DateOffset(years=1), "5년":end-pd.DateOffset(years=5), "전체":frame.date.min()}
        if period == "직접 선택":
            selected = st.date_input("조회 기간", value=(max(frame.date.min().date(), as_of-timedelta(days=365)),as_of), min_value=frame.date.min().date(), max_value=as_of, key="detail_dates")
            if len(selected) != 2:
                st.info("시작일과 종료일을 선택해 주세요.")
                return
            start, end = map(pd.Timestamp, selected)
        else:
            start = starts[period]
        frame = frame.loc[frame.date.between(start,end)]
    raw_close = st.checkbox("배당 조정 전 종가 보기", value=False, disabled="raw_close" not in frame, key="raw_close")
    if raw_close and "raw_close" in frame:
        frame["value"] = frame.raw_close
    compare = st.selectbox("함께 비교 · 공통 관측일 100 기준", ["선택 안 함"]+[k for k in definitions if k!=key], format_func=lambda k: definitions[k]["name"] if k in definitions else k)
    chart = line_chart(frame, item["name"], item["unit"])
    if compare != "선택 안 함" and not frame.empty:
        other = series[compare].set_index("date").value.rename(definitions[compare]["name"])
        common = pd.concat([frame.set_index("date").value.rename(item["name"]),other],axis=1,join="inner").dropna()
        if not common.empty and (common.iloc[0] != 0).all():
            rebased = common / common.iloc[0] * 100
            chart = go.Figure([go.Scatter(x=rebased.index,y=rebased[c],name=c,mode="lines") for c in rebased])
            style(chart,ytitle="첫 공통 관측일 = 100")
        else:
            st.warning("공통 관측일이 없거나 기준값이 0이어서 100 기준 비교가 불가능합니다.")
    if st.checkbox("레짐 구간 겹쳐 보기", value=False):
        history, _, _ = latest_regime(as_of)
        add_regime_bands(chart,history)
        st.caption("배경색은 레짐 관측일 이후 구간입니다. 2026 월별 이력은 재구성이며 실시간 예측 성과가 아닙니다.")
    if key == "VIX_TERM":
        chart.add_hline(y=1,line_dash="dot",line_color="#93A5BE")
    st.plotly_chart(chart, width="stretch", config={"displaylogo":False})
    if "numerator" in item:
        st.caption(f"계산: {item['numerator']} ÷ {item['denominator']} · 같은 날짜만 내부 결합 · 결측 보간 없음. ETF 비율 기본값은 배당·분할 조정가격.")
    st.caption(f"일간 비교 기준 {metric['daily_base']} · 주간 비교 기준 {metric['weekly_base']} · 주간 상대 변화 {fmt(metric['weekly_pct'])}%")
    with st.expander("계산 기준·해석 한계"):
        st.write("일간은 직전 유효 관측, 주간은 관측일 7일 전 이하의 최근 값과 비교합니다. 비교일 차이가 허용 범위를 벗어나면 표시하지 않습니다. 금리·스프레드 변화는 bp(1%p=100bp)입니다. 백분위는 최근 1년의 중간순위로 계산하며 추세 예측이 아닙니다.")
        st.write("이 차트는 현재 저장된 원천 빈티지의 관측일 기준 이력입니다. 과거 날짜 선택만으로 당시 정보집합이 복원되지는 않습니다. 레짐 운영 산출은 별도의 ALFRED 시점 필터를 사용합니다.")
    with st.expander("시계열 표 · 다운로드"):
        st.dataframe(frame, hide_index=True, width="stretch")
        st.download_button("CSV 다운로드",frame.to_csv(index=False).encode("utf-8-sig"),file_name=f"{key}_{as_of}.csv",mime="text/csv")


def regime_page(as_of):
    st.subheader("레짐의 시간 변화")
    choice = st.radio("이력 종류", ["2026 이후 통합 레짐 · 재구성", "2009–2025 통계 레짐 · 학습 표본", "실제 운영 기록"], horizontal=True)
    history, summary, run_dir = latest_regime(as_of)
    if choice.startswith("2009"):
        history = pd.read_csv(ROOT / "analysis/snapshots/frozen_monthly_regimes_2009_2025.csv")
        history["date"] = pd.to_datetime(history.date)
        history = history.loc[history.date <= pd.Timestamp(as_of)]
        columns=["regime"]
        st.info("학습 표본에 부여한 통계 군집입니다. 당시 실시간 판별 기록이나 통합 경제 엔진 결과와 구분합니다.")
    elif choice == "실제 운영 기록":
        records=[]
        record_paths = list((cache / "runs").glob("*/regime/summary.json")) + list((cache / "runs").glob("*/regime/records/*/summary.json"))
        for path in sorted(record_paths):
            item=read_json(path,{})
            if item.get("status") == "ok" and pd.Timestamp(item["recorded_at"]).date() <= as_of:
                records.append({"date":pd.Timestamp(item["effective_date"]),"기록시각":item["recorded_at"],"유형":item["kind"],"run_id":item["run_id"],**item["latest"]})
        history=pd.DataFrame(records)
        columns=["Final_Regime","KMeans_Macro_Regime","Economic_Engine_Regime"]
        st.caption("실제로 계산을 마친 시각과 기준일을 함께 보존합니다. 같은 날짜의 재실행도 이전 기록을 덮어쓰지 않습니다.")
    else:
        columns=["Final_Regime","KMeans_Macro_Regime","Economic_Engine_Regime"]
        st.caption("2009–2025에 고정한 모델을 적용한 월별 재구성입니다. 동결 구간은 과거 최신값·발표일 결합이며 완전한 실시간 빈티지 백테스트가 아닙니다. 동결일 이후 운영 값은 ALFRED 시점별 빈티지를 사용합니다.")
    if history.empty:
        st.info("선택일 이전 자료가 없습니다.")
        return
    st.plotly_chart(regime_chart(history.reset_index(drop=True),columns),width="stretch",config={"displaylogo":False})
    st.caption("색상: 회복=초록 · 과열=금색 · 고물가 둔화=분홍 · 디스인플레이션 둔화=파랑 · 엔진 불일치=보라")
    selection=st.selectbox("기준일 상세",history.date.dt.strftime("%Y-%m-%d").unique(),index=len(history.date.dt.strftime("%Y-%m-%d").unique())-1)
    selected=history.loc[history.date == pd.Timestamp(selection)].tail(1)
    st.dataframe(selected,hide_index=True,width="stretch")
    if choice.startswith("2026"):
        macro=read_table(run_dir / ("regime/macro" if summary.get("status")=="ok" else "macro"))
        if not macro.empty:
            macro=macro.rename(columns={macro.columns[0]:"date"})
            macro["date"]=pd.to_datetime(macro.date)
            macro=macro.loc[(macro.date.dt.year>=2026)&(macro.date<=pd.Timestamp(as_of))]
            fig=go.Figure()
            for c in ("Growth_State","Inflation_State","Financial_Tightness_State"):
                if c in macro:
                    fig.add_trace(go.Scatter(x=macro.date,y=macro[c],name={"Growth_State":"성장","Inflation_State":"물가","Financial_Tightness_State":"금융 긴축"}[c],mode="lines+markers"))
            st.plotly_chart(style(fig,ytitle="고정 학습 표준화 점수"),width="stretch")
        score_cols=[c for c in history if c.endswith("_Score") or c.endswith("_Confidence")]
        if score_cols:
            chosen=st.multiselect("점수 추이",score_cols,default=[c for c in ["Final_Confidence","Stagflation_Score","Reflation_Score"] if c in score_cols])
            fig=go.Figure([go.Scatter(x=history.date,y=history[c],name=c,mode="lines+markers") for c in chosen])
            st.plotly_chart(style(fig,ytitle="점수 · 확률 아님"),width="stretch")
        with st.expander("선택일에 사용한 입력·관측일·발표일"):
            audit=read_table(run_dir / "regime/input_audit") if summary.get("status")=="ok" else pd.DataFrame()
            if not audit.empty and pd.Timestamp(selection) in pd.to_datetime(audit.as_of).values:
                audit=audit.loc[pd.to_datetime(audit.as_of)==pd.Timestamp(selection)]
            else:
                if viewer:
                    audit=pd.DataFrame()
                    st.caption("이 날짜의 원천 입력 감사는 공유 패키지에 없습니다. MOVE 입력값은 모든 날짜에서 제외했습니다.")
                else:
                    audit=read_table(cache / "baseline/input_audit")
                    if not audit.empty:
                        audit=audit.loc[(pd.to_datetime(audit.Available_Date_Final)<=pd.Timestamp(selection)) & audit.Value.notna()]
                        audit=audit.sort_values(["Series","Available_Date_Final","Reference_Date"]).groupby("Series").tail(1)
            st.dataframe(audit,hide_index=True,width="stretch")
    st.download_button("레짐 이력 CSV",history.to_csv(index=False).encode("utf-8-sig"),file_name="regime_history.csv")


def health_page(run_id, statuses, definitions):
    st.subheader("데이터 상태와 갱신 기록")
    st.caption("지표별 실패는 다른 수집을 중단하지 않습니다. 모델 필수 입력 하나라도 실패·지연이면 새 레짐을 게시하지 않습니다.")
    state=job_state(config)
    if state.get("message"):
        st.info(state["message"])
    if run_id:
        run_dir=cache / "runs" / run_id
        status=read_table(run_dir / "status")
        st.dataframe(status,hide_index=True,width="stretch")
        bad=status.loc[status.status!='ok']
        if not bad.empty:
            st.warning("조치 필요: " + ", ".join(bad.series_id))
        with st.expander("ALFRED 빈티지·발표일 갱신"):
            st.dataframe(read_table(run_dir / "vintage_status"),hide_index=True,width="stretch")
            cal=read_table(run_dir / "release_calendar")
            if not cal.empty:
                st.dataframe(cal.sort_values("first_release_date").tail(100),hide_index=True,width="stretch")
        st.caption("현재 실행 폴더: " + str(run_dir))
    if viewer:
        st.markdown("**새 데이터 받기**")
        st.write("팀 GitHub Release에서 최신 ZIP을 받아 가져오면 됩니다. 이 화면은 API 키 없이 저장된 스냅숏을 열람합니다.")
        st.code(r".\\.venv\\Scripts\\python.exe scripts/share_dashboard.py import <ZIP>",language="powershell")
    else:
        st.markdown("**ISM 수동 갱신**")
        st.write("원본 엑셀은 읽기 전용입니다. 새 월간 값은 data/manual/pmi_manual_updates.csv에 Date, ISM_Manufacturing_PMI, ISM_Services_PMI 열로 추가한 후 갱신합니다. 값은 0–100 범위로 검증합니다.")
        st.code("Date,ISM_Manufacturing_PMI,ISM_Services_PMI\nYYYY-MM-01,,",language="csv")
        st.caption("발표 예정 기준월은 설정의 미국 영업일 규칙으로 점검하며 공식 ISM 발표일을 보증하는 달력은 아닙니다.")
    with st.expander("실행 이력"):
        rows=[]
        for path in sorted((cache/"runs").glob("*/manifest.json"),reverse=True):
            m=read_json(path)
            rows.append({"run_id":m["run_id"],"기준일":m["as_of"],"수집 시각":m["collected_at"],"초":m["elapsed_seconds"],
                         "레짐":{"ready":"기록 대기","blocked":"산출 차단","ok":"기록됨"}.get(m["regime"]["status"],m["regime"]["status"])})
        st.dataframe(pd.DataFrame(rows),hide_index=True,width="stretch")
    with st.expander("로컬 서버 종료"):
        st.caption("브라우저 탭을 닫아도 서버는 유지됩니다. 종료 후 바탕화면 바로가기로 다시 열 수 있습니다.")
        if st.button("대시보드 서버 종료"):
            from src.dashboard.launcher import request_stop
            request_stop(config)
            st.success("이 대시보드 서버를 종료합니다.")


with st.sidebar:
    st.markdown('<div class="eyebrow">CME · KYUNG HEE</div>',unsafe_allow_html=True)
    st.title("시장 모니터")
    st.caption("매크로와 시장을 한 화면에")
    view=st.radio("화면",["종합","금리·커브","환율","신용·시장 내부","변동성","시장 가격","매크로","레짐","데이터 상태"],label_visibility="collapsed")
    st.divider()
    as_of=st.date_input("조회 기준일",value=date.today(),max_value=date.today(),min_value=date(1950,1,1))
    st.caption("시장 가격은 완료 일봉 기준\n미국 당일 봉은 제외")
    raw_ratios=st.toggle("ETF 비율: 조정 전 종가",value=False)
    full=st.checkbox("전체 이력 갱신",value=False,disabled=viewer)
    state=job_state(config)
    if st.button("데이터 갱신",type="primary",width="stretch",disabled=viewer or state.get("state") in {"queued","running"}):
        start_refresh(config,as_of,full=full)
        st.rerun()
    if not viewer:
        latest_pointer=read_json(cache/"latest.json",{})
        latest_run=cache/"runs"/latest_pointer.get("run_id","none")
        pending=read_json(latest_run/"manifest.json",{})
        ready=(pending.get("regime",{}).get("status")=="ready"
               and bool(pending.get("sources")) and bool(pending.get("vintages"))
               and all(key=="ok" or count==0
                       for counts in (pending["sources"],pending["vintages"])
                       for key,count in counts.items()))
        existing={read_json(path,{}).get("kind") for path in (latest_run/"regime/records").glob("*/summary.json")}
        st.caption(f"기록 대상: 수집 기준 {pending.get('as_of','없음')} · 레짐 기준 {pending.get('regime',{}).get('effective_date','없음')}"
                   if ready else "기록 대기 자료 없음 · 먼저 정상적으로 데이터를 갱신하세요.")
        for label_text, record_kind in (("이벤트·임시 기록", "provisional"), ("주간 공식 기록", "weekly")):
            if st.button(label_text, width="stretch",
                         disabled=not ready or state.get("state") in {"queued","running"} or record_kind in existing):
                try:
                    record_regime(config, record_kind)
                except (ValueError, RuntimeError, PermissionError) as exc:
                    st.error(str(exc))
                else:
                    st.rerun()
        if existing:
            labels={"provisional":"이벤트·임시","weekly":"주간 공식"}
            st.success("이번 갱신 기록 완료: " + ", ".join(labels[k] for k in ("provisional","weekly") if k in existing))
        st.caption("데이터 갱신은 기록을 만들지 않습니다. 두 기록 버튼은 마지막 정상 갱신 결과를 별도로 저장합니다.")
    else:
        st.caption("팀원 열람 전용 · MOVE 제외 · API 갱신 비활성")


@st.fragment(run_every="3s")
def progress_widget():
    state=job_state(config)
    if state.get("state") in {"queued","running"}:
        st.info("갱신 중 · " + state.get("message",""))
        st.session_state["was_refreshing"]=True
    elif st.session_state.pop("was_refreshing",False):
        st.rerun()
progress_widget()

pointer=read_json(cache / "latest.json",{})
run_id=pointer.get("run_id")
series,definitions,statuses=cached_bundle(run_id,raw_ratios)
table,metrics=overview(config,series,definitions,statuses,as_of)

st.markdown('<div class="eyebrow">MARKET INTELLIGENCE / LOCAL</div>',unsafe_allow_html=True)
st.title("매크로 & 시장 대시보드" if view=="종합" else view)
manifest=read_json(cache/"runs"/(run_id or "none")/"manifest.json",{})
st.caption(f"조회 기준 {as_of}  ·  마지막 수집 {display_time(manifest.get('collected_at'))}  ·  일봉·공식 발표 자료")
if viewer:
    shared=read_json(cache/"sharing_manifest.json",{})
    st.info(f"팀원용 공유 스냅숏 · 수집 기준 {shared.get('as_of','없음')} · MOVE/EODHD 원천 제외 · 새 자료는 Release ZIP을 가져와 갱신")
    st.caption(shared.get("regime_note",""))


if view=="레짐":
    render_regime_card(as_of)
    regime_page(as_of)
elif view=="데이터 상태":
    health_page(run_id,statuses,definitions)
else:
    if view=="종합":
        render_regime_card(as_of)
        cols=st.columns(3)
        for col,key in zip(cols,["DGS10","HY_OAS","DXY"]):
            metric=metrics[key]
            col.metric(definitions[key]["name"],f"{fmt(metric['value'])} {definitions[key]['unit']}",
                f"주간 {metric['weekly']:+.2f} {'bp' if definitions[key]['change']=='bp' else '%'}" if pd.notna(metric['weekly']) else None,delta_color="off")
        st.write("")
    preferences=read_json(cache/"preferences.json",{"favorites":config["default_indicators"]})
    if view=="종합":
        scope=st.radio("표시할 지표",["핵심 6개","즐겨찾기","전체"],horizontal=True,label_visibility="collapsed")
        keys=config["default_indicators"] if scope=="핵심 6개" else preferences["favorites"] if scope=="즐겨찾기" else list(definitions)
    else:
        keys=[k for k,v in definitions.items() if v["group"]==view]
    search=st.text_input("지표 검색",placeholder="지표명 또는 코드 검색",label_visibility="collapsed")
    keys=[k for k in keys if search.lower() in (definitions[k]["name"]+" "+k).lower()]
    display=table.set_index("id").reindex(keys).reset_index()
    display["상태"]=display["상태"].map(lambda s:STATUS.get(s,s))
    st.caption("행을 클릭하면 설명과 시계열을 볼 수 있습니다. 변화 색상은 매매 권고를 뜻하지 않습니다.")
    columns=["지표","현재값","단위","일간 변화","주간 변화","변화 단위","1년 백분위","1년 추이","기준일","상태","출처"]
    event=st.dataframe(display[columns],hide_index=True,width="stretch",row_height=52,height=min(620,55+52*len(display)),
        on_select="rerun",selection_mode="single-row",key=f"indicators_{view}_{search}_{','.join(keys)}",
        column_config={"지표":st.column_config.TextColumn(width="large"),
            "현재값":st.column_config.NumberColumn(format="%.4f"),
            "일간 변화":st.column_config.NumberColumn(format="%+.4f"),
            "주간 변화":st.column_config.NumberColumn(format="%+.4f"),
            "1년 백분위":st.column_config.NumberColumn(format="%.1f"),
            "1년 추이":st.column_config.LineChartColumn(width="medium")})
    if event.selection.rows:
        detail(display.iloc[event.selection.rows[0]]["id"],series,definitions,statuses,metrics,as_of)
    c1,c2=st.columns([4,1])
    chosen=c1.selectbox("상세 지표 선택",list(definitions),format_func=lambda k:definitions[k]["name"],label_visibility="collapsed")
    if c2.button("설명·차트 열기",width="stretch"):
        detail(chosen,series,definitions,statuses,metrics,as_of)
    with st.expander("즐겨찾기 편집"):
        favorites=st.multiselect("즐겨찾기",list(definitions),default=preferences["favorites"],format_func=lambda k:definitions[k]["name"])
        if st.button("즐겨찾기 저장"):
            save_json({"favorites":favorites},cache/"preferences.json")
            st.rerun()
    if view=="금리·커브":
        st.subheader("미국채 수익률곡선")
        curve=yield_curve(series,definitions,as_of)
        if not curve.empty:
            fig=go.Figure()
            for period,g in curve.groupby("기간",sort=False):
                fig.add_trace(go.Scatter(x=g['만기(년)'],y=g['금리(%)'],mode='lines+markers',name=f"{period} · {g.date.iloc[0]:%Y-%m-%d}"))
            fig.update_xaxes(type="category",title="만기 (년)")
            st.plotly_chart(style(fig,ytitle="수익률 (%)"),width="stretch")
            st.caption("각 곡선의 모든 만기는 같은 관측일입니다. 공통 날짜가 없으면 곡선을 표시하지 않습니다.")
        else:
            st.info("선택일 주변에 모든 만기가 존재하는 공통 관측일이 없습니다.")

st.divider()
st.caption("CME Market Monitor · 로컬 저장 데이터 · 관측일 ≠ 발표일 ≠ 수집일 · 신뢰도 점수는 확률이 아닙니다.")
