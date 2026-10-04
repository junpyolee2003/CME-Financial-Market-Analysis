import { DEFAULT_OVERLAYS, type OverlayPreferences } from "./chart-preferences";

export const PREFERENCES_KEY = "cme.workstation.preferences.v2";
export const PREFERENCES_VERSION = 2;
export const PREFERENCES_EVENT = "cme-preferences-changed";

export type AssetCode = "NQ" | "GC" | "SI" | "CL" | "NG";
export type IndicatorSetting = {
  id: string;
  name: string;
  enabled: boolean;
  parameters: Record<string, number>;
};
export type AlertRule = {
  id: string;
  name: string;
  type:
    | "PRICE"
    | "TECHNICAL"
    | "STRATEGY"
    | "DATA_HEALTH"
    | "EVENT"
    | "PORTFOLIO";
  condition: string;
  asset?: string;
  threshold?: number;
  timeframe?: "1D" | "1W";
  leadMinutes?: number;
  dateLeadDays?: number;
  importance?: string;
  activeStart?: string;
  activeEnd?: string;
  enabled: boolean;
  repeating: boolean;
  cooldownMinutes: number;
  createdAt: string;
  lastTriggeredAt?: string;
};
export type NotificationRecord = {
  id: string;
  ruleId: string;
  title: string;
  message: string;
  triggeredAt: string;
  read: boolean;
  source: string;
};
export type Position = {
  id: string;
  asset: AssetCode;
  micro: boolean;
  contract?: string;
  direction: "LONG" | "SHORT";
  entryPrice: number;
  quantity: number;
  stop?: number;
  target?: number;
  openedAt: string;
  notes: string;
  sourceRole: "USER_INPUT";
};
export type JournalEntry = {
  id: string;
  createdAt: string;
  asset: AssetCode;
  contract?: string;
  micro: boolean;
  direction: "LONG" | "SHORT";
  entryPrice?: number;
  quantity?: number;
  stop?: number;
  targets?: number[];
  thesis: string;
  invalidation: string;
  plannedRisk?: number;
  tags: string[];
  archived: boolean;
  snapshot: Readonly<Record<string, unknown>>;
  exit?: {
    at: string;
    price?: number;
    reason: "STOP" | "TARGET" | "MANUAL" | "OTHER";
    realizedPnl?: number;
    holdingMinutes?: number;
    adheredToPlan?: boolean;
    note: string;
  };
};

export type UserPreferences = {
  version: 2;
  updatedAt: string;
  watchlists: { id: string; name: string; assets: string[] }[];
  recentAssets: string[];
  assetOrder: AssetCode[];
  favoriteMacro: string[];
  favoriteEvents: string[];
  chart: {
    overlays: OverlayPreferences;
    layout: 1 | 2 | 4;
    panes: string[];
    syncRange: boolean;
    syncCrosshair: boolean;
    indicators: Record<string, IndicatorSetting[]>;
    indicatorPresets: {
      id: string;
      name: string;
      indicators: IndicatorSetting[];
    }[];
    drawings: Record<string, unknown[]>;
    visibleRanges: Record<string, unknown>;
  };
  layouts: {
    activeByAsset: Record<string, string>;
    presets: {
      id: string;
      name: string;
      order: string[];
      hidden: string[];
      widths: Record<string, number>;
      heights: Record<string, number>;
    }[];
  };
  shortcuts: { enabled: boolean; bindings: Record<string, string> };
  alerts: {
    master: boolean;
    categories: Record<string, boolean>;
    assets: Record<string, boolean>;
    rules: AlertRule[];
    history: NotificationRecord[];
    channels: {
      inApp: boolean;
      windows: boolean;
      telegram: boolean;
      email: boolean;
    };
  };
  portfolio: {
    accountEquity?: number;
    positions: Position[];
    sourceRole: "USER_INPUT";
  };
  journal: JournalEntry[];
  report: {
    format: "JSON" | "CSV" | "PNG" | "PDF";
    includeTechnicalDetails: boolean;
  };
  ui: {
    density: "compact" | "comfortable";
    language: "ko";
    timezone: "Asia/Seoul";
  };
  notes: Record<string, string>;
};

const now = () => new Date().toISOString();
export function defaultPreferences(): UserPreferences {
  return {
    version: 2,
    updatedAt: now(),
    watchlists: [
      { id: "equity", name: "Equity", assets: ["NQ", "MNQ"] },
      { id: "metals", name: "Metals", assets: ["GC", "MGC", "SI", "SIL"] },
      { id: "energy", name: "Energy", assets: ["CL", "MCL", "NG", "MNG"] },
      { id: "focus", name: "My Focus", assets: [] },
    ],
    recentAssets: ["NQ"],
    assetOrder: ["NQ", "GC", "SI", "CL", "NG"],
    favoriteMacro: [],
    favoriteEvents: [],
    chart: {
      overlays: { ...DEFAULT_OVERLAYS },
      layout: 1,
      panes: ["NQ_AUTO_AUX"],
      syncRange: false,
      syncCrosshair: false,
      indicators: {},
      indicatorPresets: [],
      drawings: {},
      visibleRanges: {},
    },
    layouts: {
      activeByAsset: {},
      presets: [
        {
          id: "default",
          name: "기본",
          order: ["chart", "tabs", "analysis", "research"],
          hidden: [],
          widths: {},
          heights: {},
        },
      ],
    },
    shortcuts: {
      enabled: true,
      bindings: {
        macro: "1",
        assets: "2",
        calendar: "3",
        search: "Ctrl+K",
        fullscreen: "F",
        watchlist: "W",
        alerts: "A",
        playbook: "P",
        journal: "J",
      },
    },
    alerts: {
      master: true,
      categories: Object.fromEntries(
        [
          "PRICE",
          "TECHNICAL",
          "STRATEGY",
          "DATA_HEALTH",
          "EVENT",
          "PORTFOLIO",
        ].map((x) => [x, true]),
      ),
      assets: Object.fromEntries(
        ["NQ", "GC", "SI", "CL", "NG"].map((x) => [x, true]),
      ),
      rules: [],
      history: [],
      channels: { inApp: true, windows: false, telegram: false, email: false },
    },
    portfolio: { positions: [], sourceRole: "USER_INPUT" },
    journal: [],
    report: { format: "JSON", includeTechnicalDetails: true },
    ui: { density: "compact", language: "ko", timezone: "Asia/Seoul" },
    notes: {},
  };
}

const plainObject = (x: unknown): x is Record<string, unknown> =>
  Boolean(x) && typeof x === "object" && !Array.isArray(x);
function normalize(value: unknown): UserPreferences {
  const d = defaultPreferences();
  if (!plainObject(value)) return d;
  const incoming = value as Partial<UserPreferences>;
  if (incoming.version !== 2) return migrate(value);
  const chart: Record<string, any> = plainObject(incoming.chart)
    ? incoming.chart
    : {};
  const layouts: Record<string, any> = plainObject(incoming.layouts)
    ? incoming.layouts
    : {};
  const shortcuts: Record<string, any> = plainObject(incoming.shortcuts)
    ? incoming.shortcuts
    : {};
  const alerts: Record<string, any> = plainObject(incoming.alerts)
    ? incoming.alerts
    : {};
  const portfolio: Record<string, any> = plainObject(incoming.portfolio)
    ? incoming.portfolio
    : {};
  const report: Record<string, any> = plainObject(incoming.report)
    ? incoming.report
    : {};
  const ui: Record<string, any> = plainObject(incoming.ui) ? incoming.ui : {};
  return {
    version: 2,
    updatedAt:
      typeof incoming.updatedAt === "string" ? incoming.updatedAt : d.updatedAt,
    watchlists: Array.isArray(incoming.watchlists)
      ? incoming.watchlists
      : d.watchlists,
    recentAssets: Array.isArray(incoming.recentAssets)
      ? incoming.recentAssets
      : d.recentAssets,
    assetOrder: Array.isArray(incoming.assetOrder)
      ? incoming.assetOrder
      : d.assetOrder,
    favoriteMacro: Array.isArray(incoming.favoriteMacro)
      ? incoming.favoriteMacro
      : d.favoriteMacro,
    favoriteEvents: Array.isArray(incoming.favoriteEvents)
      ? incoming.favoriteEvents
      : d.favoriteEvents,
    chart: {
      ...d.chart,
      ...chart,
      overlays: plainObject(chart.overlays)
        ? { ...d.chart.overlays, ...chart.overlays }
        : d.chart.overlays,
      panes: (Array.isArray(chart.panes) ? (chart.panes as string[]) : d.chart.panes).map(
        (dataset: string) =>
          dataset.replace("_CONTINUOUS_RESEARCH", "_AUTO_AUX"),
      ),
      indicators: plainObject(chart.indicators)
        ? (chart.indicators as UserPreferences["chart"]["indicators"])
        : d.chart.indicators,
      indicatorPresets: Array.isArray(chart.indicatorPresets)
        ? chart.indicatorPresets
        : d.chart.indicatorPresets,
      drawings: plainObject(chart.drawings)
        ? chart.drawings
        : d.chart.drawings,
      visibleRanges: plainObject(chart.visibleRanges)
        ? chart.visibleRanges
        : d.chart.visibleRanges,
    },
    layouts: {
      ...d.layouts,
      ...layouts,
      activeByAsset: plainObject(layouts.activeByAsset)
        ? layouts.activeByAsset
        : d.layouts.activeByAsset,
      presets: Array.isArray(layouts.presets)
        ? layouts.presets
        : d.layouts.presets,
    },
    shortcuts: {
      ...d.shortcuts,
      ...shortcuts,
      bindings: plainObject(shortcuts.bindings)
        ? shortcuts.bindings
        : d.shortcuts.bindings,
    },
    alerts: {
      ...d.alerts,
      ...alerts,
      categories: plainObject(alerts.categories)
        ? { ...d.alerts.categories, ...alerts.categories }
        : d.alerts.categories,
      assets: plainObject(alerts.assets)
        ? { ...d.alerts.assets, ...alerts.assets }
        : d.alerts.assets,
      rules: Array.isArray(alerts.rules) ? alerts.rules : d.alerts.rules,
      history: Array.isArray(alerts.history) ? alerts.history : d.alerts.history,
      channels: plainObject(alerts.channels)
        ? { ...d.alerts.channels, ...alerts.channels }
        : d.alerts.channels,
    },
    portfolio: {
      ...d.portfolio,
      ...portfolio,
      positions: Array.isArray(portfolio.positions)
        ? portfolio.positions
        : d.portfolio.positions,
    },
    journal: Array.isArray(incoming.journal) ? incoming.journal : d.journal,
    report: {
      ...d.report,
      ...report,
    },
    ui: { ...d.ui, ...ui },
    notes: plainObject(incoming.notes) ? incoming.notes : d.notes,
  } as UserPreferences;
}

export function migrate(value: unknown): UserPreferences {
  const next = defaultPreferences();
  if (plainObject(value)) {
    const old = value as Record<string, unknown>;
    if (Array.isArray(old.watchlist))
      next.watchlists[3].assets = old.watchlist.filter(
        (x): x is string => typeof x === "string",
      );
  }
  return next;
}

export function readPreferences(): UserPreferences {
  if (typeof window === "undefined") return defaultPreferences();
  try {
    const raw = localStorage.getItem(PREFERENCES_KEY);
    if (raw) return normalize(JSON.parse(raw));
    const next = defaultPreferences();
    const oldWatch = localStorage.getItem("cme.watchlist");
    if (oldWatch)
      next.watchlists[3].assets = oldWatch
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean);
    const oldOverlay = localStorage.getItem("cme.chart.overlays.v1");
    if (oldOverlay)
      next.chart.overlays = {
        ...next.chart.overlays,
        ...JSON.parse(oldOverlay),
      };
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (key?.startsWith("cme.drawings.v1.")) {
        try {
          next.chart.drawings[key.slice("cme.drawings.v1.".length)] =
            JSON.parse(localStorage.getItem(key) ?? "[]");
        } catch {}
      }
    }
    savePreferences(next);
    return next;
  } catch {
    return defaultPreferences();
  }
}

export function validateImport(text: string): UserPreferences {
  const raw = JSON.parse(text);
  if (!plainObject(raw) || ![1, 2].includes(Number(raw.version)))
    throw new Error("지원되는 사용자 설정 JSON이 아닙니다.");
  const normalized = normalize(raw);
  if (
    !Array.isArray(normalized.watchlists) ||
    !Array.isArray(normalized.journal) ||
    !Array.isArray(normalized.alerts.rules)
  )
    throw new Error("사용자 설정 구조가 올바르지 않습니다.");
  const forbidden = JSON.stringify(raw).match(
    /api[_-]?key|secret|password|token/i,
  );
  if (forbidden)
    throw new Error("비밀정보로 보이는 필드는 가져올 수 없습니다.");
  return normalized;
}

export function normalizePreferences(value: unknown): UserPreferences {
  return normalize(value);
}

export function savePreferences(value: UserPreferences): UserPreferences {
  const safe = normalize({ ...value, updatedAt: now(), version: 2 });
  if (typeof window !== "undefined") {
    localStorage.setItem(PREFERENCES_KEY, JSON.stringify(safe));
    window.dispatchEvent(new CustomEvent(PREFERENCES_EVENT, { detail: safe }));
  }
  return safe;
}
export function updatePreferences(
  mutator: (draft: UserPreferences) => void,
): UserPreferences {
  const next = structuredClone(readPreferences());
  mutator(next);
  return savePreferences(next);
}
export function resetPreferenceSection(
  section: keyof UserPreferences,
): UserPreferences {
  const next = readPreferences(),
    d = defaultPreferences();
  (next as unknown as Record<string, unknown>)[section] = structuredClone(
    (d as unknown as Record<string, unknown>)[section],
  );
  return savePreferences(next);
}
export function resetAllPreferences(): UserPreferences {
  return savePreferences(defaultPreferences());
}
export function subscribePreferences(
  callback: (value: UserPreferences) => void,
): () => void {
  const listener = (event: Event) =>
    callback(
      (event as CustomEvent<UserPreferences>).detail ?? readPreferences(),
    );
  window.addEventListener(PREFERENCES_EVENT, listener);
  return () => window.removeEventListener(PREFERENCES_EVENT, listener);
}
