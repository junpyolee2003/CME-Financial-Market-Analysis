import type {
  AlertRule,
  JournalEntry,
  NotificationRecord,
  Position,
  UserPreferences,
} from "./preferences";
import { indicators, type Bar } from "./indicators";

export const RISK_POLICY = {
  perTrade: 0.005,
  portfolio: 0.02,
  cluster: 0.01,
} as const;
export const CLUSTERS: Record<string, string[]> = {
  EQUITY_INDEX: ["NQ"],
  METALS: ["GC", "SI"],
  ENERGY: ["CL", "NG"],
};

export type AlertContext = {
  now: string;
  exactPrices?: Record<string, number | null>;
  auxiliaryPrices?: Record<string, number | null>;
  indicators?: Record<string, number | null>;
  indicatorPrevious?: Record<string, number | null>;
  strategy?: Record<string, unknown>;
  previousStrategy?: Record<string, unknown>;
  providerStates?: Record<string, string>;
  previousProviderStates?: Record<string, string>;
  events?: {
    event_id: string;
    title_ko: string;
    event_subtype: string;
    importance: string;
    scheduled_at?: string | null;
    scheduled_date: string;
    affected_assets: string[];
  }[];
  portfolioRiskFraction?: number;
  openPositionAssets?: string[];
};

export function buildTechnicalIndicatorContext(
  series: Record<string, Bar[]>,
): {
  indicators: Record<string, number | null>;
  indicatorPrevious: Record<string, number | null>;
} {
  const current: Record<string, number | null> = {};
  const previous: Record<string, number | null> = {};
  for (const [key, bars] of Object.entries(series)) {
    if (!/:(1D|1W)$/.test(key) || bars.length < 2) continue;
    const output = [
      ...indicators(bars, "RSI"),
      ...indicators(bars, "MACD"),
      ...indicators(bars, "SMA"),
      ...indicators(bars, "Bollinger"),
    ];
    const aliases: Record<string, string> = {
      Signal: "MACD_SIGNAL",
      Middle: "BOLLINGER_MIDDLE",
      Upper: "BOLLINGER_UPPER",
      Lower: "BOLLINGER_LOWER",
    };
    for (const item of output) {
      const name = aliases[item.name] ?? item.name.toUpperCase();
      current[`${key}:${name}`] = item.values.at(-1) ?? null;
      previous[`${key}:${name}`] = item.values.at(-2) ?? null;
    }
    current[`${key}:CLOSE`] = bars.at(-1)?.close ?? null;
    previous[`${key}:CLOSE`] = bars.at(-2)?.close ?? null;
  }
  return { indicators: current, indicatorPrevious: previous };
}

function kstDate(value: string): string {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Seoul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date(value));
  const get = (type: string) => parts.find((part) => part.type === type)?.value;
  return `${get("year")}-${get("month")}-${get("day")}`;
}

function dateDistance(from: string, to: string): number {
  const [fy, fm, fd] = from.split("-").map(Number);
  const [ty, tm, td] = to.split("-").map(Number);
  return Math.round(
    (Date.UTC(ty, tm - 1, td) - Date.UTC(fy, fm - 1, fd)) / 86_400_000,
  );
}

export function canCreatePriceRule(
  asset: string,
  exactPrices: AlertContext["exactPrices"],
): boolean {
  return typeof exactPrices?.[asset] === "number";
}
export function shouldTrigger(
  rule: AlertRule,
  context: AlertContext,
  priorValue?: number,
): { triggered: boolean; reason: string } {
  if (!rule.enabled) return { triggered: false, reason: "RULE_DISABLED" };
  if (rule.activeStart && rule.activeEnd) {
    const clock = context.now.slice(11, 16);
    if (clock < rule.activeStart || clock > rule.activeEnd)
      return { triggered: false, reason: "OUTSIDE_ACTIVE_WINDOW" };
  }
  const current = context.exactPrices?.[rule.asset ?? ""];
  if (rule.type === "PRICE") {
    if (typeof current !== "number")
      return {
        triggered: false,
        reason: "EXACT_CME_PRICE_UNAVAILABLE_AUXILIARY_REJECTED",
      };
    const t = rule.threshold;
    if (typeof t !== "number")
      return { triggered: false, reason: "THRESHOLD_REQUIRED" };
    const hit =
      rule.condition === "ABOVE"
        ? current > t
        : rule.condition === "BELOW"
          ? current < t
          : rule.condition === "CROSSES_ABOVE"
            ? typeof priorValue === "number" && priorValue <= t && current > t
            : typeof priorValue === "number" && priorValue >= t && current < t;
    return {
      triggered: hit,
      reason: hit ? "EXACT_PRICE_RULE_MATCH" : "NO_MATCH",
    };
  }
  if (rule.type === "TECHNICAL") {
    const key = `${rule.asset}:${rule.timeframe ?? "1D"}`;
    const value = (name: string) => context.indicators?.[`${key}:${name}`];
    const prior = (name: string) => context.indicatorPrevious?.[`${key}:${name}`];
    let hit: boolean | null = null;
    if (rule.condition === "RSI_ABOVE" || rule.condition === "RSI_BELOW") {
      const rsi = value("RSI");
      if (typeof rsi === "number" && typeof rule.threshold === "number")
        hit = rule.condition.endsWith("ABOVE") ? rsi > rule.threshold : rsi < rule.threshold;
    } else if (rule.condition === "MACD_CROSSOVER") {
      const macd = value("MACD"), signal = value("MACD_SIGNAL");
      const oldMacd = prior("MACD"), oldSignal = prior("MACD_SIGNAL");
      if ([macd, signal, oldMacd, oldSignal].every((item) => typeof item === "number"))
        hit = oldMacd! <= oldSignal! && macd! > signal!;
    } else if (rule.condition === "SMA_CROSSOVER") {
      const close = value("CLOSE"), sma = value("SMA");
      const oldClose = prior("CLOSE"), oldSma = prior("SMA");
      if ([close, sma, oldClose, oldSma].every((item) => typeof item === "number"))
        hit = oldClose! <= oldSma! && close! > sma!;
    } else if (rule.condition.startsWith("BOLLINGER_")) {
      const close = value("CLOSE");
      const band = value(rule.condition.endsWith("ABOVE") ? "BOLLINGER_UPPER" : "BOLLINGER_LOWER");
      if (typeof close === "number" && typeof band === "number")
        hit = rule.condition.endsWith("ABOVE") ? close > band : close < band;
    }
    if (hit === null)
      return {
        triggered: false,
        reason: "AVAILABLE_TIMEFRAME_INDICATOR_REQUIRED",
      };
    return {
      triggered: hit,
      reason: hit ? "TECHNICAL_RULE_MATCH" : "NO_MATCH",
    };
  }
  if (rule.type === "STRATEGY") {
    const currentStrategy =
      (context.strategy?.[rule.asset ?? ""] as Record<string, unknown>) ??
      context.strategy;
    const previousStrategy =
      (context.previousStrategy?.[rule.asset ?? ""] as Record<
        string,
        unknown
      >) ?? context.previousStrategy;
    if (!previousStrategy)
      return { triggered: false, reason: "BASELINE_CAPTURED" };
    const key = rule.condition.startsWith("BLOCKER_")
      ? "blocker_reasons"
      : rule.condition.toLowerCase();
    const currentValue = currentStrategy?.[key];
    const priorValue = previousStrategy?.[key];
    const currentBlockers = Array.isArray(currentValue) ? currentValue : [];
    const priorBlockers = Array.isArray(priorValue) ? priorValue : [];
    const hit =
      rule.condition === "BLOCKER_ADDED"
        ? currentBlockers.some((item) => !priorBlockers.includes(item))
        : rule.condition === "BLOCKER_REMOVED"
          ? priorBlockers.some((item) => !currentBlockers.includes(item))
          : JSON.stringify(currentValue) !== JSON.stringify(priorValue);
    return {
      triggered: hit,
      reason: hit ? "GOVERNED_STATE_CHANGED" : "NO_CHANGE",
    };
  }
  if (rule.type === "PORTFOLIO" && rule.condition === "HIGH_EVENT") {
    const assets = context.openPositionAssets ?? [];
    const now = Date.parse(context.now);
    let dateOnly = false;
    const hit = context.events?.some((event) => {
      const relevant =
        event.importance === "HIGH" &&
        event.affected_assets.some((asset) => assets.includes(asset));
      if (!relevant) return false;
      if (event.scheduled_at) {
        const stamp = Date.parse(event.scheduled_at);
        return stamp >= now && stamp - now <= (rule.leadMinutes ?? 1440) * 60_000;
      }
      const days = dateDistance(kstDate(context.now), event.scheduled_date);
      dateOnly = days >= 0 && days <= (rule.dateLeadDays ?? 1);
      return dateOnly;
    });
    return {
      triggered: Boolean(hit),
      reason: hit
        ? dateOnly
          ? "DATE_ONLY_VERIFIED_EVENT_WINDOW_TIME_UNKNOWN"
          : "HIGH_EVENT_AFFECTS_OPEN_POSITION"
        : "NO_MATCH",
    };
  }
  if (rule.type === "DATA_HEALTH") {
    const provider = rule.asset ?? "";
    const currentState = context.providerStates?.[provider],
      previous = context.previousProviderStates?.[provider];
    const hit =
      rule.condition === "RECOVERED"
        ? previous && previous !== "SUCCESS" && currentState === "SUCCESS"
        : rule.condition === "STALE"
          ? currentState === "STALE"
          : previous !== currentState && currentState !== "SUCCESS";
    return {
      triggered: Boolean(hit),
      reason: hit ? "PROVIDER_HEALTH_TRANSITION" : "NO_CHANGE",
    };
  }
  if (rule.type === "EVENT") {
    const lead = (rule.leadMinutes ?? 0) * 60_000,
      now = Date.parse(context.now);
    let dateOnly = false;
    const hit = context.events?.some((e) => {
      if (rule.asset && !e.affected_assets.includes(rule.asset)) return false;
      if (rule.importance && e.importance !== rule.importance) return false;
      if (
        rule.condition !== "ANY_VERIFIED" &&
        !e.event_subtype.includes(rule.condition)
      )
        return false;
      if (e.scheduled_at) {
        const stamp = Date.parse(e.scheduled_at);
        return stamp >= now && stamp - now <= lead;
      }
      const days = dateDistance(kstDate(context.now), e.scheduled_date);
      dateOnly = days >= 0 && days <= (rule.dateLeadDays ?? 1);
      return dateOnly;
    });
    return {
      triggered: Boolean(hit),
      reason: hit
        ? dateOnly
          ? "DATE_ONLY_VERIFIED_EVENT_WINDOW_TIME_UNKNOWN"
          : "VERIFIED_EVENT_LEAD_WINDOW"
        : "NO_MATCH",
    };
  }
  const limit =
    rule.condition === "PER_TRADE"
      ? RISK_POLICY.perTrade
      : rule.condition === "CLUSTER"
        ? RISK_POLICY.cluster
        : RISK_POLICY.portfolio;
  const hit =
    typeof context.portfolioRiskFraction === "number" &&
    context.portfolioRiskFraction >= limit;
  return {
    triggered: hit,
    reason: hit ? "FROZEN_RISK_CAP_APPROACHED_OR_EXCEEDED" : "NO_MATCH",
  };
}

export function evaluateAlerts(
  preferences: UserPreferences,
  context: AlertContext,
): NotificationRecord[] {
  if (!preferences.alerts.master) return [];
  const now = Date.parse(context.now);
  return preferences.alerts.rules.flatMap((rule) => {
    if (
      !preferences.alerts.categories[rule.type] ||
      (rule.asset && preferences.alerts.assets[rule.asset] === false)
    )
      return [];
    const last = rule.lastTriggeredAt ? Date.parse(rule.lastTriggeredAt) : 0;
    if (last && now - last < rule.cooldownMinutes * 60_000) return [];
    if (
      !rule.repeating &&
      preferences.alerts.history.some((x) => x.ruleId === rule.id)
    )
      return [];
    const outcome = shouldTrigger(rule, context);
    return outcome.triggered
      ? [
          {
            id: crypto.randomUUID(),
            ruleId: rule.id,
            title: rule.name,
            message: outcome.reason,
            triggeredAt: context.now,
            read: false,
            source: rule.type,
          },
        ]
      : [];
  });
}

export function portfolioSummary(
  equity: number | undefined,
  positions: Position[],
  exactPrices: Record<string, number | null> = {},
  verifiedMultipliers: Record<string, number | null> = {},
) {
  const enriched = positions.map((p) => {
    const multiplier =
      verifiedMultipliers[p.micro ? `M${p.asset}` : p.asset] ?? null;
    const price = exactPrices[p.asset] ?? null;
    const stopDistance =
      typeof p.stop === "number" ? Math.abs(p.entryPrice - p.stop) : null;
    const risk =
      multiplier !== null && stopDistance !== null
        ? stopDistance * multiplier * p.quantity
        : null;
    const pnl =
      multiplier !== null && price !== null
        ? (price - p.entryPrice) *
          multiplier *
          p.quantity *
          (p.direction === "LONG" ? 1 : -1)
        : null;
    return {
      ...p,
      verifiedMultiplier: multiplier,
      exactReferencePrice: price,
      totalTradeRisk: risk,
      unrealizedPnl: pnl,
      accountRiskFraction: risk !== null && equity ? risk / equity : null,
      calculationStatus:
        multiplier === null
          ? "VERIFIED_CONTRACT_SPEC_REQUIRED"
          : price === null
            ? "EXACT_REFERENCE_PRICE_REQUIRED_FOR_PNL"
            : "AVAILABLE",
    };
  });
  const knownRisk = enriched.reduce(
    (sum, p) => sum + (p.totalTradeRisk ?? 0),
    0,
  );
  const clusters = Object.fromEntries(
    Object.entries(CLUSTERS).map(([name, assets]) => {
      const rows = enriched.filter((p) => assets.includes(p.asset));
      const risk = rows.reduce((sum, p) => sum + (p.totalTradeRisk ?? 0), 0);
      return [
        name,
        {
          risk: rows.some((p) => p.totalTradeRisk === null) ? null : risk,
          fraction:
            equity && rows.every((p) => p.totalTradeRisk !== null)
              ? risk / equity
              : null,
          sameDirection:
            rows.length > 1 && new Set(rows.map((p) => p.direction)).size === 1,
        },
      ];
    }),
  );
  return {
    positions: enriched,
    knownRisk,
    totalRiskFraction:
      equity && enriched.every((p) => p.totalTradeRisk !== null)
        ? knownRisk / equity
        : null,
    clusters,
    policy: RISK_POLICY,
    sourceRole: "USER_INPUT_WITH_VERIFIED_SPEC_ONLY_CALCULATIONS",
  };
}

export function journalAnalytics(entries: JournalEntry[]) {
  const closed = entries.filter(
    (e) => !e.archived && e.exit && typeof e.exit.realizedPnl === "number",
  );
  const wins = closed.filter((e) => e.exit!.realizedPnl! > 0),
    losses = closed.filter((e) => e.exit!.realizedPnl! < 0);
  const avg = (x: JournalEntry[]) =>
    x.length
      ? x.reduce((s, e) => s + e.exit!.realizedPnl!, 0) / x.length
      : null;
  const tags: Record<string, number> = {};
  closed.forEach((e) =>
    e.tags.forEach((tag) => {
      tags[tag] = (tags[tag] ?? 0) + 1;
    }),
  );
  return {
    tradeCount: closed.length,
    winRate: closed.length ? wins.length / closed.length : null,
    averageWin: avg(wins),
    averageLoss: avg(losses),
    expectancy: closed.length
      ? closed.reduce((s, e) => s + e.exit!.realizedPnl!, 0) / closed.length
      : null,
    planAdherenceRate: closed.length
      ? closed.filter((e) => e.exit!.adheredToPlan).length / closed.length
      : null,
    recurringMistakeTags: Object.entries(tags).sort((a, b) => b[1] - a[1]),
    byAsset: Object.fromEntries(
      [...new Set(closed.map((entry) => entry.asset))].map((asset) => [
        asset,
        closed.filter((entry) => entry.asset === asset).length,
      ]),
    ),
    byDirection: Object.fromEntries(
      ["LONG", "SHORT"].map((direction) => [
        direction,
        closed.filter((entry) => entry.direction === direction).length,
      ]),
    ),
    contextAnalyticsStatus:
      "SNAPSHOT_CONTEXT_RETAINED; no user trade is merged with model OOS P&L",
    sourceRole: "USER_TRADE_ANALYTICS_ONLY_NOT_MODEL_OOS",
  };
}

export function downloadBlob(
  name: string,
  data: BlobPart,
  type: string,
): boolean {
  if (typeof document === "undefined" || typeof URL === "undefined") return false;
  const host = document.body ?? document.documentElement;
  if (!host) return false;
  try {
    const url = URL.createObjectURL(new Blob([data], { type })),
      a = document.createElement("a");
    a.href = url;
    a.download = name;
    a.style.display = "none";
    a.rel = "noopener";
    host.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1500);
    return true;
  } catch {
    return false;
  }
}

export function exportJson(name: string, payload: unknown): boolean {
  return downloadBlob(
    `${name}.json`,
    JSON.stringify(payload, null, 2),
    "application/json;charset=utf-8",
  );
}

export function exportCsv(
  name: string,
  rows: Record<string, unknown>[],
): boolean {
  const keys = [...new Set(rows.flatMap(Object.keys))],
    encode = (value: unknown) =>
      value !== null && typeof value === "object"
        ? JSON.stringify(value)
        : String(value ?? ""),
    quote = (value: unknown) => `"${encode(value).replaceAll('"', '""')}"`;
  return downloadBlob(
    `${name}.csv`,
    [
      keys.map(quote).join(","),
      ...rows.map((row) => keys.map((key) => quote(row[key])).join(",")),
    ].join("\n"),
    "text/csv;charset=utf-8",
  );
}

export async function copyJson(
  payload: unknown,
): Promise<"CLIPBOARD_API" | "TEXTAREA_FALLBACK"> {
  const text = JSON.stringify(payload, null, 2);
  if (
    typeof navigator !== "undefined" &&
    navigator.clipboard?.writeText &&
    (typeof window === "undefined" || window.isSecureContext)
  ) {
    try {
      await navigator.clipboard.writeText(text);
      return "CLIPBOARD_API";
    } catch {
    }
  }
  if (typeof document === "undefined") throw new Error("CLIPBOARD_UNAVAILABLE");
  const host = document.body ?? document.documentElement;
  if (!host) throw new Error("CLIPBOARD_UNAVAILABLE");
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.left = "-9999px";
  textarea.style.top = "0";
  host.appendChild(textarea);
  textarea.focus();
  textarea.select();
  let copied = false;
  try {
    copied = Boolean(document.execCommand?.("copy"));
  } finally {
    textarea.remove();
  }
  if (!copied) throw new Error("CLIPBOARD_PERMISSION_DENIED");
  return "TEXTAREA_FALLBACK";
}

function escapeHtml(value: string): string {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function reportHtml(title: string, payload: unknown): string {
  const body = escapeHtml(JSON.stringify(payload, null, 2));
  return `<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>${escapeHtml(title)}</title>
<style>
@page{margin:14mm}
body{font:12px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;color:#111;padding:18px}
h1{font-size:22px;margin:0 0 8px}
.meta{color:#555;margin-bottom:18px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;border:1px solid #ddd;border-radius:8px;padding:14px;background:#fafafa}
@media print{body{padding:0}pre{border-color:#ccc}}
</style></head><body><h1>${escapeHtml(title)}</h1><p class="meta">생성 시각 ${new Date().toISOString()}</p><pre>${body}</pre></body></html>`;
}

function printViaIframe(html: string): boolean {
  if (typeof document === "undefined") return false;
  const host = document.body ?? document.documentElement;
  if (!host) return false;
  try {
    const frame = document.createElement("iframe");
    frame.setAttribute("aria-hidden", "true");
    frame.style.position = "fixed";
    frame.style.right = "0";
    frame.style.bottom = "0";
    frame.style.width = "1px";
    frame.style.height = "1px";
    frame.style.opacity = "0";
    frame.style.pointerEvents = "none";
    host.appendChild(frame);
    const targetWindow = frame.contentWindow,
      targetDocument = frame.contentDocument;
    if (!targetWindow || !targetDocument) {
      frame.remove();
      return false;
    }
    targetDocument.open();
    targetDocument.write(html);
    targetDocument.close();
    window.setTimeout(() => {
      try {
        targetWindow.focus();
        targetWindow.print();
      } finally {
        window.setTimeout(() => frame.remove(), 1000);
      }
    }, 50);
    return true;
  } catch {
    return false;
  }
}

export function printReport(title: string, payload: unknown): boolean {
  const html = reportHtml(title, payload);
  try {
    const popup = window.open("", "_blank", "width=960,height=720");
    if (popup) {
      popup.opener = null;
      popup.document.open();
      popup.document.write(html);
      popup.document.close();
      popup.focus();
      popup.print();
      return true;
    }
  } catch {
  }
  return printViaIframe(html);
}
