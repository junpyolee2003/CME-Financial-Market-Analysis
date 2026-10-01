export const ASSETS = [
  "NASDAQ",
  "SP500",
  "DXY",
  "UST2Y",
  "UST10Y",
  "GOLD",
  "SILVER",
  "WTI",
  "BRENT",
  "NATGAS",
  "COPPER",
  "COMMODITIES",
] as const;
export type Asset = (typeof ASSETS)[number];
export const CATEGORIES = [
  "FED",
  "INFLATION",
  "EMPLOYMENT",
  "GROWTH",
  "RATES",
  "BONDS",
  "USD",
  "LIQUIDITY",
  "GEOPOLITICS",
  "CHINA",
  "OPEC",
  "ENERGY",
  "OIL",
  "NATGAS",
  "METALS",
  "GOLD",
  "SILVER",
  "COPPER",
  "EQUITIES",
  "TRADE",
  "TARIFFS",
  "SANCTIONS",
] as const;
export type Category = (typeof CATEGORIES)[number];
export type SourceId = "WalterBloomberg" | "FinancialJuice";
export interface RawNews {
  externalId: string;
  text: string;
  publishedAt: string;
  sourceId: SourceId;
  receivedAt?: string;
}
export interface NormalizedNews {
  id: string;
  externalId: string;
  headline: string;
  body: string;
  source: string;
  sourceId: SourceId;
  sourceUrl: string;
  sourceReliability: number;
  publishedAt: string;
  receivedAt: string;
}
export interface Impact {
  asset: Asset;
  direction: "bullish" | "bearish" | "uncertain";
  confidence: "low" | "medium";
  basis: "price" | "yield";
}
export interface ScoreComponent {
  label: string;
  points: number;
  evidence: string;
}
export interface Analysis {
  macroImportance: number;
  assetRelevance: number;
  breaking: boolean;
  alertScore: number;
  importanceScore: number;
  assets: Asset[];
  categories: Category[];
  countries: string[];
  sentiment: "risk-on" | "risk-off" | "mixed" | "neutral";
  direction: Impact[];
  eventType: string;
  isBreaking: boolean;
  confidence: number;
  summary: string;
  whyItMatters: string;
  transmission: string;
  breakdown: ScoreComponent[];
}
export interface NewsItem extends NormalizedNews, Analysis {
  duplicateGroupId: string;
  similarity: number;
  classifiedAt?: string | null;
  storedAt?: string | null;
  pushedAt?: string | null;
}
export interface NewsEvent extends Analysis {
  sourceCount?: number;
  id: string;
  headline: string;
  publishedAt: string;
  updatedAt: string;
  items: NewsItem[];
}
export interface NewsSource {
  sourceName: string;
  sourceReliability: number;
  fetchNews(): Promise<RawNews[]>;
  normalize(raw: RawNews): NormalizedNews;
}
export interface NewsAnalyzer {
  analyze(item: NormalizedNews): Analysis | Promise<Analysis>;
}
export interface AlertRule {
  id: string;
  name: string;
  asset: Asset | null;
  minimumScore: number;
  categories: Category[];
  keywords: string[];
  channels: ("browser" | "telegram")[];
  enabled: boolean;
}
export interface AlertChannel {
  name: "browser" | "telegram";
  send(event: NewsEvent): Promise<void>;
}
export interface Preferences {
  threshold: number;
  keywords: string[];
  rules: AlertRule[];
}
export interface SourceStatus {
  source: string;
  state: "demo" | "connected" | "unconfigured" | "stale" | "error";
  lastCheck: string | null;
  detail: string;
  resolved?: boolean;
  lastReceivedMessageId?: string | null;
  lastReceivedAt?: string | null;
  latestKnownChannelMessageId?: string | null;
  missingCount?: number | null;
  lastBackfillAt?: string | null;
}
