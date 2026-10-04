import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { defaultPreferences, normalizePreferences } from "@/lib/preferences";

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
  });

  it("shows operational macro separately from frozen research", () => {
    const source = readFileSync("components/macro-workspace.tsx", "utf8");
    expect(source).toContain("현재 매크로 운영 레짐 · 자동 최신화");
    expect(source).toContain("동결 검증 레짐 참조");
    expect(source).toContain("확률이나 재학습된 모델");
  });

  it("shows machine-readable automation audit in status workspace", () => {
    const source = readFileSync("components/status-workspace.tsx", "utf8");
    expect(source).toContain("자동화 범위 감사");
    expect(source).toContain("automation_audit");
    expect(source).toContain("요청 시 최신 입력으로 재계산");
  });
});
