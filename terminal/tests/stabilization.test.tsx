import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, it, expect } from "vitest";
import { ko } from "@/lib/presentation";
import { Evidence } from "@/components/evidence";
import { InteractiveChart } from "@/components/interactive-chart";
import { eventTime } from "@/components/calendar-workspace";
import {
  DEFAULT_OVERLAYS,
  parseOverlayPreferences,
  selectAutomaticLevels,
} from "@/lib/chart-preferences";
describe("Pass A presentation and independent persisted overlays", () => {
  it("labels datasets and models while preserving raw provenance tooltips", () => {
    expect(ko("DGS10")).toBe("미국채 10년");
    expect(ko("ELASTIC_NET")).toBe("Elastic Net");
    const html = renderToStaticMarkup(
      <Evidence value={{ dataset_id: "DGS10", model_family: "ELASTIC_NET" }} />,
    );
    expect(html).toContain("미국채 10년");
    expect(html).toContain('title="DGS10"');
  });
  for (const toggle of [
    "master",
    "support",
    "trend",
    "fibonacci",
    "events",
    "volume",
    "labels",
  ] as const)
    it(`persists ${toggle} independently`, () => {
      const next = { ...DEFAULT_OVERLAYS, [toggle]: !DEFAULT_OVERLAYS[toggle] };
      expect(parseOverlayPreferences(JSON.stringify(next))).toEqual(next);
      for (const other of Object.keys(DEFAULT_OVERLAYS))
        if (other !== toggle)
          expect((next as any)[other]).toEqual(
            (DEFAULT_OVERLAYS as any)[other],
          );
    });
  it("rejects corrupt persistence and ranks nearest levels without mutating evidence", () => {
    expect(parseOverlayPreferences("bad")).toEqual(DEFAULT_OVERLAYS);
    const rows = [80, 120, 99, 102, 101, 110].map((price) => ({ price }));
    expect(
      selectAutomaticLevels(rows, 100, "major").map((x) => x.price),
    ).toEqual([99, 101, 102, 110]);
    expect(
      selectAutomaticLevels(rows, 100, "near").map((x) => x.price),
    ).toEqual([99, 101, 102]);
    expect(rows[0].price).toBe(80);
  });
  it("offers all controls and leaves unsupported intraday disabled", () => {
    const html = renderToStaticMarkup(<InteractiveChart />);
    for (const label of [
      "자동 분석 전체 ON/OFF",
      "자동 지지/저항",
      "자동 추세선",
      "자동 피보나치",
      "이벤트 마커",
      "거래량",
      "자동 수준 라벨",
      "주요 수준만",
      "현재가 근처",
      "전체",
    ])
      expect(html).toContain(label);
    expect(html).toContain("실제 장중 봉 공급자 필요");
  });
  it("shows unknown time and provider session without a guessed KST hour", () => {
    expect(
      eventTime({ display_date: "2026-10-05", time_precision: "DATE_ONLY" }),
    ).toContain("시간 미정");
    expect(
      eventTime({ display_date: "2026-10-05", time_precision: "AMC" }),
    ).toContain("장 마감 후");
  });
});
