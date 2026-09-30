import { describe, expect, it } from "vitest";
import { RuleBasedAnalyzer } from "@/core/analyzer";
import { normalize } from "@/core/normalize";
import { makeEvent } from "@/core/events";
import { findDuplicate, headlineSimilarity } from "@/core/dedup";
import { alertChannels, matchesRule, priority } from "@/core/alerts";
import { demoNews } from "@/core/demo";
import type { AlertRule, NewsEvent, SourceId } from "@/core/types";
const engine = new RuleBasedAnalyzer();
const news = (
  text: string,
  sourceId: SourceId = "WalterBloomberg",
  externalId = "1",
  at = "2026-09-30T10:00:00.000Z",
) => normalize({ text, sourceId, externalId, publishedAt: at });
const event = (text: string) => {
  const item = news(text);
  return makeEvent(item, engine.analyze(item));
};

describe("normalization", () => {
  it("preserves source identity, UTC timestamps and original links", () => {
    const n = news("\u200BUS CPI 3.5%\r\nDetails");
    expect(n.source).toBe("Walter Bloomberg");
    expect(n.headline).toBe("US CPI 3.5%");
    expect(n.body).toContain("\nDetails");
    expect(n.sourceUrl).toBe("https://t.me/WalterBloomberg/1");
  });
  it("rejects invalid timestamps and empty content", () => {
    expect(() => news("hello", "WalterBloomberg", "1", "bad")).toThrow();
    expect(() => news("  ")).toThrow();
  });
});
describe("scoring and interpretation", () => {
  it("scores inflation surprises highly and distinguishes yields from bond prices", () => {
    const a = engine.analyze(news("US CPI 3.5% vs 3.2% expected"));
    expect(a.importanceScore).toBeGreaterThanOrEqual(85);
    expect(a.assets).toContain("GOLD");
    expect(a.direction).toContainEqual({
      asset: "UST2Y",
      direction: "bullish",
      confidence: "medium",
      basis: "yield",
    });
    expect(a.direction.find((d) => d.asset === "NASDAQ")?.direction).toBe("bearish");
  });
  it("handles FinancialJuice actual/estimate syntax", () => {
    expect(
      engine.analyze(news("US CPI YOY 3.5%, EST. 3.2%")).direction.find((d) => d.asset === "DXY")?.direction,
    ).toBe("bullish");
  });
  it("treats lower CPI as dovish and equal values as uncertain", () => {
    expect(
      engine.analyze(news("US CPI 3.1% vs 3.2% expected")).direction.find((d) => d.asset === "NASDAQ")
        ?.direction,
    ).toBe("bullish");
    expect(
      engine
        .analyze(news("US CPI 3.2% vs 3.2% expected"))
        .direction.every((d) => d.direction === "uncertain"),
    ).toBe(true);
  });
  it("does not convert a rumor or negated assertion into a directional trade", () => {
    expect(
      engine
        .analyze(news("Unconfirmed reports: Iran oil facility attack"))
        .direction.every((d) => d.direction === "uncertain"),
    ).toBe(true);
  });
  it("distinguishes US LNG export demand outages from supply freeze-offs", () => {
    expect(engine.analyze(news("Freeport LNG reports production outage")).direction[0].direction).toBe(
      "bearish",
    );
    expect(engine.analyze(news("US natural gas production freeze")).direction[0].direction).toBe("bullish");
  });
  it("keeps irrelevant politics low even with sensational phrasing", () => {
    const a = engine.analyze(news("BREAKING: Senator attends surprise local fundraiser"));
    expect(a.importanceScore).toBeLessThan(65);
    expect(a.isBreaking).toBe(false);
  });
  it.each([
    "NOAA weather model HDD update",
    "ECMWF GFS CDD forecast",
    "Sabine Pass LNG feedgas",
    "EIA Natural Gas Storage +65 Bcf",
    "Henry Hub storage withdrawal",
    "Corpus Christi pipeline outage",
  ])("tags gas-specific driver: %s", (headline) => {
    expect(engine.analyze(news(headline)).assets).toContain("NATGAS");
  });
  it.each([
    "PBOC Gold Reserves",
    "Central Bank Gold Buying",
    "COMEX positioning CFTC",
    "ETF inflows",
    "Silver Industrial Demand solar demand",
  ])("tags metals driver: %s", (headline) => {
    expect(engine.analyze(news(headline)).categories).toContain("METALS");
  });
  it("exposes a bounded score whose components sum to the displayed total", () => {
    for (const raw of demoNews()) {
      const a = engine.analyze(normalize(raw));
      expect(a.importanceScore).toBeGreaterThanOrEqual(0);
      expect(a.importanceScore).toBeLessThanOrEqual(100);
      expect(a.breakdown.reduce((n, b) => n + b.points, 0)).toBe(a.importanceScore);
    }
  });
});
describe("event deduplication", () => {
  it.each([
    ["ISRAEL STRIKES IRANIAN ENERGY FACILITY", "ISRAELI FORCES ATTACK IRAN ENERGY SITE"],
    ["US CPI 3.5% vs 3.2% expected", "US CPI YOY 3.5%, EST. 3.2%"],
    ["OPEC announces surprise production cut", "OPEC+ AGREES UNEXPECTED OUTPUT CUT"],
    ["Explosion reported near Iranian oil facility", "Reports of strike near Iranian energy infrastructure"],
  ])("merges synonymous reports: %s", (a, b) => {
    expect(headlineSimilarity(a, b)).toBeGreaterThanOrEqual(0.7);
  });
  it.each([
    ["US CPI 3.5% vs 3.2% expected", "US CPI 3.4% vs 3.2% expected"],
    ["US CPI 3.5% vs 3.2% expected", "US core CPI 3.5% vs 3.2% expected"],
    ["OPEC production cut", "OPEC production increase"],
    ["Iran oil facility attack", "Iran denies oil facility attack"],
    ["Freeport LNG outage", "Sabine Pass LNG outage"],
    ["US CPI MOM 0.3%", "US CPI YOY 0.3%"],
    ["US CPI preview 3.5%", "US CPI 3.5%"],
  ])("keeps conflicting or different events separate: %s", (a, b) => {
    expect(headlineSimilarity(a, b)).toBeLessThan(0.7);
  });
  it("does not merge identical headlines outside the bounded event window", () => {
    expect(
      findDuplicate(news("OPEC production cut", "FinancialJuice", "2", "2026-09-30T12:00:00.000Z"), [
        event("OPEC production cut"),
      ]),
    ).toBeNull();
  });
  it("raises confidence only for a distinct source, never importance", () => {
    const first = event("ISRAEL STRIKES IRANIAN ENERGY FACILITY");
    const second = news("ISRAELI FORCES ATTACK IRAN ENERGY SITE", "FinancialJuice", "2");
    const merged = makeEvent(second, engine.analyze(second), first, 0.91);
    expect(first.confidence).toBe(58);
    expect(merged.confidence).toBe(88);
    expect(merged.importanceScore).toBe(first.importanceScore);
    const repeated = news(first.headline, "WalterBloomberg", "3");
    expect(makeEvent(repeated, engine.analyze(repeated), first).confidence).toBe(first.confidence);
  });
  it("groups the demo dataset into fewer events and retains every original", () => {
    const events: NewsEvent[] = [];
    for (const raw of demoNews()) {
      const item = normalize(raw),
        duplicate = findDuplicate(item, events);
      const next = makeEvent(item, engine.analyze(item), duplicate?.event, duplicate?.similarity);
      if (duplicate) events.splice(events.indexOf(duplicate.event), 1);
      events.push(next);
    }
    expect(events.length).toBeLessThan(demoNews().length);
    expect(events.reduce((n, e) => n + e.items.length, 0)).toBe(demoNews().length);
    expect(
      events.filter((e) => new Set(e.items.map((i) => i.source)).size === 2).length,
    ).toBeGreaterThanOrEqual(3);
  });
});
describe("alert routing", () => {
  const rule: AlertRule = {
    id: "gold",
    name: "Gold macro",
    asset: "GOLD",
    minimumScore: 80,
    categories: ["INFLATION", "GEOPOLITICS"],
    keywords: ["CPI"],
    channels: ["telegram"],
    enabled: true,
  };
  it("combines asset, score and category constraints, with OR keywords", () => {
    const e = event("US CPI 3.5% vs 3.2% expected");
    expect(matchesRule(e, rule)).toBe(true);
    expect(matchesRule(e, { ...rule, asset: "NATGAS" })).toBe(false);
    expect(matchesRule(e, { ...rule, enabled: false })).toBe(false);
    expect(matchesRule(e, { ...rule, keywords: ["Freeport"] })).toBe(false);
  });
  it("uses configured thresholds and requires opt-in rules for Telegram", () => {
    const e = event("US CPI 3.5% vs 3.2% expected");
    expect(alertChannels(e, { threshold: 100, rules: [rule], keywords: [] })).toEqual(["telegram"]);
    expect(alertChannels(e, { threshold: 80, rules: [], keywords: [] })).toEqual(["browser"]);
  });
  it.each([
    [90, "CRITICAL"],
    [89, "HIGH PRIORITY"],
    [80, "HIGH PRIORITY"],
    [79, "IMPORTANT"],
    [65, "IMPORTANT"],
    [64, "FEED"],
  ])("maps boundary %i", (score, label) => expect(priority(Number(score))).toBe(label));
});
