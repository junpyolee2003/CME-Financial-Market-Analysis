import type { SourceId } from "@/core/types";
export const SOURCES: Record<SourceId, { name: string; reliability: number; url: string }> = {
  WalterBloomberg: { name: "Walter Bloomberg", reliability: 78, url: "https://t.me/s/WalterBloomberg" },
  FinancialJuice: { name: "FinancialJuice", reliability: 78, url: "https://t.me/s/FinancialJuice" },
};
