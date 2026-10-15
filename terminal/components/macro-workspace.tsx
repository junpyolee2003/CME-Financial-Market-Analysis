"use client";
import { Axis1Workspace } from "./axis1-workspace";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ko, num, pct } from "@/lib/presentation";
import { InteractiveChart } from "./interactive-chart";
import { Evidence } from "./evidence";
import {
  readPreferences,
  subscribePreferences,
  updatePreferences,
} from "@/lib/preferences";
export function MacroWorkspace() {
  const [overview, setOverview] = useState<any>(null),
    [detail, setDetail] = useState<any>(null),
    [reduced, setReduced] = useState<any>(null),
    [metric, setMetric] = useState<any>(null),
    [favorites, setFavorites] = useState<string[]>([]);
  useEffect(() => {
    const load = () => {
      void api.macroOverview().then((r) => {
        if (r.ok) setOverview(r.data);
      });
      void api.resource("/api/v1/dashboard/macro").then((r) => {
        if (r.ok) setDetail(r.data);
      });
      void api.resource("/api/v1/macro/reduced-regime").then((r) => {
        if (r.ok) setReduced(r.data);
      });
    };
    load();
    const timer = window.setInterval(load, 60_000);
    window.addEventListener("cme-runtime-refresh", load);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("cme-runtime-refresh", load);
    };
  }, []);
  useEffect(() => {
    setFavorites(readPreferences().favoriteMacro);
    return subscribePreferences((preferences) =>
      setFavorites(preferences.favoriteMacro),
    );
  }, []);
  const regime = overview?.operational_regime ?? overview?.regime;
  const frozenRegime = overview?.regime;
  return (
    <div className="workspace">
      <Axis1Workspace />
      <section className="panel hero accent-panel" data-testid="macro-hero">
        <div>
          <small>현재 매크로 운영 레짐 · 자동 최신화</small>
          <h1>{ko(regime?.final_regime)}</h1>
          <p>
            {regime?.source_mode === "FROZEN_V2_OPERATIONAL_EXTENSION"
              ? (regime?.freshness_status === "STALE"
                ? "이전 검증 레짐 기록입니다. 현재 판단으로 사용하지 않으며 최신 지표와 구분합니다."
                : "동결된 2009-11~2025-12 보정표본과 모델 정의를 검증한 뒤 최신 시점만 연장 계산한 운영 레짐입니다.")
              : regime?.source_mode === "REDUCED_FEATURE_MACRO_CONTEXT_V1"
                ? "일부 원천이 없어 별도 축소형 규칙 분석으로 시장 환경을 설명합니다. 미검증 참고자료이며 매매 신호가 아닙니다."
                : "검증 운영 레짐이 없거나 현재 지표가 부족합니다. 지금은 시장 국면을 확정하지 않습니다."}
            {" "}새 2026 관측을 보정표본에 추가하지 않습니다.
          </p>
          <p>
            계산시각 {regime?.effective_date?.slice(0, 16) ?? "—"} · 신뢰도 {pct(regime?.confidence)}
            · {regime?.source_mode === "FROZEN_V2_OPERATIONAL_EXTENSION"
                ? (regime?.freshness_status === "STALE" ? "과거 검증값" : "동결 보정표본 기반 운영 산출")
                : regime?.source_mode === "REDUCED_FEATURE_MACRO_CONTEXT_V1"
                  ? "축소형 설명 분석 · 예측력 미검증" : "데이터 부족 · 분석 보류"}
            · 신뢰도는 확률이 아님
          </p>
        </div>
        <Evidence
          value={
            regime
              ? {
                  statistical_regime: regime.statistical_regime,
                  economic_regime: regime.economic_regime,
                  risk_overlay: regime.risk_overlay,
                  confidence: regime.confidence,
                  evidence_state: regime.evidence_state,
                  effective_date: regime.effective_date,
                  source_mode: regime.source_mode,
                  refit_performed: regime.refit_performed,
                }
              : null
          }
        />
      </section>
      <section className="panel">
        <h2>동결 검증 레짐 참조</h2>
        <p>
          {ko(frozenRegime?.final_regime)} · 기준일{" "}
          {frozenRegime?.effective_date?.slice(0,10) ?? "—"} · 6단계 분석계열 재적합 없음
        </p>
        <p>{overview?.explanation?.summary_ko}</p>
      </section>
      <section className="panel" data-testid="axis1-reduced-macro">
        <h2>일부 데이터 누락 시 대체 매크로 분석</h2>
        <p>
          기존 31개 동결 레짐과 별도인 축소형 설명 분석입니다. 최신 FRED 관측의
          성장·물가·금융긴축 자료를 비교하며, CPI·PCE는 전년동월비 물가상승률의 변화로 계산합니다.
        </p>
        {!reduced ? (
          <p>축소형 데이터 진단 로딩 중 · 구버전 API인 경우 업데이트 필요</p>
        ) : (
          <>
            <p>
              분석 상태 <strong>{reduced.status}</strong> · 자료 충족률{" "}
              {typeof reduced.data_coverage_ratio === "number"
                ? `${Math.round(reduced.data_coverage_ratio * 100)}%`
                : "미확인"}
              {" · "}모형 성능 검증 <strong>미완료</strong> · 신규 매매 신호 생성 없음
            </p>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr><th>분석 영역</th><th>사용 가능한 지표</th><th>최소 기준</th><th>방향 점수</th><th>누락 또는 지연</th></tr>
                </thead>
                <tbody>
                  {([
                    ["growth", "경기·고용"],
                    ["inflation", "물가상승률 변화"],
                    ["financial_tightness", "금리·신용 긴축"],
                  ] as const).map(([key, title]) => {
                    const row = reduced.family_coverage?.[key];
                    return (
                      <tr key={key}>
                        <th>{title}</th>
                        <td>{row?.usable_count ?? 0} / {row?.possible_count ?? 3}</td>
                        <td>{row?.required_count ?? "—"}개 · {row?.coverage_met ? "충족" : "미충족"}</td>
                        <td>{num(row?.direction_score)}</td>
                        <td>{(row?.missing_dataset_ids ?? []).join(" · ") || "없음"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p>
              현재 계산에 이용한 FRED 관측치의 원래 공표 시점·빈티지가 모두 검증된 것은 아닙니다.
              투자전략용 예측 확률이나 실제 MNQ 주문 판단에는 사용하지 않습니다.
              정보가 부족하면 시장 국면을 추측하지 않습니다.
            </p>
          </>
        )}
      </section>
      <section className="block-grid" data-testid="macro-blocks">
        {Object.entries(detail?.blocks ?? {}).map(
          ([name, rows]: [string, any]) => (
            <article className="panel" key={name}>
              <h2>{name}</h2>
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      {[
                        "계열",
                        "최신값",
                        "변화",
                        "방향",
                        "Z 점수",
                        "백분위",
                        "기준일 / 신선도",
                      ].map((x) => (
                        <th key={x}>{x}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((m: any) => (
                      <tr key={m.dataset_id}>
                        <td>
                          <button onClick={() => setMetric(m)}>
                            {ko(m.dataset_id)}
                            <small>{m.dataset_id}</small>
                          </button>
                          <button
                            className="favorite-star"
                            aria-label={`${m.dataset_id} 즐겨찾기`}
                            onClick={() =>
                              updatePreferences((preferences) => {
                                preferences.favoriteMacro = favorites.includes(
                                  m.dataset_id,
                                )
                                  ? favorites.filter(
                                      (item) => item !== m.dataset_id,
                                    )
                                  : [...favorites, m.dataset_id];
                              })
                            }
                          >
                            {favorites.includes(m.dataset_id) ? "★" : "☆"}
                          </button>
                        </td>
                        <td>
                          {m.value === null ? "공급자 미연결" : num(m.value)}
                        </td>
                        <td>{num(m.change)}</td>
                        <td>{m.direction}</td>
                        <td>{num(m.z_score)}</td>
                        <td>{pct(m.percentile)}</td>
                        <td>
                          {m.source_timestamp?.slice(0, 10) ?? "—"}
                          <small>
                            {ko(m.freshness_status)} · {ko(m.source)}
                          </small>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p>최근 최대 252개 관측 기술통계 · 클릭하여 역사/출처 확인</p>
            </article>
          ),
        )}
      </section>
      {metric && (
        <section className="panel">
          <h2>
            {ko(metric.dataset_id)}
            <small>{metric.dataset_id}</small>
          </h2>
          <InteractiveChart
            bars={metric.history.map((p: any) => ({
              event_time: p.event_time,
              open: p.value,
              high: p.value,
              low: p.value,
              close: p.value,
              volume: null,
            }))}
            scalar
            datasetId={metric.dataset_id}
            source={`${metric.source} · ${metric.source_role} · ${metric.source_timestamp}`}
          />
          <p>{metric.interpretation_ko}</p>
        </section>
      )}
      <section className="panel">
        <SectionTitle
          title="장중 시장 오버레이"
          meta="Binance TradFi Proxy · 운영용 방향성 확인 · CME 계약가격 아님"
        />
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>상품</th>
                <th>장중 방향</th>
                <th>점수</th>
                <th>변동성</th>
                <th>Proxy 거래량</th>
                <th>기준시각</th>
              </tr>
            </thead>
            <tbody>
              {(overview?.fast_market_context ?? []).map((row: any) => (
                <tr key={row.asset}>
                  <th>{row.asset}</th>
                  <td>{ko(row.directional_state ?? row.status)}</td>
                  <td>{num(row.directional_score)}</td>
                  <td>{ko(row.volatility_state)}</td>
                  <td>{ko(row.volume_state)}</td>
                  <td>{row.source_timestamp?.slice(0, 16) ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>
          이 표는 매크로 레짐을 매분 재학습하지 않습니다. 느린 매크로 레짐과 별도로
          장중 위험·모멘텀을 확인해 상품별 운영 시나리오에 반영합니다.
        </p>
      </section>
      <section className="two-column">
        <article className="panel">
          <SectionTitle
            title="매크로 → 자산 영향"
            meta="역사적 설명 · 인과 주장 아님"
          />
          <Evidence value={overview?.transmission} />
        </article>
        <article className="panel">
          <SectionTitle
            title="시장 이벤트 / 데이터 한계"
            meta="공식 근거만 사용"
          />
          <p>
            실시간 뉴스는 선택 공급자 미연결 · MOVE 라이선스 필요 · 공식 미래 일정은 자동 재검증
          </p>
          <p>
            성장 둔화·인플레이션·금리·달러의 영향은 자산별 역사 근거와 함께
            해석합니다. 보조 시계열은 현재 CME 계약 시세가 아닙니다.
          </p>
        </article>
      </section>
    </div>
  );
}
export function SectionTitle({ title, meta }: { title: string; meta: string }) {
  return (
    <header className="section-title">
      <h2>{title}</h2>
      <span>{meta}</span>
    </header>
  );
}
export function Empty({ text }: { text: string }) {
  return (
    <div className="empty-state">
      <b>—</b>
      <span>{text}</span>
    </div>
  );
}
