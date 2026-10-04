import React from "react";
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  defaultPreferences,
  migrate,
  normalizePreferences,
  validateImport,
  type AlertRule,
} from "@/lib/preferences";
import {
  evaluateAlerts,
  journalAnalytics,
  portfolioSummary,
  shouldTrigger,
} from "@/lib/workstation";
import { indicators } from "@/lib/indicators";
import { ForecastRange } from "@/components/asset-workspace";
import {
  AlertCenterTool,
  JournalTool,
  LayoutTool,
  PlaybookTool,
  PortfolioTool,
  ScenarioTool,
  SettingsTool,
  WatchlistTool,
} from "@/components/workstation-tools";

const rule = (overrides: Partial<AlertRule> = {}): AlertRule => ({
  id: "rule-1",
  name: "fixture",
  type: "PRICE",
  condition: "ABOVE",
  asset: "NQ",
  threshold: 100,
  enabled: true,
  repeating: true,
  cooldownMinutes: 60,
  createdAt: "2026-10-01T00:00:00Z",
  ...overrides,
});

describe("Pass B workstation contracts", () => {
  it("normalizes malformed v2 state and migrates legacy state safely", () => {
    const malformed = normalizePreferences({
      version: 2,
      watchlists: "bad",
      chart: { panes: "bad", indicators: null },
      alerts: { rules: "bad", channels: null },
      portfolio: { positions: "bad" },
    });
    expect(malformed.version).toBe(2);
    expect(malformed.watchlists.length).toBeGreaterThan(0);
    expect(malformed.chart.panes).toEqual(["NQ_CONTINUOUS_RESEARCH"]);
    expect(malformed.alerts.rules).toEqual([]);
    expect(migrate({ watchlist: ["NG"] }).watchlists[3].assets).toEqual(["NG"]);
    expect(() =>
      validateImport(JSON.stringify({ version: 2, api_key: "forbidden" })),
    ).toThrow(/비밀정보/);
  });

  it("honors alert master/category/cooldown and rejects auxiliary prices", () => {
    const preferences = defaultPreferences();
    preferences.alerts.rules = [rule()];
    expect(
      shouldTrigger(rule(), {
        now: "2026-10-03T00:00:00Z",
        exactPrices: { NQ: null },
        auxiliaryPrices: { NQ: 999 },
      }).reason,
    ).toBe("EXACT_CME_PRICE_UNAVAILABLE_AUXILIARY_REJECTED");
    preferences.alerts.master = false;
    expect(evaluateAlerts(preferences, { now: "2026-10-03T00:00:00Z" })).toEqual([]);
    preferences.alerts.master = true;
    preferences.alerts.categories.PRICE = false;
    expect(
      evaluateAlerts(preferences, {
        now: "2026-10-03T00:00:00Z",
        exactPrices: { NQ: 101 },
      }),
    ).toEqual([]);
    preferences.alerts.categories.PRICE = true;
    preferences.alerts.rules[0].lastTriggeredAt = "2026-10-03T00:00:00Z";
    expect(
      evaluateAlerts(preferences, {
        now: "2026-10-03T00:30:00Z",
        exactPrices: { NQ: 101 },
      }),
    ).toEqual([]);
  });

  it("detects governed strategy blocker transitions and verified event lead time", () => {
    expect(
      shouldTrigger(rule({ type: "STRATEGY", condition: "BLOCKER_ADDED" }), {
        now: "2026-10-03T00:00:00Z",
        strategy: { NQ: { blocker_reasons: ["QUOTE_REQUIRED"] } },
        previousStrategy: { NQ: { blocker_reasons: [] } },
      }).triggered,
    ).toBe(true);
    expect(
      shouldTrigger(
        rule({
          type: "EVENT",
          condition: "CPI",
          importance: "HIGH",
          leadMinutes: 120,
        }),
        {
          now: "2026-10-03T00:00:00Z",
          events: [
            {
              event_id: "cpi",
              title_ko: "소비자물가",
              event_subtype: "CPI",
              importance: "HIGH",
              scheduled_at: "2026-10-03T01:00:00Z",
              scheduled_date: "2026-10-03",
              affected_assets: ["NQ"],
            },
          ],
        },
      ).triggered,
    ).toBe(true);
  });

  it("calculates only with verified contract inputs and keeps frozen risk caps", () => {
    const position = {
      id: "p1",
      asset: "NQ" as const,
      micro: false,
      direction: "LONG" as const,
      entryPrice: 100,
      quantity: 2,
      stop: 95,
      openedAt: "2026-10-03T00:00:00Z",
      notes: "",
      sourceRole: "USER_INPUT" as const,
    };
    const blocked = portfolioSummary(100_000, [position]);
    expect(blocked.positions[0].totalTradeRisk).toBeNull();
    expect(blocked.totalRiskFraction).toBeNull();
    const available = portfolioSummary(
      100_000,
      [position],
      { NQ: 110 },
      { NQ: 20 },
    );
    expect(available.positions[0].totalTradeRisk).toBe(200);
    expect(available.positions[0].unrealizedPnl).toBe(400);
    expect(available.policy).toEqual({ perTrade: 0.005, portfolio: 0.02, cluster: 0.01 });
  });

  it("keeps journal analytics limited to closed user trades", () => {
    const preferences = defaultPreferences();
    preferences.journal = [
      {
        id: "j1",
        createdAt: "2026-10-01T00:00:00Z",
        asset: "NQ",
        micro: false,
        direction: "LONG",
        thesis: "fixture",
        invalidation: "fixture",
        tags: ["late"],
        archived: false,
        snapshot: Object.freeze({ frozenResearchPnl: 999999 }),
        exit: {
          at: "2026-10-02T00:00:00Z",
          reason: "TARGET",
          realizedPnl: 100,
          adheredToPlan: true,
          note: "",
        },
      },
    ];
    const analytics = journalAnalytics(preferences.journal);
    expect(analytics.tradeCount).toBe(1);
    expect(analytics.expectancy).toBe(100);
    expect(analytics.sourceRole).toContain("USER_TRADE");
  });

  it("supports simultaneous parameterized indicators", () => {
    const bars = Array.from({ length: 40 }, (_, index) => ({
      event_time: `2024-02-${String((index % 28) + 1).padStart(2, "0")}T${String(Math.floor(index / 28)).padStart(2, "0")}:00:00Z`,
      open: index + 1,
      high: index + 2,
      low: index,
      close: index + 1,
      volume: 100 + index,
    }));
    expect(indicators(bars, "SMA", { period: 5 })[0].values[4]).toBe(3);
    expect(indicators(bars, "EMA", { period: 10 })[0].values[9]).not.toBeNull();
    expect(indicators(bars, "RSI", { period: 14 })[0].values[39]).toBe(100);
  });

  it("renders all auxiliary workflows without adding primary workspaces", () => {
    const html = renderToStaticMarkup(
      <>
        <WatchlistTool />
        <AlertCenterTool />
        <PlaybookTool />
        <ScenarioTool />
        <PortfolioTool />
        <JournalTool />
        <LayoutTool />
        <SettingsTool />
      </>,
    );
    for (const text of [
      "전체 알림 ON/OFF",
      "연구 관점",
      "실행 준비 상태",
      "실행 전 반드시 확인할 사항",
      "인과 확률이 아닙니다",
      "검증 계약 승수",
      "불변 스냅샷",
      "상품별 레이아웃",
      "사용자 설정 v2",
    ])
      expect(html).toContain(text);
    expect(html).not.toMatch(/A\+|90점|종합점수:/);
  });

  it("renders frozen forecast and strategy levels only in return space", () => {
    const forecast = JSON.parse(
      readFileSync("../analysis/modeling/part6c/dashboard_model_contract.json", "utf8"),
    ).assets[0];
    const strategy = JSON.parse(
      readFileSync("../analysis/strategy/part7/current_strategy_snapshot.json", "utf8"),
    ).assets[0];
    const html = renderToStaticMarkup(
      <ForecastRange forecast={forecast} strategy={strategy} />,
    );
    expect(html).toContain("수익률 공간 전망");
    expect(html).toContain("현재 계약 가격 차트에 투영하지 않습니다");
    expect(html).toContain("손절");
  });

  it("keeps shortcut input safety and all exports wired to real handlers", () => {
    const shell = readFileSync("components/terminal-shell.tsx", "utf8");
    const tools = readFileSync("components/workstation-tools.tsx", "utf8");
    expect(shell).toContain('[contenteditable=true]');
    expect(shell).toContain('target.matches("input,textarea,select');
    expect(shell).toContain('event.ctrlKey || event.metaKey');
    expect(shell).toContain('event.key.toLowerCase() === "k"');
    for (const handler of ["exportJson", "exportCsv", "copyJson", "printReport"])
      expect(tools).toContain(handler);
    const workstation = readFileSync("lib/workstation.ts", "utf8");
    expect(workstation).toContain("host.appendChild(a)");
    expect(workstation).toContain("window.setTimeout(() => URL.revokeObjectURL(url)");
    expect(workstation).toContain('document.execCommand?.("copy")');
    expect(workstation).toContain("printViaIframe");
    expect(workstation).toContain("CME 모의투자 포트폴리오 리스크 요약");
    expect(workstation).toContain("summary-grid");
    expect(workstation).toContain("renderReportTable");
    expect(workstation).toContain("REPORT_MAX_DEPTH = 3");
    expect(workstation).toContain("REPORT_MAX_ROWS = 12");
    expect(workstation).toContain("전체 상세 데이터는 JSON 내보내기에서 확인하세요.");
    for (const template of [
      "tradePlaybookBody",
      "scenarioBody",
      "eventNoteBody",
      "dailyBriefBody",
      "weeklyStrategyBody",
      "portfolioBody",
      "renderKnownReportBody",
    ])
      expect(workstation).toContain(template);
    expect(workstation).toContain("상품별 핵심 신호");
    expect(workstation).toContain("현재 확인 항목");
    expect(workstation).toContain("검증된 이벤트");
    expect(workstation).toContain("renderKnownReportBody(name, payload) ?? renderReportValue(payload)");
    expect(workstation).not.toContain("<pre>");
    expect(tools).toContain("assetSummaries");
    expect(tools).toContain("currentPlaybook");
    expect(tools).not.toContain('"Trade Playbook Report": bundle');
    const presentation = readFileSync("lib/presentation.ts", "utf8");
    for (const label of [
      "확인된 위험액",
      "총 위험 비중",
      "자산군별 위험",
      "동일 방향 포지션",
      "데이터 구분",
      "기술적 분석",
      "펀더멘털",
    ])
      expect(presentation).toContain(label);
    expect(tools).toContain("JSON 다운로드를 시작했습니다.");
    expect(tools).toContain("PDF 저장은 인쇄 창에서 선택하세요.");
    expect(tools).toContain("PNG 위치 안내");
  });
});
