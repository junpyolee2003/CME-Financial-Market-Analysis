import type {
  AlertRule,
  JournalEntry,
  NotificationRecord,
  Position,
  UserPreferences,
} from "./preferences";
import { indicators, type Bar } from "./indicators";
import { fieldLabel, ko } from "./presentation";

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

const REPORT_TITLES: Record<string, string> = {
  "portfolio-risk-summary": "CME 모의투자 포트폴리오 리스크 요약",
  "daily-brief": "CME 모의투자 일일 브리프",
  "weekly-strategy-update": "CME 모의투자 주간 전략 업데이트",
  "event-note": "CME 모의투자 이벤트 노트",
  "trade-playbook-report": "CME 모의투자 거래 검토서",
  "portfolio-risk-summary-report": "CME 모의투자 포트폴리오 리스크 요약",
  "post-trade-review": "CME 모의투자 거래 회고",
};

function reportTitle(name: string, payload: any): string {
  if (REPORT_TITLES[name]) return REPORT_TITLES[name];
  if (/^[A-Z]{2,3}-trade-playbook$/i.test(name))
    return `${name.split("-")[0].toUpperCase()} 거래 검토서`;
  if (/^[A-Z]{2,3}-scenario-center$/i.test(name))
    return `${name.split("-")[0].toUpperCase()} 시나리오 분석`;
  const payloadTitle = typeof payload?.title === "string" ? payload.title : "";
  const titleMap: Record<string, string> = {
    "Daily Brief": "CME 모의투자 일일 브리프",
    "Weekly Strategy Update": "CME 모의투자 주간 전략 업데이트",
    "Event Note": "CME 모의투자 이벤트 노트",
    "Trade Playbook": "CME 모의투자 거래 검토서",
    "Trade Playbook Report": "CME 모의투자 거래 검토서",
    "Portfolio Risk Summary": "CME 모의투자 포트폴리오 리스크 요약",
    "Post-Trade Review": "CME 모의투자 거래 회고",
    "Scenario Book": "CME 모의투자 시나리오 북",
    "Trade Journal": "CME 모의투자 거래 일지",
  };
  return titleMap[payloadTitle] ?? payloadTitle ?? name;
}

function printablePrimitive(value: unknown): string {
  if (value === null || value === undefined || value === "") return "자료 미제공";
  if (typeof value === "boolean") return value ? "예" : "아니요";
  if (typeof value === "number")
    return new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 4 }).format(value);
  return ko(value);
}

const REPORT_MAX_DEPTH = 3;
const REPORT_MAX_ROWS = 12;
const REPORT_MAX_KEYS = 14;
const REPORT_MAX_INLINE_ITEMS = 20;

function omittedDetail(count?: number): string {
  const suffix = count && count > 0 ? ` · ${count}개 항목 생략` : "";
  return `<p class="detail-note">PDF는 핵심 요약만 표시합니다${suffix}. 전체 상세 데이터는 JSON 내보내기에서 확인하세요.</p>`;
}

function renderReportTable(rows: Record<string, unknown>[]): string {
  if (!rows.length) return '<p class="empty">가용 기록 없음</p>';
  const visibleRows = rows.slice(0, REPORT_MAX_ROWS);
  const keys = Array.from(
    new Set(
      visibleRows.flatMap((row) =>
        Object.entries(row)
          .filter(([, value]) => value === null || typeof value !== "object")
          .map(([key]) => key),
      ),
    ),
  ).slice(0, REPORT_MAX_KEYS);
  if (!keys.length)
    return visibleRows.map((row) => renderReportValue(row, undefined, 2)).join("") +
      (rows.length > visibleRows.length ? omittedDetail(rows.length - visibleRows.length) : "");
  const head = keys
    .map((key) => `<th>${escapeHtml(fieldLabel(key))}</th>`)
    .join("");
  const body = visibleRows
    .map(
      (row) =>
        `<tr>${keys
          .map((key) => `<td>${escapeHtml(printablePrimitive(row[key]))}</td>`)
          .join("")}</tr>`,
    )
    .join("");
  return `<div class="table-wrap"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>${
    rows.length > visibleRows.length ? omittedDetail(rows.length - visibleRows.length) : ""
  }`;
}

function renderReportValue(value: unknown, key?: string, depth = 0): string {
  const heading = key
    ? `<h${Math.min(depth + 2, 4)}>${escapeHtml(fieldLabel(key))}</h${Math.min(depth + 2, 4)}>`
    : "";
  if (value === null || value === undefined)
    return `<section class="report-block">${heading}<p class="empty">자료 미제공</p></section>`;
  if (typeof value !== "object")
    return `<section class="report-block">${heading}<p>${escapeHtml(printablePrimitive(value))}</p></section>`;
  if (depth >= REPORT_MAX_DEPTH)
    return `<section class="report-block">${heading}${omittedDetail()}</section>`;

  if (Array.isArray(value)) {
    if (!value.length)
      return `<section class="report-block">${heading}<p class="empty">가용 기록 없음</p></section>`;
    if (value.every((item) => item === null || typeof item !== "object")) {
      const visible = value.slice(0, REPORT_MAX_INLINE_ITEMS);
      return `<section class="report-block">${heading}<p>${escapeHtml(visible.map(printablePrimitive).join(" · "))}</p>${
        value.length > visible.length ? omittedDetail(value.length - visible.length) : ""
      }</section>`;
    }
    return `<section class="report-block">${heading}${renderReportTable(value as Record<string, unknown>[])}</section>`;
  }

  const allEntries = Object.entries(value as Record<string, unknown>);
  const entries = allEntries.slice(0, REPORT_MAX_KEYS);
  const primitives = entries.filter(([, item]) => item === null || typeof item !== "object");
  const nested = entries.filter(([, item]) => item !== null && typeof item === "object");
  const summary = primitives.length
    ? `<dl class="summary-grid">${primitives
        .map(
          ([itemKey, item]) =>
            `<div><dt>${escapeHtml(fieldLabel(itemKey))}</dt><dd>${escapeHtml(printablePrimitive(item))}</dd></div>`,
        )
        .join("")}</dl>`
    : "";
  return `<section class="report-block">${heading}${summary}${nested
    .map(([itemKey, item]) => renderReportValue(item, itemKey, depth + 1))
    .join("")}${
      allEntries.length > entries.length ? omittedDetail(allEntries.length - entries.length) : ""
    }</section>`;
}


type ReportObject = Record<string, any>;

function asReportObject(value: unknown): ReportObject {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as ReportObject)
    : {};
}

function reportPercent(value: unknown): string {
  return typeof value === "number" && Number.isFinite(value)
    ? `${(value * 100).toFixed(2)}%`
    : "자료 미제공";
}

function reportCards(
  title: string,
  items: Array<[string, unknown]>,
): string {
  const visible = items.filter(([, value]) => value !== undefined);
  if (!visible.length)
    return `<section class="report-block"><h2>${escapeHtml(title)}</h2><p class="empty">자료 미제공</p></section>`;
  return `<section class="report-block"><h2>${escapeHtml(title)}</h2><dl class="summary-grid">${visible
    .map(
      ([label, value]) =>
        `<div><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(printablePrimitive(value))}</dd></div>`,
    )
    .join("")}</dl></section>`;
}

function reportTable(
  title: string,
  columns: Array<[string, string]>,
  rows: ReportObject[],
  emptyText = "자료 미제공",
): string {
  if (!rows.length)
    return `<section class="report-block"><h2>${escapeHtml(title)}</h2><p class="empty">${escapeHtml(emptyText)}</p></section>`;
  const head = columns
    .map(([, label]) => `<th>${escapeHtml(label)}</th>`)
    .join("");
  const body = rows
    .map(
      (row) =>
        `<tr>${columns
          .map(([key]) => `<td>${escapeHtml(String(row[key] ?? "—"))}</td>`)
          .join("")}</tr>`,
    )
    .join("");
  return `<section class="report-block"><h2>${escapeHtml(title)}</h2><div class="table-wrap"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div></section>`;
}

function reportList(title: string, values: unknown): string {
  const rows = Array.isArray(values)
    ? values.slice(0, 10).map((value) => printablePrimitive(value))
    : values === null || values === undefined
      ? []
      : [printablePrimitive(values)];
  if (!rows.length)
    return `<section class="report-block"><h2>${escapeHtml(title)}</h2><p class="empty">해당 없음</p></section>`;
  return `<section class="report-block"><h2>${escapeHtml(title)}</h2><ul class="report-list">${rows
    .map((value) => `<li>${escapeHtml(value)}</li>`)
    .join("")}</ul></section>`;
}

function strategyObject(value: unknown): ReportObject {
  const source = asReportObject(value);
  const nested = asReportObject(source.executionReadiness);
  return Object.keys(nested).length ? nested : source;
}

function renderStrategySummary(value: unknown): string {
  const strategy = strategyObject(value);
  return (
    reportCards("전략 요약", [
      ["연구 편향", strategy.research_bias],
      ["단기 5D 신호", strategy.tactical_signal_5D],
      ["단기 10D 신호", strategy.tactical_signal_10D],
      ["중기 확인", strategy.swing_confirmation],
      ["실행 상태", strategy.execution_status],
    ]) + reportList("실행 제한 사유", strategy.blocker_reasons)
  );
}

function forecastRows(value: unknown): ReportObject[] {
  const source = asReportObject(value);
  return ["5D", "10D"]
    .map((target) => {
      const item = asReportObject(source[target]);
      if (!Object.keys(item).length) return null;
      const quantiles = asReportObject(item.return_quantiles);
      return {
        target,
        component: ko(item.component_type),
        model: ko(item.model_family),
        expected: reportPercent(item.expected_return),
        probability: reportPercent(
          item.direction_probability ?? item.probability_return_gt_0,
        ),
        p10: reportPercent(quantiles.p10_return),
        p90: reportPercent(quantiles.p90_return),
      };
    })
    .filter(Boolean) as ReportObject[];
}

function renderForecastSummary(value: unknown): string {
  return reportTable(
    "단기 예측 근거",
    [
      ["target", "기간"],
      ["component", "구성요소"],
      ["model", "모델"],
      ["expected", "기대수익률"],
      ["probability", "상승확률"],
      ["p10", "p10"],
      ["p90", "p90"],
    ],
    forecastRows(value),
    "검증된 단기 예측 자료 미제공",
  );
}

function contextStatus(value: unknown): string {
  if (value === null || value === undefined) return "자료 미제공";
  if (typeof value !== "object") return printablePrimitive(value);
  if (Array.isArray(value)) return value.length ? `${value.length}건 확인` : "가용 기록 없음";
  const row = value as ReportObject;
  for (const key of [
    "current_state",
    "status",
    "evidence_state",
    "freshness_status",
    "data_status",
    "relationship_status",
  ]) {
    if (row[key] !== undefined && row[key] !== null) return printablePrimitive(row[key]);
  }
  return Object.keys(row).length ? "상세 데이터 확인됨" : "자료 미제공";
}

function contextRows(value: unknown): ReportObject[] {
  const source = asReportObject(value);
  const labels: Record<string, string> = {
    technical: "기술적 분석",
    fundamentals: "펀더멘털",
    market_drivers: "시장 동인",
    curve: "선물곡선",
    positioning: "포지셔닝",
    options: "선물 옵션",
    cross_asset: "교차자산",
    events: "예정 이벤트",
    macro: "매크로",
  };
  return Object.entries(labels)
    .filter(([key]) => source[key] !== undefined)
    .map(([key, label]) => ({ section: label, status: contextStatus(source[key]) }));
}

function eventCandidates(value: unknown, depth = 0): ReportObject[] {
  if (depth > 2 || value === null || value === undefined) return [];
  if (Array.isArray(value))
    return value.flatMap((item) => eventCandidates(item, depth + 1)).slice(0, 8);
  if (typeof value !== "object") return [];
  const row = value as ReportObject;
  const looksLikeEvent = [
    "title_ko",
    "event_subtype",
    "scheduled_at",
    "scheduled_date",
    "event_id",
  ].some((key) => row[key] !== undefined);
  if (looksLikeEvent) return [row];
  return Object.values(row)
    .flatMap((item) => eventCandidates(item, depth + 1))
    .slice(0, 8);
}

function eventRows(value: unknown): ReportObject[] {
  return eventCandidates(value).map((event) => ({
    title:
      event.title_ko ??
      event.title ??
      event.event_name ??
      ko(event.event_subtype) ??
      "이벤트",
    schedule:
      event.scheduled_time_kst ??
      event.scheduled_at ??
      event.scheduled_date ??
      event.date ??
      "시간 미정",
    importance: ko(event.importance ?? event.priority ?? "—"),
    assets: Array.isArray(event.affected_assets)
      ? event.affected_assets.join(" / ")
      : printablePrimitive(event.affected_asset ?? event.asset ?? "—"),
    provider: printablePrimitive(event.provider ?? event.source ?? "—"),
  }));
}

function renderEvents(value: unknown, title = "주요 예정 이벤트"): string {
  return reportTable(
    title,
    [
      ["title", "이벤트"],
      ["schedule", "일정"],
      ["importance", "중요도"],
      ["assets", "영향 자산"],
      ["provider", "공급자"],
    ],
    eventRows(value),
    "검증된 예정 이벤트 자료 미제공",
  );
}

function monthlyScenarioRows(value: unknown): ReportObject[] {
  if (!Array.isArray(value)) return [];
  return value.slice(0, 8).map((row: ReportObject) => ({
    target: row.target ?? row.period ?? "—",
    bear: reportPercent(row.bear_probability),
    base: reportPercent(row.base_probability),
    bull: reportPercent(row.bull_probability),
    low: reportPercent(row.historical_bear_threshold),
    high: reportPercent(row.historical_bull_threshold),
  }));
}

function assetSignalRows(value: unknown): ReportObject[] {
  const source = asReportObject(value);
  return Object.entries(source)
    .slice(0, 5)
    .map(([asset, raw]) => {
      const row = asReportObject(raw);
      return {
        asset,
        bias: printablePrimitive(row.research_bias),
        d5: printablePrimitive(row.tactical_signal_5D),
        d10: printablePrimitive(row.tactical_signal_10D),
        swing: printablePrimitive(row.swing_confirmation),
        execution: printablePrimitive(row.execution_status),
        operational: printablePrimitive(row.operational_context),
        fast: printablePrimitive(row.fast_direction),
        volatility: printablePrimitive(row.fast_volatility),
        modifier: printablePrimitive(row.strategy_modifier),
      };
    });
}

function assetOperationalRows(value: unknown): ReportObject[] {
  const source = asReportObject(value);
  return Object.entries(source)
    .slice(0, 5)
    .map(([asset, raw]) => {
      const row = asReportObject(raw);
      return {
        asset,
        operational: printablePrimitive(row.operational_context),
        fast: printablePrimitive(row.fast_direction),
        volatility: printablePrimitive(row.fast_volatility),
        modifier: printablePrimitive(row.strategy_modifier),
      };
    });
}

function portfolioBody(value: unknown): string {
  const row = asReportObject(value);
  const clusters = asReportObject(row.clusters);
  const clusterRows = Object.entries(clusters).map(([name, raw]) => {
    const item = asReportObject(raw);
    return {
      cluster: ko(name),
      risk: printablePrimitive(item.risk),
      fraction:
        typeof item.fraction === "number"
          ? reportPercent(item.fraction)
          : printablePrimitive(item.fraction),
      same: printablePrimitive(item.sameDirection),
    };
  });
  const positions = Array.isArray(row.positions)
    ? row.positions.slice(0, 10).map((position: ReportObject) => ({
        asset: position.asset ?? "—",
        direction: position.direction ?? "—",
        quantity: printablePrimitive(position.quantity),
        entry: printablePrimitive(position.entryPrice),
        stop: printablePrimitive(position.stop),
        target: printablePrimitive(position.target),
      }))
    : [];
  const policy = asReportObject(row.policy);
  return (
    reportCards("포트폴리오 요약", [
      ["기준 시각", row.asOf],
      ["확인된 위험액", row.knownRisk],
      [
        "총 위험 비중",
        typeof row.totalRiskFraction === "number"
          ? reportPercent(row.totalRiskFraction)
          : row.totalRiskFraction,
      ],
      ["데이터 구분", row.sourceRole],
    ]) +
    reportTable(
      "현재 포지션",
      [
        ["asset", "상품"],
        ["direction", "방향"],
        ["quantity", "수량"],
        ["entry", "진입가"],
        ["stop", "손절가"],
        ["target", "목표가"],
      ],
      positions,
      "가용 포지션 없음",
    ) +
    reportTable(
      "자산군별 위험",
      [
        ["cluster", "자산군"],
        ["risk", "위험액"],
        ["fraction", "위험 비중"],
        ["same", "동일 방향"],
      ],
      clusterRows,
    ) +
    reportCards("위험관리 기준", [
      ["거래당 위험 한도", policy.perTrade],
      ["포트폴리오 위험 한도", policy.portfolio],
      ["자산군 위험 한도", policy.cluster],
    ])
  );
}

function tradePlaybookBody(value: unknown): string {
  const row = asReportObject(value);
  const strategy = row.executionReadiness ?? row.strategy;
  const forecast = row.researchView ?? row.forecast;
  const checks =
    row.currentChecks ??
    ({
      technical: row.technical,
      fundamentals: row.fundamentals,
      market_drivers: row.market_drivers,
      curve: row.curve,
      positioning: row.positioning,
      options: row.options,
      cross_asset: row.cross_asset,
      events: row.events,
    } as ReportObject);
  return (
    reportCards("문서 개요", [
      ["상품", row.asset],
      ["기준 시각", row.asOf ?? row.created_at],
      ["사용자 메모", row.note],
    ]) +
    renderStrategySummary(strategy) +
    renderForecastSummary(forecast) +
    reportTable(
      "현재 확인 항목",
      [
        ["section", "구분"],
        ["status", "상태"],
      ],
      contextRows(checks),
    ) +
    renderEvents(asReportObject(checks).events) +
    reportList("해석 한계", row.limitations)
  );
}

function scenarioBody(value: unknown): string {
  const row = asReportObject(value);
  const context = row.currentContext ?? row;
  return (
    reportCards("시나리오 개요", [
      ["상품", row.asset],
      ["기준 시각", row.asOf ?? row.created_at],
      ["해석 기준", row.semantics],
      ["사용자 메모", row.note],
    ]) +
    reportTable(
      "월별 상태 확률",
      [
        ["target", "기간"],
        ["bear", "Bear"],
        ["base", "Base"],
        ["bull", "Bull"],
        ["low", "하단 경계"],
        ["high", "상단 경계"],
      ],
      monthlyScenarioRows(row.monthly_states),
      "월별 상태 확률 자료 미제공",
    ) +
    renderStrategySummary(row.strategy) +
    reportTable(
      "현재 확인 항목",
      [
        ["section", "구분"],
        ["status", "상태"],
      ],
      contextRows(context),
    ) +
    renderEvents(asReportObject(context).events) +
    reportCards(
      "사용자 조건",
      Object.entries(asReportObject(row.userConditions)).map(
        ([key, val]) =>
          [
            key.replace(/^scenario\.[^.]+\./, ""),
            val,
          ] as [string, unknown],
      ),
    )
  );
}

function eventNoteBody(value: unknown): string {
  const row = asReportObject(value);
  return (
    reportCards("이벤트 노트", [
      ["상품", row.asset],
      ["작성 시각", row.created_at ?? row.asOf],
      ["사용자 메모", row.note],
      ["출처·계보", row.provenance ?? row.source_role],
      ["시장 컨센서스", row.consensus],
      ["실제 발표값", row.actual],
    ]) +
    renderEvents(row.event ?? row.events, "검증된 이벤트") +
    renderStrategySummary(row.strategy)
  );
}

function dailyBriefBody(value: unknown): string {
  const row = asReportObject(value);
  const assets = asReportObject(row.assets);
  const oneAssetStrategy = row.strategy;
  return (
    reportCards("브리프 개요", [
      ["상품", row.asset],
      ["작성 시각", row.created_at ?? row.asOf],
      ["사용자 메모", row.note],
      ["매크로 상태", contextStatus(row.macro)],
      ["데이터 한계", row.limitations ?? row.dataLimitations],
    ]) +
    (Object.keys(assets).length
      ? reportTable(
          "상품별 핵심 신호",
          [
            ["asset", "상품"],
            ["bias", "연구 편향"],
            ["d5", "5D"],
            ["d10", "10D"],
            ["swing", "중기"],
            ["execution", "실행 상태"],
          ],
          assetSignalRows(assets),
        ) +
        reportTable(
          "실시간 운영 오버레이",
          [
            ["asset", "상품"],
            ["operational", "운영 맥락"],
            ["fast", "장중 방향"],
            ["volatility", "장중 변동성"],
            ["modifier", "운용 보정"],
          ],
          assetOperationalRows(assets),
        )
      : renderStrategySummary(oneAssetStrategy)) +
    renderEvents(row.events) +
    (row.portfolio ? portfolioBody(row.portfolio) : "")
  );
}

function weeklyStrategyBody(value: unknown): string {
  const row = asReportObject(value);
  return (
    reportCards("주간 업데이트 개요", [
      ["상품", row.asset],
      ["작성 시각", row.created_at ?? row.asOf],
      ["변화 비교 상태", row.changeStatus],
      ["데이터 한계", row.dataLimitations],
      ["사용자 메모", row.note],
    ]) +
    (Object.keys(asReportObject(row.assets)).length
      ? reportTable(
          "상품별 핵심 신호",
          [
            ["asset", "상품"],
            ["bias", "연구 편향"],
            ["d5", "5D"],
            ["d10", "10D"],
            ["swing", "중기"],
            ["execution", "실행 상태"],
          ],
          assetSignalRows(row.assets),
        ) +
        reportTable(
          "실시간 운영 오버레이",
          [
            ["asset", "상품"],
            ["operational", "운영 맥락"],
            ["fast", "장중 방향"],
            ["volatility", "장중 변동성"],
            ["modifier", "운용 보정"],
          ],
          assetOperationalRows(row.assets),
        )
      : renderStrategySummary(row.strategy)) +
    renderForecastSummary(row.forecast) +
    renderEvents(row.events) +
    (row.portfolio ? portfolioBody(row.portfolio) : "")
  );
}

function postTradeBody(value: unknown): string {
  const rows = Array.isArray(value)
    ? value
    : Array.isArray(asReportObject(value).entries)
      ? asReportObject(value).entries
      : [];
  return reportTable(
    "거래 기록",
    [
      ["asset", "상품"],
      ["direction", "방향"],
      ["entryPrice", "진입가"],
      ["quantity", "수량"],
      ["thesis", "투자 논지"],
      ["invalidation", "무효 조건"],
      ["createdAt", "작성 시각"],
    ],
    rows.slice(0, 12),
    "가용 거래 기록 없음",
  );
}

function renderKnownReportBody(name: string, payload: unknown): string | null {
  const outer = asReportObject(payload);
  const title = typeof outer.title === "string" ? outer.title : "";
  const data =
    outer.data !== undefined && outer.data !== null ? outer.data : payload;
  const row = asReportObject(data);
  const key = title || name;

  if (
    key === "Portfolio Risk Summary" ||
    name === "portfolio-risk-summary" ||
    name === "portfolio-risk-summary-report"
  )
    return portfolioBody(data);

  if (
    key === "Trade Playbook" ||
    key === "Trade Playbook Report" ||
    /trade-playbook/i.test(name)
  )
    return tradePlaybookBody(data);

  if (key === "Scenario Book" || /scenario-center/i.test(name))
    return scenarioBody(data);

  if (key === "Event Note" || name === "event-note")
    return eventNoteBody(data);

  if (key === "Daily Brief" || name === "daily-brief")
    return dailyBriefBody(data);

  if (key === "Weekly Strategy Update" || name === "weekly-strategy-update")
    return weeklyStrategyBody(data);

  if (
    key === "Post-Trade Review" ||
    key === "Trade Journal" ||
    /journal/i.test(name)
  )
    return postTradeBody(data);

  if (row.positions && row.policy && row.clusters)
    return portfolioBody(data);

  return null;
}

function reportHtml(name: string, payload: unknown): string {
  const title = reportTitle(name, payload);
  const generated = new Intl.DateTimeFormat("ko-KR", {
    dateStyle: "medium",
    timeStyle: "medium",
    timeZone: "Asia/Seoul",
  }).format(new Date());
  return `<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>${escapeHtml(title)}</title>
<style>
@page{size:A4;margin:13mm}
*{box-sizing:border-box}
body{font:11px/1.5 system-ui,-apple-system,"Segoe UI","Malgun Gothic",sans-serif;color:#171724;background:#fff;margin:0}
header{border-bottom:3px solid #655be8;padding:0 0 12px;margin-bottom:18px}
.brand{font-size:10px;letter-spacing:.08em;color:#655be8;font-weight:800}
h1{font-size:22px;margin:4px 0 2px}
.meta{color:#666;margin:0}
.report-block{margin:0 0 14px;break-inside:avoid}
h2{font-size:15px;margin:18px 0 8px;border-left:4px solid #655be8;padding-left:8px}
h3,h4{font-size:12px;margin:13px 0 6px;color:#30304a}
.summary-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px 12px;margin:0}
.summary-grid>div{border:1px solid #e4e4ee;border-radius:7px;padding:7px 9px;min-width:0}
dt{font-size:9px;color:#69697d;margin-bottom:2px}
dd{margin:0;font-weight:650;overflow-wrap:anywhere}
.table-wrap{overflow:hidden;border:1px solid #dedee9;border-radius:8px}
table{width:100%;border-collapse:collapse;font-size:9px}
th{background:#f1f0fb;text-align:left;padding:6px;border-bottom:1px solid #d7d5ec}
td{padding:6px;border-bottom:1px solid #ececf3;vertical-align:top;overflow-wrap:anywhere}
tr:last-child td{border-bottom:0}
.empty{color:#777;font-style:italic}
.detail-note{margin:6px 0;color:#777;font-size:9px;border-left:2px solid #bbb;padding-left:7px}
.report-list{margin:4px 0 0;padding-left:18px}
.report-list li{margin:2px 0}
footer{margin-top:18px;padding-top:9px;border-top:1px solid #ddd;color:#777;font-size:9px}
@media print{header{break-after:avoid}.report-block,.table-wrap{break-inside:avoid}}
</style></head><body>
<header><div class="brand">CME MOCK TRADING · GOVERNED RESEARCH</div><h1>${escapeHtml(title)}</h1><p class="meta">생성 시각 ${escapeHtml(generated)} · 한국 표준시(KST)</p></header>
<main>${renderKnownReportBody(name, payload) ?? renderReportValue(payload)}</main>
<footer>동결 연구·보조 자료·사용자 입력·미제공 상태를 구분해 표시합니다. 실제 계약 시세·계약 사양이 없는 항목은 임의 계산하지 않습니다.</footer>
</body></html>`;
}

function schedulePrint(targetWindow: Window, cleanup?: () => void) {
  const run = () => {
    try {
      targetWindow.focus();
      targetWindow.print();
    } finally {
      if (cleanup) window.setTimeout(cleanup, 1000);
    }
  };
  const fonts = targetWindow.document?.fonts?.ready;
  if (fonts && typeof fonts.then === "function")
    void fonts.then(() => window.setTimeout(run, 80)).catch(() => window.setTimeout(run, 150));
  else window.setTimeout(run, 150);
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
    schedulePrint(targetWindow, () => frame.remove());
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
      schedulePrint(popup);
      return true;
    }
  } catch {
  }
  return printViaIframe(html);
}
