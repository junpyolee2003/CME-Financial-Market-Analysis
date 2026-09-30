import type { Asset } from "@/core/types";
export const ASSET_PAGES: Record<string, { asset: Asset; title: string; drivers: string[] }> = {
  gold: {
    asset: "GOLD",
    title: "Gold",
    drivers: ["Real Yield", "DXY", "Fed", "Central Bank Buying", "China Demand", "Geopolitics"],
  },
  silver: {
    asset: "SILVER",
    title: "Silver",
    drivers: ["Gold", "Real Yield", "DXY", "Industrial Demand", "China", "Solar Demand"],
  },
  nasdaq: {
    asset: "NASDAQ",
    title: "Nasdaq",
    drivers: ["Fed", "Rates", "Liquidity", "Growth", "Earnings", "Risk Sentiment"],
  },
  wti: {
    asset: "WTI",
    title: "WTI Crude Oil",
    drivers: ["OPEC", "Geopolitics", "Inventories", "China Demand", "Supply"],
  },
  natgas: {
    asset: "NATGAS",
    title: "Natural Gas",
    drivers: ["Weather", "Storage", "LNG", "Production", "Pipeline", "Freeport LNG"],
  },
};
