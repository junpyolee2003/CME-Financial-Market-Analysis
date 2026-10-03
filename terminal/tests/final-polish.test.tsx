import React from "react";
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ForecastTable } from "@/components/asset-workspace";
import { InteractiveChart } from "@/components/interactive-chart";
import { buildTechnicalIndicatorContext, shouldTrigger } from "@/lib/workstation";
import type { AlertRule } from "@/lib/preferences";

const baseRule: AlertRule = {
  id: "technical",
  name: "technical",
  type: "TECHNICAL",
  condition: "RSI_ABOVE",
  asset: "NQ",
  timeframe: "1D",
  threshold: 50,
  enabled: true,
  repeating: true,
  cooldownMinutes: 0,
  createdAt: "2026-10-03T00:00:00Z",
};

describe("final polish runtime and labels", () => {
  it("builds real daily indicator context and rejects unavailable timeframes", () => {
    const bars = Array.from({ length: 40 }, (_, i) => ({
      event_time: `2026-08-${String(i + 1).padStart(2, "0")}`,
      open: 100 + i,
      high: 102 + i,
      low: 99 + i,
      close: 101 + i,
      volume: 1000 + i,
    }));
    const context = buildTechnicalIndicatorContext({ "NQ:1D": bars });
    expect(context.indicators["NQ:1D:RSI"]).toBe(100);
    expect(shouldTrigger(baseRule, { now: "2026-10-03T00:00:00Z", ...context }).triggered).toBe(true);
    expect(shouldTrigger({ ...baseRule, timeframe: "1W" }, { now: "2026-10-03T00:00:00Z", ...context }).reason).toBe("AVAILABLE_TIMEFRAME_INDICATOR_REQUIRED");
  });

  it("uses separate date windows and never invents midnight", () => {
    const outcome = shouldTrigger(
      { ...baseRule, type: "EVENT", condition: "FOMC", dateLeadDays: 2, leadMinutes: 1 },
      {
        now: "2026-10-26T03:00:00Z",
        events: [{ event_id: "f", title_ko: "FOMC", event_subtype: "FOMC_MEETING", importance: "HIGH", scheduled_date: "2026-10-28", scheduled_at: null, affected_assets: ["NQ"] }],
      },
    );
    expect(outcome).toEqual({ triggered: true, reason: "DATE_ONLY_VERIFIED_EVENT_WINDOW_TIME_UNKNOWN" });
  });

  it("renders chart identity and benchmark separation labels", () => {
    const chart = renderToStaticMarkup(<InteractiveChart datasetId="NQ_CONTINUOUS_RESEARCH" />);
    expect(chart).toContain("연속 연구계열 · 실제 CME 계약가 아님");
    const component = { model_family: "HISTORICAL_MEAN", variant: "BASE", component_type: "BENCHMARK_FALLBACK", expected_return: 0, direction_probability: 0.5, direction_probability_source: "EMPIRICAL", median_return: 0, return_quantiles: { p10_return: -0.1, p90_return: 0.1 } };
    const forecast = { selected_component_by_target: Object.fromEntries(["5D", "10D", "20D", "ME0", "ME1", "ME2", "ME3"].map((x) => [x, component])) };
    const table = renderToStaticMarkup(<ForecastTable forecast={forecast} />);
    expect(table).toContain("단기 예측 구성요소");
    expect(table).toContain("예측 신호가 아닙니다");
  });

  it("keeps macro confidence dynamic and refreshes from the runtime signal", () => {
    const source = readFileSync(new URL("../components/macro-workspace.tsx", import.meta.url), "utf8");
    expect(source).toContain("pct(regime?.confidence)");
    expect(source).toContain("cme-runtime-refresh");
    expect(source).not.toContain("신뢰도 0.1662");
  });
});
