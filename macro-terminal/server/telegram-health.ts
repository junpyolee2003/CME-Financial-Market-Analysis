import { isLocal, localRequest } from "./local";
import { Redis } from "ioredis";
import { postgresHealth } from "./postgres-state";
import { isDemo, isPostgres } from "./env";
export function offline(reason: string) {
  return {
    connected: false,
    sources: { WalterBloomberg: false, FinancialJuice: false },
    lastMessageReceivedAt: null as string | null,
    checkedAt: null as string | null,
    reason,
    worker: false,
    channels: {
      WalterBloomberg: emptyChannel(),
      FinancialJuice: emptyChannel(),
    },
  };
}
function emptyChannel() {
  return {
    resolved: false,
    lastReceivedMessageId: null as string | null,
    lastReceivedAt: null as string | null,
    latestKnownChannelMessageId: null as string | null,
    missingCount: null as number | null,
    lastBackfillAt: null as string | null,
  };
}
function channelHealth(value: unknown, transport: boolean) {
  if (typeof value === "boolean") return { ...emptyChannel(), resolved: transport && value };
  if (!value || typeof value !== "object") return emptyChannel();
  const raw = value as Record<string, unknown>;
  const id = (name: string) => {
    const item = raw[name];
    return typeof item === "number" || typeof item === "string" ? String(item) : null;
  };
  return {
    resolved: raw.resolved === true,
    lastReceivedMessageId: id("lastReceivedMessageId"),
    lastReceivedAt: typeof raw.lastReceivedAt === "string" ? raw.lastReceivedAt : null,
    latestKnownChannelMessageId: id("latestKnownChannelMessageId"),
    missingCount:
      typeof raw.missingCount === "number" && Number.isFinite(raw.missingCount)
        ? Math.max(0, Math.trunc(raw.missingCount))
        : null,
    lastBackfillAt: typeof raw.lastBackfillAt === "string" ? raw.lastBackfillAt : null,
  };
}
export function parseHealth(raw: string | null, worker: boolean, now = Date.now()) {
  const result = offline("Telegram worker heartbeat missing or expired");
  if (!raw) return { ...result, worker };
  const value = JSON.parse(raw);
  const age = now - Date.parse(value.checkedAt);
  const fresh = Number.isFinite(age) && age >= -5000 && age < 15000;
  const transport = fresh && value.connected === true;
  const channels = {
    WalterBloomberg: channelHealth(value.sources?.WalterBloomberg, transport),
    FinancialJuice: channelHealth(value.sources?.FinancialJuice, transport),
  };
  const sources = {
    WalterBloomberg: transport && channels.WalterBloomberg.resolved,
    FinancialJuice: transport && channels.FinancialJuice.resolved,
  };
  return {
    connected: sources.WalterBloomberg && sources.FinancialJuice,
    sources,
    lastMessageReceivedAt:
      typeof value.lastMessageReceivedAt === "string" ? value.lastMessageReceivedAt : null,
    checkedAt: typeof value.checkedAt === "string" ? value.checkedAt : null,
    reason: transport
      ? sources.WalterBloomberg && sources.FinancialJuice
        ? "Connected via MTProto"
        : "Channel resolution failed"
      : "Telegram disconnected or heartbeat expired; inspect ingestion logs",
    worker,
    channels,
  };
}
export async function telegramHealth() {
  if (isDemo()) return offline("NEWS_SOURCE=mock; Telegram ingestion disabled");
  if (isLocal()) {
    try {
      const result = await localRequest<{ raw: string | null; worker: boolean }>("/heartbeat");
      return parseHealth(result.raw, result.worker);
    } catch {
      return offline("Local processing service unavailable");
    }
  }
  if (isPostgres()) {
    try {
      const state = await postgresHealth();
      return {
        ...parseHealth(state.raw, state.worker),
        lastProcessedMessageId: state.lastProcessedMessageId,
      };
    } catch {
      return {
        ...offline("PostgreSQL unavailable; worker status unverified"),
        lastProcessedMessageId: { WalterBloomberg: null, FinancialJuice: null },
      };
    }
  }
  const client = new Redis(process.env.REDIS_URL ?? "redis://localhost:6379", {
    lazyConnect: true,
    connectTimeout: 1200,
    commandTimeout: 1500,
    maxRetriesPerRequest: 0,
    retryStrategy: () => null,
    enableOfflineQueue: false,
  });
  client.on("error", () => {});
  try {
    await client.connect();
    const [raw, worker] = await client.mget("macro:telegram:health", "macro:worker");
    return parseHealth(raw, !!worker);
  } catch {
    return offline("Redis unavailable; Telegram connection cannot be verified");
  } finally {
    client.disconnect();
  }
}
