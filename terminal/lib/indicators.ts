// Deterministic trailing calculations; no forecast fitting or synthetic bars.
export type Bar = {
  event_time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number | null;
};
export const INDICATORS = [
  "SMA",
  "EMA",
  "RSI",
  "MACD",
  "Stochastic",
  "ROC",
  "Momentum",
  "Bollinger",
  "ATR",
  "Volatility",
  "Volume",
  "RelativeVolume",
  "OBV",
];
const avg = (x: number[]) => x.reduce((a, b) => a + b, 0) / x.length;
const ema = (x: number[], n: number) => {
  let last = x[0];
  return x.map((v) => (last = (v * 2) / (n + 1) + last * (1 - 2 / (n + 1))));
};
export function indicators(
  bars: Bar[],
  name: string,
  parameters: Record<string, number> = {},
): { name: string; values: (number | null)[] }[] {
  const period = Math.max(
    2,
    Math.floor(
      parameters.period ??
        (name === "Volatility"
          ? 21
          : name === "SMA" ||
              name === "EMA" ||
              name === "Bollinger" ||
              name === "RelativeVolume"
            ? 20
            : 14),
    ),
  );
  const c = bars.map((b) => b.close),
    fast = ema(c, Math.max(2, Math.floor(parameters.fast ?? 12))),
    slow = ema(c, Math.max(3, Math.floor(parameters.slow ?? 26)));
  let obv = 0;
  const series = (n: string, v: (number | null)[]) => ({ name: n, values: v });
  const rolling = (n: number, fn: (i: number) => number) =>
    c.map((_, i) => (i < n - 1 ? null : fn(i)));
  if (name === "EMA") return [series(name, ema(c, period))];
  if (name === "SMA")
    return [
      series(
        name,
        rolling(period, (i) => avg(c.slice(i - period + 1, i + 1))),
      ),
    ];
  if (name === "MACD") {
    const m = fast.map((v, i) => v - slow[i]);
    const signal = ema(m, Math.max(2, Math.floor(parameters.signal ?? 9)));
    return [
      series("MACD", m),
      series("Signal", signal),
      series("Histogram", m.map((value, i) => value - signal[i])),
    ];
  }
  if (name === "RelativeVolume")
    return [
      series(
        name,
        bars.map((b, i) => {
          const w = bars.slice(i - period + 1, i + 1).map((x) => x.volume);
          if (i < period - 1 || w.some((x) => x === null)) return null;
          const m = avg(w as number[]);
          return m ? b.volume! / m : null;
        }),
      ),
    ];
  if (name === "Volume")
    return [
      series(
        name,
        bars.map((b) => b.volume),
      ),
    ];
  if (name === "OBV")
    return [
      series(
        name,
        bars.map((b, i) => {
          if (b.volume === null) return null;
          if (i) obv += Math.sign(c[i] - c[i - 1]) * b.volume;
          return obv;
        }),
      ),
    ];
  if (name === "Bollinger") {
    const mid = rolling(period, (i) => avg(c.slice(i - period + 1, i + 1)));
    const sd = rolling(period, (i) =>
      Math.sqrt(
        avg(c.slice(i - period + 1, i + 1).map((v) => (v - mid[i]!) ** 2)),
      ),
    );
    return [
      series("Middle", mid),
      series(
        "Upper",
        mid.map((v, i) => (v === null ? null : v + 2 * sd[i]!)),
      ),
      series(
        "Lower",
        mid.map((v, i) => (v === null ? null : v - 2 * sd[i]!)),
      ),
    ];
  }
  return [
    series(
      name,
      rolling(period + 1, (i) => {
        if (name === "Momentum") return c[i] - c[i - period];
        if (name === "ROC") return (c[i] / c[i - period] - 1) * 100;
        if (name === "RSI") {
          const d = c
            .slice(i - period, i)
            .map((v, j) => c[i - period + 1 + j] - v);
          const up = avg(d.map((v) => Math.max(0, v))),
            down = avg(d.map((v) => Math.max(0, -v)));
          return down === 0
            ? up === 0
              ? 50
              : 100
            : 100 - 100 / (1 + up / down);
        }
        if (name === "Stochastic") {
          const w = bars.slice(i - period + 1, i + 1),
            lo = Math.min(...w.map((b) => b.low)),
            hi = Math.max(...w.map((b) => b.high));
          return hi === lo ? 50 : ((c[i] - lo) / (hi - lo)) * 100;
        }
        if (name === "ATR")
          return avg(
            bars
              .slice(i - period + 1, i + 1)
              .map((b, j) =>
                Math.max(
                  b.high - b.low,
                  Math.abs(b.high - c[i - period + j]),
                  Math.abs(b.low - c[i - period + j]),
                ),
              ),
          );
        const r = c
            .slice(i - period, i)
            .map((v, j) => Math.log(c[i - period + 1 + j] / v)),
          m = avg(r);
        return Math.sqrt(avg(r.map((v) => (v - m) ** 2)) * 252) * 100;
      }),
    ),
  ];
}
