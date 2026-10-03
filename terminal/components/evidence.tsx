"use client";
import { ko, num } from "@/lib/presentation";
const fields: Record<string, string> = {
  statistical_regime: "통계 레짐",
  economic_regime: "경제 레짐",
  risk_overlay: "위험 오버레이",
  confidence: "신뢰도",
  evidence_state: "근거 상태",
  effective_date: "유효일",
  source_mode: "자료 구분",
  refit_performed: "모델 재학습",
  current_state: "현재 상태",
  affected_asset: "영향 자산",
  historical_evidence_status: "역사 근거 상태",
  mechanism_description_ko: "전달 경로",
  confidence_status: "해석 구분",
  causal_claim_allowed: "인과 주장 허용",
  driver: "요인",
  asset: "상품",
  target: "기간",
  task: "분석 유형",
  feature_id: "변수 ID",
  feature_family: "변수군",
  part6b_decision: "근거 판정",
  support_target: "지원 기간",
  support_task: "지원 분석",
  support_global_primary_q: "전역 FDR q",
  support_loss_improvement: "표본외 개선",
  positive_fold_share: "개선 구간 비율",
  n_oos: "표본외 표본",
  model_family: "모델 계열",
  variant: "변수 범위",
  component_type: "구성요소",
  context: "관계",
  analysis: "분석",
  value: "값",
  latest_pre2026_value: "2026년 이전 마지막 값",
  relationship_status: "관계 상태",
  causal_claim: "인과 주장",
  limitations: "해석 한계",
  observations: "관측",
  records: "기록",
  dataset_id: "데이터셋",
  observation_date: "관측일",
  period: "기간",
  source_role: "출처 역할",
  provider: "공급자",
  source: "출처",
  units: "단위",
  unit: "단위",
  latest_observation_date: "최근 관측일",
  last_successful_update: "최근 성공 수집",
  Close: "종가",
  RSI14: "RSI 14",
  ATR14: "ATR 14",
  MACD: "MACD",
  realized_vol_20d: "20일 실현 변동성",
  direction: "방향",
  mean_signed_strategy_return: "평균 방향조정 수익률",
  median_signed_strategy_return: "중앙 방향조정 수익률",
  win_rate: "승률",
  signal_count: "전체 관측수",
  long_count: "상승 신호수",
  short_count: "하락 신호수",
  flat_count: "관망수",
  active_count: "활성 신호수",
  hit_rate_when_active: "활성 신호 적중률",
  worst_realized_forward_return: "최악 선행 수익률",
  best_realized_forward_return: "최고 선행 수익률",
  diagnostic_label: "진단 구분",
  pnl_validity: "손익 해석",
  training_rows: "학습 표본",
  model_package_id: "모델 패키지",
};
export function Badge({ value }: { value: unknown }) {
  return (
    <span className="badge" title={String(value ?? "")}>
      {ko(value)}
    </span>
  );
}
export function Evidence({ value }: { value: any }) {
  if (value === null || value === undefined)
    return <p className="muted">자료 미제공</p>;
  if (Array.isArray(value)) {
    if (!value.length) return <p>가용 기록 없음</p>;
    if (typeof value[0] !== "object") return <p>{value.map(ko).join(" · ")}</p>;
    const keys = Array.from(
      new Set(value.flatMap((x) => Object.keys(x))),
    ).filter(
      (k) => !value.some((x) => typeof x[k] === "object" && x[k] !== null),
    );
    return (
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              {keys.map((k) => (
                <th title={k} key={k}>
                  {fields[k] ?? k}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {value.map((r, i) => (
              <tr key={i}>
                {keys.map((k) => (
                  <td key={k}>{num(r[k])}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  if (typeof value === "object")
    return (
      <div className="evidence-grid">
        {Object.entries(value).map(([k, v]) => (
          <div key={k}>
            <strong title={k}>{fields[k] ?? k}</strong>
            {typeof v === "object" && v !== null ? (
              <Evidence value={v} />
            ) : (
              <p>{num(v)}</p>
            )}
          </div>
        ))}
      </div>
    );
  return <p>{num(value)}</p>;
}
