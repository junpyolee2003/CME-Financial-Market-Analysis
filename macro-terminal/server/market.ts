export interface MarketQuote {
  symbol: string;
  label: string;
  value: number;
  change: number;
  unit: string;
  observedAt: string;
  isMock: boolean;
  provider: string;
}
export interface MarketDataProvider {
  name: string;
  getSnapshot(): Promise<MarketQuote[]>;
}
export class MockMarketDataProvider implements MarketDataProvider {
  name = "Illustrative snapshot";
  async getSnapshot(): Promise<MarketQuote[]> {
    return [
      ["DXY", "US Dollar Index", 104.28, 0.18, ""],
      ["UST10Y", "US 10Y Yield", 4.32, 0.04, "%"],
      ["UST2Y", "US 2Y Yield", 4.71, 0.06, "%"],
      ["GOLD", "Gold", 2348.6, 0.72, "$"],
      ["WTI", "WTI Crude", 82.34, 1.28, "$"],
      ["NASDAQ", "Nasdaq Futures", 18426.5, -0.38, ""],
      ["VIX", "Volatility Index", 16.42, 2.14, ""],
      ["MOVE", "Bond Volatility", 98.6, 1.12, ""],
    ].map(([symbol, label, value, change, unit]) => ({
      symbol: String(symbol),
      label: String(label),
      value: Number(value),
      change: Number(change),
      unit: String(unit),
      observedAt: "2024-04-15T14:30:00.000Z",
      isMock: true,
      provider: this.name,
    }));
  }
}
export const marketProvider: MarketDataProvider = new MockMarketDataProvider();
