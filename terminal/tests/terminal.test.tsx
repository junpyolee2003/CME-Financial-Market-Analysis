import React from "react";
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { PRIMARY_WORKSPACES, ASSET_FALLBACKS } from "@/config/navigation";
import { TITLE, ASSET_SECTIONS } from "@/lib/presentation";
import { TerminalShell } from "@/components/terminal-shell";
import {
  AssetWorkspace,
  ForecastTable,
  StrategyView,
} from "@/components/asset-workspace";
import { CalendarWorkspace, monthCells } from "@/components/calendar-workspace";
import { InteractiveChart } from "@/components/interactive-chart";
import { LiveMarketChart } from "@/components/live-market-chart";
import { indicators } from "@/lib/indicators";
const forecast = JSON.parse(
  readFileSync(
    "../analysis/modeling/part6c/dashboard_model_contract.json",
    "utf8",
  ),
);
const strategy = JSON.parse(
  readFileSync(
    "../analysis/strategy/part7/current_strategy_snapshot.json",
    "utf8",
  ),
);
describe("Part 8 integrated terminal", () => {
  it("has exact title and Korean workspaces including trading", () => {
    expect(PRIMARY_WORKSPACES.map((x) => x.label)).toEqual([
      "매크로 레짐",
      "상품 분석",
      "이벤트 캘린더",
      "MNQ 자동매매",
    ]);
    expect(
      renderToStaticMarkup(<TerminalShell active="macro">내용</TerminalShell>),
    ).toContain(TITLE);
  });
  it("renders all standard/micro assets and all analysis sections", () => {
    expect(ASSET_FALLBACKS.map((x) => [x[0], x[2]])).toEqual([
      ["NQ", "MNQ"],
      ["GC", "MGC"],
      ["SI", "SIL"],
      ["CL", "MCL"],
      ["NG", "MNG"],
    ]);
    const html = renderToStaticMarkup(<AssetWorkspace />);
    for (const name of ASSET_SECTIONS) expect(html).toContain(name);
    expect(html).toContain("보조 연속선물·기술분석 자동 갱신");
    expect(html).not.toContain("PART7_PENDING");
  });
  for (const asset of ["NQ", "GC", "SI", "CL", "NG"])
    it(`renders real frozen ${asset} forecasts and strategy`, () => {
      const f = forecast.assets.find((x: any) => x.asset === asset),
        s = strategy.assets.find((x: any) => x.asset === asset);
      const html = renderToStaticMarkup(
        <>
          <ForecastTable forecast={f} />
          <StrategyView strategy={s} />
        </>,
      );
      for (const h of ["5D", "10D", "20D", "ME0", "ME1", "ME2", "ME3"])
        expect(html).toContain(h);
      for (const label of [
        "연구 편향",
        "실행 상태",
        "거래 행동",
        "수익률 손절",
        "경험적 표본외 잔차",
      ])
        expect(html).toContain(label);
      expect(html).not.toContain("NaN");
    });
  it("renders true calendar grid, eight categories and date-only policy", () => {
    const html = renderToStaticMarkup(<CalendarWorkspace />);
    for (const label of [
      "경제지표",
      "통화정책",
      "기업실적",
      "에너지",
      "포지셔닝",
      "선물/옵션 시장 구조",
      "정치·재정·정책",
      "지정학/기타",
      "공식 확정 일정 + 공급자 예상 실적 일정 + 역사 발표 · KST",
      "미래 일정 소스 범위 불완전",
    ])
      expect(html).toContain(label);
    expect(monthCells("2024-02").filter(Boolean)).toHaveLength(29);
    expect(monthCells("2026-10")[4]).toBe("2026-10-01");
    expect(monthCells("2026-10")).toHaveLength(35);
  });
  it("keeps Yahoo and proxy charts separately selectable with maximum-history labels", () => {
    const html = renderToStaticMarkup(<LiveMarketChart asset="NQ" />);
    expect(html).toContain("차트 데이터 출처");
    expect(html).toContain("Yahoo 연속선물 · 최대 이력");
    expect(html).toContain("Binance TradFi Proxy · 최대 이력 + 실시간");
    expect(html).toContain("Yahoo가 제공하는 최대 과거 이력 전체");
  });

  it("disables fake intraday and scalar candles", () => {
    const html = renderToStaticMarkup(<InteractiveChart scalar />);
    expect(html).toContain('<button disabled="">캔들');
    expect(html).toContain("실제 장중 봉 공급자 필요");
    expect(html).toContain("그리기 도구");
  });
  it("uses trailing indicators with predictable windows and missing volume", () => {
    const bars = Array.from({ length: 30 }, (_, i) => ({
      event_time: `2020-01-${String(i + 1).padStart(2, "0")}`,
      open: i + 1,
      high: i + 2,
      low: i,
      close: i + 1,
      volume: 100,
    }));
    expect(indicators(bars, "SMA")[0].values[19]).toBe(10.5);
    expect(indicators(bars, "RSI")[0].values[29]).toBe(100);
    expect(indicators(bars, "RelativeVolume")[0].values[29]).toBe(1);
    expect(
      indicators(
        bars.map((x) => ({ ...x, volume: null })),
        "RelativeVolume",
      )[0].values[29],
    ).toBeNull();
  });
});

