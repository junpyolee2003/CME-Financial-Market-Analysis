"use client";
import { useEffect, useState } from "react";
import {
  readPreferences,
  subscribePreferences,
  updatePreferences,
} from "@/lib/preferences";
import { exportJson, printReport } from "@/lib/workstation";
const outputs: Record<string, string> = {
  "Scenario Book": "시나리오 북",
  "Trade Playbook": "거래 검토서",
  "Daily Brief": "일일 브리프",
  "Event Note": "이벤트 노트",
  "Trade Journal": "거래 일지",
  "Weekly Strategy Update": "주간 전략 업데이트",
};
export function ResearchTools({
  asset,
  forecast,
  strategy,
  state,
}: {
  asset: string;
  forecast: any;
  strategy: any;
  state?: any;
}) {
  const [kind, setKind] = useState("Daily Brief"),
    [note, setNote] = useState(""),
    [saved, setSaved] = useState(false),
    [exportStatus, setExportStatus] = useState("");
  useEffect(() => {
    const key = `${asset}:${kind}`;
    setNote(readPreferences().notes[key] ?? "");
    setSaved(false);
    return subscribePreferences((preferences) => {
      setNote(preferences.notes[key] ?? "");
    });
  }, [asset, kind]);
  const exportNote = () => {
    const data = {
      title: kind,
      asset,
      source_role: "USER_GENERATED_NOTE_WITH_FROZEN_CONTEXT",
      note,
      forecast,
      strategy,
      state,
      created_at: new Date().toISOString(),
    };
    setExportStatus(
      exportJson(`${asset}-${kind.replaceAll(" ", "-")}`, data)
        ? "JSON 다운로드를 시작했습니다."
        : "JSON 내보내기에 실패했습니다.",
    );
  };
  const strategySummary = {
    research_bias: strategy?.research_bias,
    tactical_signal_5D: strategy?.tactical_signal_5D,
    tactical_signal_10D: strategy?.tactical_signal_10D,
    swing_confirmation: strategy?.swing_confirmation,
    execution_status: strategy?.execution_status,
    blocker_reasons: strategy?.blocker_reasons,
    return_risk_levels: strategy?.return_risk_levels,
  };
  const pdfPayload = () => {
    const common = {
      title: kind,
      asset,
      source_role: "USER_GENERATED_NOTE_WITH_FROZEN_CONTEXT",
      note,
      created_at: new Date().toISOString(),
    };
    if (kind === "Scenario Book")
      return {
        ...common,
        monthly_states: forecast?.monthly_states,
        strategy: strategySummary,
        macro: state?.macro,
        events: state?.events,
      };
    if (kind === "Trade Playbook")
      return {
        ...common,
        forecast: forecast?.selected_component_by_target,
        strategy: strategySummary,
        technical: state?.technical,
        fundamentals: state?.fundamentals,
        curve: state?.curve,
        positioning: state?.positioning,
        events: state?.events,
      };
    if (kind === "Event Note")
      return { ...common, events: state?.events, strategy: strategySummary };
    if (kind === "Weekly Strategy Update")
      return {
        ...common,
        forecast: forecast?.selected_component_by_target,
        strategy: strategySummary,
        macro: state?.macro,
        events: state?.events,
      };
    if (kind === "Trade Journal")
      return { ...common, strategy: strategySummary };
    return {
      ...common,
      macro: state?.macro,
      strategy: strategySummary,
      events: state?.events,
    };
  };
  return (
    <details className="panel research-tools">
      <summary>연구 기록 · 보고서 내보내기</summary>
      <label>
        문서 유형{" "}
        <select value={kind} onChange={(e) => setKind(e.target.value)}>
          {Object.entries(outputs).map(([k, v]) => (
            <option key={k} value={k}>
              {v} · {k}
            </option>
          ))}
        </select>
      </label>
      <p>
        역사적 유사 사례 → 조건부 근거 → 시나리오 → 자산 전달 →
        펀더멘털·포지셔닝 확인 → 기술적 시점 → 수량 검토 → 현재 정보 확인
      </p>
      <textarea
        aria-label="연구 메모"
        rows={6}
        value={note}
        onChange={(e) => {
          setNote(e.target.value);
          setSaved(false);
        }}
        placeholder="가정, 근거, 무효 조건, 검토할 이벤트를 기록하세요."
      />
      <button
        onClick={() => {
          updatePreferences((preferences) => {
            preferences.notes[`${asset}:${kind}`] = note;
          });
          setSaved(true);
        }}
      >
        로컬 저장
      </button>
      <button onClick={exportNote}>계약과 함께 JSON 내보내기</button>
      <button
        onClick={() => {
          setExportStatus(
            printReport(`${asset}-${kind.replaceAll(" ", "-")}`, pdfPayload())
              ? "인쇄 창을 열었습니다. PDF 저장은 인쇄 창에서 선택하세요."
              : "인쇄 창을 열지 못했습니다.",
          );
        }}
      >
        PDF / 인쇄
      </button>
      <span role="status" aria-live="polite">
        {[saved ? "이 브라우저에 저장됨" : "", exportStatus]
          .filter(Boolean)
          .join(" · ")}
      </span>
      <p>
        사용자 기록은 동결 모델에 반영되지 않습니다. API 키나 민감한 계좌정보를
        기록하지 마세요.
      </p>
    </details>
  );
}
