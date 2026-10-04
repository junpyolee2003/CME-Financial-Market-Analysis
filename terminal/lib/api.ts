import {
  assetSchema,
  overviewSchema,
  providerSchema,
  type Asset,
  type MacroOverview,
  type Provider,
} from "./contracts";

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000"
).replace(/\/$/, "");
export const API_TIMEOUT_MS = 15_000;

export type ApiResult<T> =
  | { ok: true; data: T }
  | { ok: false; data: null; error: { code: string; messageKo: string } };

async function request<T>(
  path: string,
  parse: (value: unknown) => T,
  timeoutMs = API_TIMEOUT_MS,
): Promise<ApiResult<T>> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      signal: controller.signal,
      cache: "no-store",
    });
    if (!response.ok) throw new Error(`HTTP_${response.status}`);
    return { ok: true, data: parse(await response.json()) };
  } catch (error) {
    const code =
      error instanceof Error && error.name === "AbortError"
        ? "TIMEOUT"
        : "DEGRADED";
    return {
      ok: false,
      data: null,
      error: {
        code,
        messageKo:
          "분석 API에 연결할 수 없습니다. 저장된 화면 계약으로 계속합니다.",
      },
    };
  } finally {
    clearTimeout(timer);
  }
}

async function mutate<T>(
  path: string,
  method: "POST" | "DELETE",
  payload?: unknown,
): Promise<ApiResult<T>> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), API_TIMEOUT_MS);
  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      signal: controller.signal,
      headers: payload === undefined ? undefined : { "Content-Type": "application/json" },
      body: payload === undefined ? undefined : JSON.stringify(payload),
    });
    if (!response.ok) throw new Error(`HTTP_${response.status}`);
    return { ok: true, data: (await response.json()) as T };
  } catch (error) {
    return {
      ok: false,
      data: null,
      error: {
        code:
          error instanceof Error && error.name === "AbortError"
            ? "TIMEOUT"
            : "DEGRADED",
        messageKo: "로컬 사용자 데이터 저장소에 연결할 수 없습니다.",
      },
    };
  } finally {
    clearTimeout(timer);
  }
}

export const api = {
  resource: (path: string) => request<any>(path, (v) => v),
  saveUserState: (section: string, payload: unknown) =>
    mutate<Record<string, unknown>>(`/api/v1/user-state/${section}`, "POST", payload),
  deleteUserState: (section: string) =>
    mutate<Record<string, unknown>>(`/api/v1/user-state/${section}`, "DELETE"),
  notifyWindows: (title: string, message: string, enabled: boolean) =>
    mutate<Record<string, unknown>>("/api/v1/notifications/windows", "POST", {
      title,
      message,
      enabled,
    }),
  macroOverview: () =>
    request<MacroOverview>("/api/v1/macro/overview", (v) =>
      overviewSchema.parse(v),
    ),
  assets: () =>
    request<Asset[]>("/api/v1/assets", (v) =>
      assetSchema.array().parse((v as { assets: unknown }).assets),
    ),
  assetState: (asset: string) =>
    request<Record<string, unknown>>(
      `/api/v1/assets/${asset}/state`,
      (v) => v as Record<string, unknown>,
    ),
  marketSources: (asset: string) =>
    request<Record<string, unknown>>(
      `/api/v1/market-data/${encodeURIComponent(asset)}/sources`,
      (v) => v as Record<string, unknown>,
    ),
  marketBars: (
    asset: string,
    source: string,
    interval: string,
    limit = 1000,
    maxHistory = false,
  ) =>
    request<Record<string, unknown>>(
      `/api/v1/market-data/${encodeURIComponent(asset)}/bars?source=${encodeURIComponent(source)}&interval=${encodeURIComponent(interval)}&limit=${limit}&max_history=${maxHistory ? "true" : "false"}`,
      (v) => v as Record<string, unknown>,
      maxHistory ? 120_000 : API_TIMEOUT_MS,
    ),
  chart: (dataset: string, interval = "1D") =>
    request<Record<string, unknown>>(
      `/api/v1/charts/${dataset}?interval=${interval}`,
      (v) => v as Record<string, unknown>,
    ),
  calendar: () =>
    request<Record<string, unknown>>(
      "/api/v1/calendar",
      (v) => v as Record<string, unknown>,
    ),
  providers: () =>
    request<Provider[]>("/api/v1/providers", (v) =>
      providerSchema.array().parse((v as { providers: unknown }).providers),
    ),
  systemStatus: () =>
    request<Record<string, unknown>>(
      "/api/v1/system/status",
      (v) => v as Record<string, unknown>,
    ),
};
