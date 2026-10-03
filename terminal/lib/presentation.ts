export const TITLE = "CME 모의투자 대회용 대시보드";
export const labels: Record<string, string> = {
  LONG_BIAS: "상승 연구 편향",
  SHORT_BIAS: "하락 연구 편향",
  NEUTRAL: "중립",
  MIXED: "혼재",
  INSUFFICIENT_PREDICTIVE_EVIDENCE: "검증된 예측 근거 부족",
  LONG: "상승 신호",
  SHORT: "하락 신호",
  FLAT: "관망 신호",
  MULTIPLE_BLOCKERS: "복수 실행 제한",
  DATA_STALE: "데이터가 오래됨",
  STALE: "오래된 데이터",
  FRESH: "최근 자료",
  AGING: "갱신 확인 필요",
  AUXILIARY: "보조 연구계열",
  UNAVAILABLE: "공급자 미연결",
  EOD: "종가 자료",
  DELAYED: "지연 데이터",
  REALTIME_ENTITLED: "실시간 · 권한 확인",
  REFERENCE_PRICE_PROVIDER_REQUIRED: "실제 계약 시세 공급자 필요",
  CONTRACT_SPEC_REQUIRED: "정확한 계약 사양 필요",
  ACCOUNT_EQUITY_REQUIRED: "계좌자산 입력 필요",
  EVENT_RISK_BLOCKED: "이벤트 위험 제한",
  SELECTED_PREDICTIVE_MODEL: "검증된 예측 구성요소",
  BENCHMARK_FALLBACK: "벤치마크 기준 분포",
  FUTURE_EVENT_COVERAGE_INCOMPLETE: "미래 공식 일정 범위 불완전",
  ENTITLEMENT_REQUIRED: "권한 필요",
  LICENSE_REQUIRED: "라이선스 필요",
  CONFIRMS_LONG: "상승 방향 확인",
  CONFIRMS_SHORT: "하락 방향 확인",
  NO_VALIDATED_SWING_MODEL: "검증된 중기 모델 없음",
  VALID_RETURN_SPACE_LEVELS: "수익률 기준 위험 구간 유효",
  NO_VALIDATED_ACTIVE_SIGNAL: "활성 예측 신호 없음",
  INVALID_FORECAST_GEOMETRY: "분포의 손절·목표 방향 부적합",
  High_Inflation_Slowdown: "고물가 · 성장 둔화",
  Mixed_Neutral: "혼재 · 중립",
  CORE_RETAINED: "핵심 근거 유지",
  CONDITIONAL_RETAINED: "조건부 근거 유지",
  SECONDARY_CONTEXT: "보조 맥락",
  REJECTED_NO_OOS_VALUE: "표본외 개선 근거 없음",
  TACTICAL: "단기",
  SWING: "중기 확인",
  CONTEXT_ONLY: "참고 전용",
  MONTHLY_APPROXIMATION_HORIZON: "월간 근사 · 실제 월말 아님",
};
export const ko = (v: unknown): string =>
  v === null || v === undefined || v === ""
    ? "—"
    : (labels[String(v)] ?? String(v));
export const pct = (v: unknown) =>
  v === null || v === undefined || v === ""
    ? "—"
    : `${(Number(v) * 100).toFixed(2)}%`;
export const num = (v: unknown) =>
  v === null || v === undefined || v === ""
    ? "—"
    : typeof v === "number"
      ? new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 4 }).format(v)
      : ko(v);
export const ASSET_SECTIONS = [
  "종합",
  "매크로 요인",
  "펀더멘털",
  "시장 동인",
  "기술적 분석",
  "선물곡선",
  "CFTC / 포지셔닝",
  "선물 옵션",
  "교차자산",
  "예정 이벤트",
  "역사적 근거",
  "Bull / Base / Bear",
  "월별 전망",
  "전략 / 거래 위험",
];
