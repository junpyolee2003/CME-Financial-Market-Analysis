"use client";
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
      <section className="panel hero accent-panel" data-testid="macro-hero">
        <div>
          <small>현재 매크로 운영 레짐 · 자동 최신화</small>
          <h1>{ko(regime?.final_regime)}</h1>
          <p>
            {regime?.source_mode === "FROZEN_V2_OPERATIONAL_EXTENSION"
              ? "동결된 2009-11~2025-12 보정표본과 모델 정의를 검증한 뒤 최신 시점만 연장 계산한 운영 레짐입니다."
              : "검증 운영 레짐이 아직 없을 때 사용하는 최신 FRED·보조 시장 방향성 대체 판단입니다."}
            {" "}새 2026 관측을 보정표본에 추가하지 않습니다.
          </p>
          <p>
            계산시각 {regime?.effective_date?.slice(0, 16) ?? "—"} · 신뢰도 {pct(regime?.confidence)}
            · {regime?.source_mode === "FROZEN_V2_OPERATIONAL_EXTENSION" ? "동결 보정표본 기반 운영 산출" : "방향성 대체 판단"}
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
