"use client";
import { useEffect, useState } from "react";
import { api, API_BASE_URL } from "@/lib/api";
import { ASSET_FALLBACKS } from "@/config/navigation";
import { ASSET_SECTIONS, ko, pct, num } from "@/lib/presentation";
import { InteractiveChart, type ChartBar } from "./interactive-chart";
import { Badge, Evidence } from "./evidence";
import { ResearchTools } from "./research-tools";
export function ForecastTable({ forecast }: { forecast: any }) {
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            {[
              "기간",
              "모델 / 범위",
              "구성요소",
              "기대 수익률",
              "방향 확률",
              "수익 > 0",
              "p05",
              "p10",
              "p25",
              "중앙값",
              "p75",
              "p90",
              "p95",
              "표본외 개선",
              "구간 포괄률 50/80/90",
              "대상 월 / 거래세션",
            ].map((x) => (
              <th key={x}>{x}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {["5D", "10D", "20D", "ME0", "ME1", "ME2", "ME3"].map((t) => {
            const f = forecast.selected_component_by_target[t];
            return (
              <tr key={t}>
                <th>
                  {t}
                  {t === "20D" && <small>월간 근사 · 실제 월말 아님</small>}
                </th>
                <td>
                  {f.model_family}
                  <small>{f.variant}</small>
                </td>
                <td>
                  <Badge value={f.component_type} />
                </td>
                <td>{pct(f.expected_return)}</td>
                <td>
                  {pct(f.direction_probability)}
                  <small>{f.direction_probability_source}</small>
                </td>
                <td>{pct(f.probability_return_gt_0)}</td>
                {["p05_return", "p10_return", "p25_return"].map((k) => (
                  <td key={k}>{pct(f.return_quantiles[k])}</td>
                ))}
                <td>{pct(f.median_return)}</td>
                {["p75_return", "p90_return", "p95_return"].map((k) => (
                  <td key={k}>{pct(f.return_quantiles[k])}</td>
                ))}
                <td>{num(f.oos_benchmark_improvement)}</td>
                <td>
                  {[50, 80, 90]
                    .map((n) => pct(f.calibration_diagnostics[`coverage_${n}`]))
                    .join(" / ")}
                </td>
                <td>
                  {f.target_period ?? "—"}
                  <small>{f.target_session ?? "정확한 거래세션 미확인"}</small>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p>
        경험적 표본외 잔차 분포 · 정규분포 가정 없음 · 모델 선택 이후 보정 진단
        · 실제 선물 기준가격 부재로 기대가격 미제공
      </p>
    </div>
  );
}
export function ForecastRange({
  forecast,
  strategy,
}: {
  forecast: any;
  strategy: any;
}) {
  return (
    <section>
      <h3>수익률 공간 전망 · 전략 구간</h3>
      <p>
        0%를 기준으로 한 동결 분포입니다. 현재 계약 가격 차트에 투영하지
        않습니다.
      </p>
      {Object.entries(forecast.selected_component_by_target).map(
        ([h, f]: [string, any]) => {
          const q = f.return_quantiles,
            lo = q.p05_return,
            hi = q.p95_return;
          const x = (v: number) => 30 + (540 * (v - lo)) / (hi - lo);
          const risk = strategy?.return_risk_levels?.[h];
          return (
            <div key={h}>
              <b>{h}</b>
              <svg
                viewBox="0 0 600 65"
                role="img"
                aria-label={`${h} 수익률 예측 구간`}
              >
                <line
                  x1="30"
                  x2="570"
                  y1="24"
                  y2="24"
                  stroke="#7478ff"
                  strokeWidth="8"
                />
                <line
                  x1={x(q.p25_return)}
                  x2={x(q.p75_return)}
                  y1="24"
                  y2="24"
                  stroke="#925cff"
                  strokeWidth="14"
                />
                {[
                  [f.median_return, "중앙", "#f5f5ff"],
                  [risk?.return_space_stop, "손절", "#ff6b7a"],
                  [risk?.base_target_return, "목표", "#3ee58a"],
                ].map(
                  ([v, label, color]) =>
                    typeof v === "number" && (
                      <g key={String(label)}>
                        <line
                          x1={x(v)}
                          x2={x(v)}
                          y1="10"
                          y2="35"
                          stroke={String(color)}
                          strokeWidth="2"
                        />
                        <text
                          x={x(v)}
                          y="52"
                          fill={String(color)}
                          fontSize="11"
                          textAnchor="middle"
                        >
                          {label} {pct(v)}
                        </text>
                      </g>
                    ),
                )}
                <text x="30" y="64" fill="#a5a7c7" fontSize="10">
                  p05 {pct(lo)}
                </text>
                <text
                  x="570"
                  y="64"
                  fill="#a5a7c7"
                  textAnchor="end"
                  fontSize="10"
                >
                  p95 {pct(hi)}
                </text>
              </svg>
            </div>
          );
        },
      )}
    </section>
  );
}
export function StrategyView({ strategy: s }: { strategy: any }) {
  return (
    <>
      <div className="metric-cards">
        {[
          ["연구 편향", s.research_bias],
          ["단기 5D", s.tactical_signal_5D],
          ["단기 10D", s.tactical_signal_10D],
          ["중기 확인", s.swing_confirmation],
          ["실행 상태", s.execution_status],
          ["거래 행동", s.trade_action],
        ].map(([k, v]) => (
          <div key={k}>
            <small>{k}</small>
            <strong>{ko(v)}</strong>
          </div>
        ))}
      </div>
      <p className="warning">
        연구 편향은 실행 가능한 거래 지시가 아닙니다.{" "}
        {s.blocker_reasons.map(ko).join(" · ")}
      </p>
      <p>
        기준 {s.forecast_as_of} · <Badge value={s.freshness_status} /> · 고정
        정책: 확률 ≥ 60%와 양의 기대수익 / 확률 ≤ 40%와 음의 기대수익
      </p>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              {[
                "기간",
                "신호 / 역할",
                "수익률 손절",
                "기본 목표",
                "확장 목표",
                "기본 R:R",
                "확장 R:R",
                "상태",
              ].map((x) => (
                <th key={x}>{x}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {Object.entries(s.return_risk_levels).map(
              ([t, r]: [string, any]) => (
                <tr key={t}>
                  <td>{t}</td>
                  <td>
                    {ko(s.horizon_evidence[t].strategy_signal)} /{" "}
                    {ko(s.horizon_evidence[t].horizon_role)}
                  </td>
                  <td>{pct(r.return_space_stop)}</td>
                  <td>{pct(r.base_target_return)}</td>
                  <td>{pct(r.extended_target_return)}</td>
                  <td>{num(r.base_reward_to_risk)}</td>
                  <td>{num(r.extended_reward_to_risk)}</td>
                  <td>{ko(r.risk_level_status)}</td>
                </tr>
              ),
            )}
          </tbody>
        </table>
      </div>
      <details>
        <summary>계약 수량 산식 · 실행 제한</summary>
        <p>
          ⌊계좌자산 × 거래 위험 비율 ÷ (|진입가 − 손절가| × 검증된 계약 포인트
          가치)⌋
        </p>
        <p>
          실제 계약 시세·선택 계약 사양·계좌자산·유효한 손절·이벤트 및 위험 제한
          해제가 모두 필요합니다.
        </p>
        <p>
          현재 수량: {num(s.contract_quantity)} · 현재 진입/손절/목표 가격:
          미제공
        </p>
        <Evidence value={s.portfolio_risk_interaction} />
      </details>
    </>
  );
}
export function AssetWorkspace() {
  const [selected, setSelected] = useState("NQ"),
    [tab, setTab] = useState("종합"),
    [state, setState] = useState<any>(null),
    [forecast, setForecast] = useState<any>(null),
    [strategy, setStrategy] = useState<any>(null),
    [bars, setBars] = useState<ChartBar[]>([]),
    [interval, setInterval] = useState("1D"),
    [error, setError] = useState(""),
    [comparison, setComparison] = useState<ChartBar[]>([]),
    [compare, setCompare] = useState(""),
    [catalog, setCatalog] = useState<any[]>([]),
    [multi, setMulti] = useState(false),
    [events, setEvents] = useState<{ time: string; title: string }[]>([]),
    [ratio, setRatio] = useState(false);
  useEffect(() => {
    void api.calendar().then((r) => {
      if (r.ok)
        setEvents(
          (r.data.events as any[])
            .filter((e) => e.display_date)
            .map((e) => ({ time: e.display_date, title: e.title_ko })),
        );
    });
    void api.resource("/api/v1/charts/registry").then((r) => {
      if (r.ok) setCatalog(r.data.datasets);
    });
  }, []);
  useEffect(() => {
    let alive = true;
    setState(null);
    setForecast(null);
    setStrategy(null);
    setError("");
    const load = () =>
      Promise.all([
        api.assetState(selected),
        api.resource(`/api/v1/assets/${selected}/forecast`),
        api.resource(`/api/v1/assets/${selected}/strategy`),
      ]).then(([a, f, s]) => {
        if (!alive) return;
        if (a.ok) setState(a.data);
        if (f.ok) setForecast(f.data);
        if (s.ok) setStrategy(s.data);
        if (!a.ok || !f.ok || !s.ok)
          setError("분석 API 연결 실패 · 동결 계약을 불러올 수 없습니다.");
      });
    void load();
    const stream = new EventSource(`${API_BASE_URL}/api/v1/events/stream`);
    stream.addEventListener("provider_status", load);
    stream.onerror = () => {
      if (alive) setError("상태 스트림 재연결 중 · 표시된 자료 기준시점 확인");
    };
    stream.onopen = () => {
      if (alive) setError("");
    };
    return () => {
      alive = false;
      stream.close();
    };
  }, [selected]);
  useEffect(() => {
    let alive = true;
    setBars([]);
    void api.chart(`${selected}_CONTINUOUS_RESEARCH`, interval).then((r) => {
      if (alive && r.ok) setBars((r.data as any).bars ?? []);
    });
    return () => {
      alive = false;
    };
  }, [selected, interval]);
  useEffect(() => {
    let alive = true;
    setComparison([]);
    if (compare)
      void api.chart(compare).then((r) => {
        if (alive && r.ok) {
          const d = r.data as any;
          setComparison(
            d.bars ??
              (d.points ?? []).map((p: any) => ({
                event_time: p.event_time,
                close: p.value,
                open: p.value,
                high: p.value,
                low: p.value,
                volume: null,
              })),
          );
        }
      });
    return () => {
      alive = false;
    };
  }, [compare]);
  const asset = ASSET_FALLBACKS.find((a) => a[0] === selected)!;
  const blocks: Record<string, string> = {
    "매크로 요인": "macro",
    펀더멘털: "fundamentals",
    "시장 동인": "market_drivers",
    "기술적 분석": "technical",
    선물곡선: "curve",
    "CFTC / 포지셔닝": "positioning",
    "선물 옵션": "options",
    교차자산: "cross_asset",
    "예정 이벤트": "events",
    "역사적 근거": "historical_evidence",
  };
  return (
    <div className="workspace">
      <header className="page-heading">
        <div>
          <small>상품 분석 · 동결 연구 / 현재 상태 분리</small>
          <h1>
            {asset[1]}{" "}
            <small>
              {selected} / {asset[2]}
            </small>
          </h1>
          <p>현재 실제 계약 시세 공급자 미연결 · 실제 가격·수량 미제공</p>
        </div>
        <Badge
          value={forecast?.provenance?.freshness_status ?? "UNAVAILABLE"}
        />
      </header>
      <div className="asset-selector">
        {ASSET_FALLBACKS.map((a) => (
          <button
            className={selected === a[0] ? "active" : ""}
            key={a[0]}
            onClick={() => setSelected(a[0])}
          >
            {a[0]} · {a[1]} · {a[2]}
          </button>
        ))}
      </div>
      {error && (
        <p role="alert" className="warning">
          {error}
        </p>
      )}
      <section className="panel">
        <div className="chart-toolbar">
          <label>
            비교 데이터{" "}
            <input
              list="datasets"
              value={compare}
              onChange={(e) => setCompare(e.target.value)}
              placeholder="검색 / 데이터셋 선택"
            />
          </label>
          <datalist id="datasets">
            {catalog.map((d) => (
              <option key={d.dataset_id} value={d.dataset_id}>
                {d.display_name_ko}
              </option>
            ))}
          </datalist>
          <label>
            <input
              type="checkbox"
              checked={multi}
              onChange={(e) => setMulti(e.target.checked)}
            />
            복수 차트
          </label>
        </div>
        <label>
          <input
            type="checkbox"
            checked={ratio}
            onChange={(e) => setRatio(e.target.checked)}
          />
          상대 비율 (일치 관측만)
        </label>
        <InteractiveChart
          bars={
            ratio
              ? bars.flatMap((b) => {
                  const ref = comparison.find(
                    (x) =>
                      x.event_time.slice(0, 10) === b.event_time.slice(0, 10),
                  );
                  return ref && ref.close !== 0
                    ? [{ ...b, close: b.close / ref.close }]
                    : [];
                })
              : bars
          }
          scalar={ratio}
          events={events}
          system={state?.technical?.payload?.system_overlays}
          datasetId={selected}
          interval={interval}
          onInterval={setInterval}
          comparison={multi ? undefined : comparison}
        />
        {multi && compare && (
          <InteractiveChart
            bars={comparison}
            scalar
            datasetId={compare}
            source={`${compare} · 별도 출처 / 기준일 확인`}
          />
        )}
      </section>
      <div className="analysis-tabs" role="tablist" aria-label="상품 상세">
        {ASSET_SECTIONS.map((t) => (
          <button
            role="tab"
            aria-selected={tab === t}
            className={tab === t ? "active" : ""}
            key={t}
            onClick={() => setTab(t)}
          >
            {t}
          </button>
        ))}
      </div>
      <section className="panel" role="tabpanel">
        <h2>{tab}</h2>
        {tab === "종합" && (
          <>
            {strategy ? (
              <StrategyView strategy={strategy} />
            ) : (
              <p>전략 계약 불러오는 중</p>
            )}
            {forecast && (
              <>
                <h3>기간별 예측 근거</h3>
                <ForecastTable forecast={forecast} />
              </>
            )}
          </>
        )}
        {tab === "월별 전망" && forecast && (
          <>
            <p>
              {forecast.forecast_as_of} ·{" "}
              <Badge value={forecast.provenance.freshness_status} />
            </p>
            <ForecastTable forecast={forecast} />
            <ForecastRange forecast={forecast} strategy={strategy} />
            <details>
              <summary>변수 근거 · 모델 출처</summary>
              <Evidence value={forecast.feature_evidence} />
              <Evidence value={forecast.provenance} />
            </details>
          </>
        )}
        {tab === "전략 / 거래 위험" && strategy && (
          <StrategyView strategy={strategy} />
        )}
        {tab === "Bull / Base / Bear" && forecast && (
          <>
            <p>
              2026년 이전 기간별 수익률 삼분위 상태 확률입니다. 이벤트의 인과
              확률이 아닙니다.
            </p>
            <div className="metric-cards">
              {forecast.monthly_states.map((r: any) => (
                <article key={r.target}>
                  <h3>
                    {r.target} · {r.target_period}
                  </h3>
                  <p>하락 상태 {pct(r.bear_probability)}</p>
                  <p>기준 상태 {pct(r.base_probability)}</p>
                  <p>상승 상태 {pct(r.bull_probability)}</p>
                  <p>
                    과거 경계: {pct(r.historical_bear_threshold)} /{" "}
                    {pct(r.historical_bull_threshold)}
                  </p>
                </article>
              ))}
            </div>
            <p>
              가정: 동결 경험분포 적용 · 한계: 이후 시장구조 변화 미반영 · 무효
              조건은 사용자가 연구 기록에 남길 수 있습니다.
            </p>
          </>
        )}
        {blocks[tab] && state && (
          <>
            {tab === "선물 옵션" && (
              <>
                <h3>현재 옵션 체인: 권한 필요 / 라이선스 필요</h3>
                <p>실제 CME 선물 옵션 전용 · ETF 옵션 대체 금지</p>
                <p>
                  관측값 OBSERVED · 파생값 DERIVED · 가정 의존
                  ASSUMPTION_DEPENDENT
                </p>
                <p>
                  Black-76 IV/Greeks · ATM IV / 25Δ skew / 만기구조 / 행사가별
                  OI·거래량 · Max Pain은 보조 진단 · 딜러 포지션 미관측 시 GEX
                  부호 확정 금지
                </p>
              </>
            )}
            <Badge value={state[blocks[tab]]?.freshness_status} />
            <Evidence value={state[blocks[tab]]?.payload} />
            {(state[blocks[tab]]?.limitations ?? []).map((x: string) => (
              <p key={x}>{x}</p>
            ))}
          </>
        )}
        {tab === "역사적 근거" && strategy && (
          <>
            <h3>역사적 전략 진단</h3>
            <p>중첩 선행 수익률 연구 진단 · 실제 거래 가능한 선물 손익 아님</p>
            <Evidence value={strategy.historical_strategy_diagnostics} />
            <h3>비중첩 수익률 연구</h3>
            <Evidence value={strategy.non_overlapping_diagnostics} />
          </>
        )}
      </section>
      <ResearchTools
        asset={selected}
        forecast={forecast}
        strategy={strategy}
        state={state}
      />
    </div>
  );
}
