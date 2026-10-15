import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { defaultPreferences, normalizePreferences } from "@/lib/preferences";
import { ko } from "@/lib/presentation";

describe("full automatic runtime wiring", () => {
  it("defaults and migrates asset chart panes to automatic auxiliary datasets", () => {
    expect(defaultPreferences().chart.panes).toEqual(["NQ_AUTO_AUX"]);
    const migrated = normalizePreferences({
      ...defaultPreferences(),
      chart: {
        ...defaultPreferences().chart,
        panes: ["NQ_CONTINUOUS_RESEARCH", "GC_CONTINUOUS_RESEARCH"],
      },
    });
    expect(migrated.chart.panes).toEqual(["NQ_AUTO_AUX", "GC_AUTO_AUX"]);
  });

  it("polls primary, comparison, pane charts and calendar overlays", () => {
    const source = readFileSync("components/asset-workspace.tsx", "utf8");
    expect(source).toContain('api.chart(`${selected}_AUTO_AUX`, interval)');
    expect(source).toContain('window.setInterval(load, 60_000)');
    expect(source).toContain('window.setInterval(loadEvents, 60_000)');
    expect(source).toContain("자동 운영 컨텍스트");
    expect(source).toContain("동결 검증 전략 · 연구 참조");
    expect(source).toContain("당일 일봉 미완성 가능");
  });

  it("shows operational macro separately from frozen research", () => {
    const source = readFileSync("components/macro-workspace.tsx", "utf8");
    expect(source).toContain("현재 매크로 운영 레짐 · 자동 최신화");
    expect(source).toContain("동결 검증 레짐 참조");
    expect(source).toContain("새 2026 관측을 보정표본에 추가하지 않습니다");
  });

  it("renders operational regime codes in Korean without changing internal values", () => {
    expect(ko("Reflation_Recovery")).toBe("성장 · 물가 동반 회복");
    expect(ko("Overheating_Late_Expansion")).toBe("과열 · 경기 확장 후반");
    expect(ko("Disinflationary_Slowdown")).toBe("물가상승률 둔화 · 경기 둔화");
    expect(ko("Disinflationary_Expansion")).toBe("물가상승률 둔화 · 경기 확장");
    expect(ko("Risk_On")).toBe("위험선호");
    expect(ko("Risk_Off")).toBe("위험회피");
    expect(ko("NOT_RERUN_FROZEN_ENGINE")).toBe("동결 통계 엔진 미재실행");
    expect(ko("OPERATIONAL_DIRECTION_VOTE")).toBe("운영 방향성 종합판단");
    expect(ko("OPERATIONAL_HEURISTIC_OVERLAY_NOT_FROZEN_MODEL")).toBe(
      "운영용 방향성 대체 판단 · 동결 모델 아님",
    );
  });

  it("separates missing-data reduced macro context from validated frozen regime", () => {
    const source = readFileSync("components/macro-workspace.tsx", "utf8");
    expect(source).toContain("/api/v1/macro/reduced-regime");
    expect(source).toContain("일부 데이터 누락 시 대체 매크로 분석");
    expect(source).toContain("REDUCED_FEATURE_MACRO_CONTEXT_V1");
    expect(source).toContain("data_coverage_ratio");
    expect(source).toContain("미검증 참고자료");
    expect(source).toContain("정보가 부족하면 시장 국면을 추측하지 않습니다.");
  });

  it("shows machine-readable automation audit in status workspace", () => {
    const source = readFileSync("components/status-workspace.tsx", "utf8");
    expect(source).toContain("자동화 범위 감사");
    expect(source).toContain("automation_audit");
    expect(source).toContain("요청 시 최신 입력으로 재계산");
  });

  it("surfaces actual regime input and vintage blockers instead of a generic green badge", () => {
    const source = readFileSync("components/status-workspace.tsx", "utf8");
    expect(source).toContain("/api/v1/runtime/regime-diagnostics");
    expect(source).toContain("검증 매크로 레짐 · 자동 산출 장애 진단");
    expect(source).toContain("required_model_input_failures");
    expect(source).toContain("vintage_failures");
    expect(source).toContain("manual_inputs_needing_update");
    expect(source).toContain("기존 정상 레짐");
  });
});


describe("automatic chart provenance", () => {
  it("watermarks automatic auxiliary series as non-CME contract prices", () => {
    const source = readFileSync("components/interactive-chart.tsx", "utf8");
    expect(source).toContain("자동 보조 연속선물 · 실제 CME 계약가 아님");
    expect(source).toContain('datasetId.includes("AUTO_AUX")');
  });
});


describe("status table classifications stay aligned", () => {
  it("keeps provider and calendar classification columns explicit", () => {
    const source = readFileSync("components/status-workspace.tsx", "utf8");
    const providerSection = source.slice(
      source.indexOf("<h2>공급자 상태</h2>"),
      source.indexOf("<h2>미래 일정 · 실적 · 정책 공식 소스</h2>"),
    );
    expect(providerSection).not.toContain('"분류"');
    const calendarSection = source.slice(
      source.indexOf("<h2>미래 일정 · 실적 · 정책 공식 소스</h2>"),
      source.indexOf("<h2>계열별 갱신 · 보조 달러지수 포함</h2>"),
    );
    expect(calendarSection).toContain('"분류"');
    expect(calendarSection).toContain('s.classification ?? "AUTO"');
  });
});
