import { afterEach, it, expect, vi } from "vitest";
const mocks = vi.hoisted(() => ({
  state: vi.fn(),
  redis: vi.fn(() => {
    throw new Error("Redis must not be used in postgres mode");
  }),
}));
vi.mock("@/server/postgres-state", () => ({ postgresHealth: mocks.state }));
vi.mock("@/server/redis", () => ({ redis: mocks.redis }));
import { telegramHealth } from "@/server/telegram-health";
import { TelegramBotAlert, TelegramDeliveryError, BrowserAlert } from "@/server/notifications";
import type { NewsEvent } from "@/core/types";
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});
it("reports actual DB heartbeat/checkpoint and fails closed on expiry or DB outage", async () => {
  vi.stubEnv("NEWS_SOURCE", "telegram");
  vi.stubEnv("PROCESSING_BACKEND", "postgres");
  const health = {
    connected: true,
    sources: { WalterBloomberg: true, FinancialJuice: true },
    checkedAt: new Date().toISOString(),
  };
  mocks.state.mockResolvedValue({
    raw: JSON.stringify(health),
    worker: true,
    lastProcessedMessageId: { WalterBloomberg: "10", FinancialJuice: "12" },
  });
  expect(await telegramHealth()).toMatchObject({
    connected: true,
    worker: true,
    lastProcessedMessageId: { FinancialJuice: "12" },
  });
  mocks.state.mockResolvedValue({
    raw: JSON.stringify({ ...health, checkedAt: new Date(Date.now() - 20000).toISOString() }),
    worker: false,
    lastProcessedMessageId: {},
  });
  expect((await telegramHealth()).connected).toBe(false);
  mocks.state.mockRejectedValue(new Error("DB down"));
  expect((await telegramHealth()).connected).toBe(false);
  expect(mocks.redis).not.toHaveBeenCalled();
});
it("Telegram alert honors retry_after without using Redis; browser channel needs no Redis", async () => {
  vi.stubEnv("PROCESSING_BACKEND", "postgres");
  vi.stubEnv("TELEGRAM_ALERT_BOT_TOKEN", "test-token");
  vi.stubEnv("TELEGRAM_ALERT_CHAT_ID", "test-chat");
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ ok: false, parameters: { retry_after: 47 } }, { status: 429 })),
  );
  const event = {
    id: "test",
    importanceScore: 90,
    headline: "Unit test only",
    assets: ["GOLD"],
    confidence: 58,
    items: [],
  } as unknown as NewsEvent;
  await expect(new TelegramBotAlert().send(event)).rejects.toMatchObject({ retryAfter: 47 });
  await new BrowserAlert().send(event);
  expect(mocks.redis).not.toHaveBeenCalled();
});
