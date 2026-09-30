import type { Preferences, RawNews } from "./types";
export const DEMO_HEADLINES: Array<[RawNews["sourceId"], string]> = [
  ["WalterBloomberg", "US CPI 3.5% vs 3.2% expected"],
  ["FinancialJuice", "US CPI YOY 3.5%, EST. 3.2%"],
  ["WalterBloomberg", "OPEC announces surprise production cut"],
  ["FinancialJuice", "OPEC+ AGREES UNEXPECTED OUTPUT CUT"],
  ["FinancialJuice", "Explosion reported near Iranian oil facility"],
  ["WalterBloomberg", "Reports of strike near Iranian energy infrastructure"],
  ["FinancialJuice", "EIA natural gas storage +65 Bcf vs +72 expected"],
  ["WalterBloomberg", "Freeport LNG reports production outage"],
  ["FinancialJuice", "China announces new stimulus measures"],
  ["WalterBloomberg", "US imposes new semiconductor export restrictions on China"],
  ["WalterBloomberg", "Powell: Fed may need to cut rates as inflation cools"],
  ["FinancialJuice", "PBOC gold reserves rise as central bank gold buying continues"],
  ["WalterBloomberg", "Silver industrial demand rises on China solar demand"],
  ["FinancialJuice", "Senator attends annual local political fundraiser"],
  ["WalterBloomberg", "ISRAEL STRIKES IRANIAN ENERGY FACILITY"],
  ["FinancialJuice", "ISRAELI FORCES ATTACK IRAN ENERGY SITE"],
];
export function demoNews(now = Date.now()): RawNews[] {
  return DEMO_HEADLINES.map(([sourceId, text], i) => ({
    sourceId,
    text,
    externalId: `demo-${i}`,
    publishedAt: new Date(now - (DEMO_HEADLINES.length - i) * 42000).toISOString(),
  }));
}
export const DEFAULT_PREFERENCES: Preferences = {
  threshold: 80,
  keywords: ["Powell", "Iran", "Hormuz", "OPEC", "Freeport LNG", "tariff"],
  rules: [],
};
