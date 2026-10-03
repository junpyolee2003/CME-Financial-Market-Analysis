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
): { name: string; values: (number | null)[] }[] {
  const c = bars.map((b) => b.close),
    fast = ema(c, 12),
    slow = ema(c, 26);
  let obv = 0;
  const series = (n: string, v: (number | null)[]) => ({ name: n, values: v });
  const rolling = (n: number, fn: (i: number) => number) =>
    c.map((_, i) => (i < n - 1 ? null : fn(i)));
  if (name === "EMA") return [series(name, ema(c, 20))];
  if (name === "SMA")
    return [
      series(
        name,
        rolling(20, (i) => avg(c.slice(i - 19, i + 1))),
      ),
    ];
  if (name === "MACD") {
    const m = fast.map((v, i) => v - slow[i]);
    return [series("MACD", m), series("Signal", ema(m, 9))];
  }
  if (name === "RelativeVolume")
    return [
      series(
        name,
        bars.map((b, i) => {
          const w = bars.slice(i - 19, i + 1).map((x) => x.volume);
          if (i < 19 || w.some((x) => x === null)) return null;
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
    const mid = rolling(20, (i) => avg(c.slice(i - 19, i + 1)));
    const sd = rolling(20, (i) =>
      Math.sqrt(avg(c.slice(i - 19, i + 1).map((v) => (v - mid[i]!) ** 2))),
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
      rolling(name === "Volatility" ? 21 : 15, (i) => {
        if (name === "Momentum") return c[i] - c[i - 14];
        if (name === "ROC") return (c[i] / c[i - 14] - 1) * 100;
        if (name === "RSI") {
          const d = c.slice(i - 14, i).map((v, j) => c[i - 13 + j] - v);
          const up = avg(d.map((v) => Math.max(0, v))),
            down = avg(d.map((v) => Math.max(0, -v)));
          return down === 0
            ? up === 0
              ? 50
              : 100
            : 100 - 100 / (1 + up / down);
        }
        if (name === "Stochastic") {
          const w = bars.slice(i - 13, i + 1),
            lo = Math.min(...w.map((b) => b.low)),
            hi = Math.max(...w.map((b) => b.high));
          return hi === lo ? 50 : ((c[i] - lo) / (hi - lo)) * 100;
        }
        if (name === "ATR")
          return avg(
            bars
              .slice(i - 13, i + 1)
              .map((b, j) =>
                Math.max(
                  b.high - b.low,
                  Math.abs(b.high - c[i - 14 + j]),
                  Math.abs(b.low - c[i - 14 + j]),
                ),
              ),
          );
        const r = c.slice(i - 20, i).map((v, j) => Math.log(c[i - 19 + j] / v)),
          m = avg(r);
        return Math.sqrt(avg(r.map((v) => (v - m) ** 2)) * 252) * 100;
      }),
    ),
  ];
}
