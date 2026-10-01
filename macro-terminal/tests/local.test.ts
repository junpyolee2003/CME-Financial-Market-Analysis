import { afterAll, beforeAll, expect, it, vi } from "vitest";
import { LocalStore } from "@/server/local-store";
import { authorized } from "@/server/auth";
const store = new LocalStore();
beforeAll(() => store.init(), 30000);
afterAll(() => store.database.close());
const envelope = (channelName: string, id: number, text: string) => ({
  channelName,
  telegramMessageId: id,
  text,
  publishedAt: new Date().toISOString(),
  receivedAt: new Date().toISOString(),
  messageUrl: `https://t.me/${channelName}/${id}`,
});
it("local isolated test DB merges sources, preserves originals, and retries idempotently", async () => {
  const first = envelope("WalterBloomberg", 1, "ISRAEL STRIKES IRAN ENERGY FACILITY");
  const second = envelope("FinancialJuice", 2, "ISRAELI FORCES ATTACK IRANIAN ENERGY SITE");
  const [a, b] = await Promise.all([store.ingest(first), store.ingest(second)]);
  expect(a.id).toBe(b.id);
  expect(b.sourceCount).toBe(2);
  expect(b.confidence).toBeGreaterThan(a.confidence);
  await store.ingest(first);
  const checkpoints = await store.checkpoints();
  expect(checkpoints.WalterBloomberg.lastProcessedMessageId).toBe("1");
  expect(checkpoints.FinancialJuice.lastProcessedMessageId).toBe("2");
  const events = await store.events({ q: "iran", asset: "GOLD" });
  expect(events).toHaveLength(1);
  expect(events[0].items).toHaveLength(2);
  expect(events[0].items.every((i) => i.classifiedAt && i.storedAt)).toBe(true);
  expect(events[0].items.some((i) => i.pushedAt)).toBe(false);
  await store.pushed([b.id]);
  expect((await store.events())[0].items.every((i) => i.pushedAt)).toBe(true);
  expect((await store.analytics()).confirmed).toBe(1);
});
it("stores preferences without Redis and rejects invalid channel input", async () => {
  await store.savePreferences({ threshold: 70, keywords: ["LNG"], rules: [] });
  expect((await store.preferences()).threshold).toBe(70);
  await expect(store.ingest(envelope("Unknown", 3, "ignored"))).rejects.toThrow();
  expect(await store.events({ minimum: 100 })).toEqual([]);
});
it("local auth requires loopback and does not enable production bypass", () => {
  vi.stubEnv("PROCESSING_BACKEND", "local");
  vi.stubEnv("NODE_ENV", "development");
  vi.stubEnv("NEWS_SOURCE", "telegram");
  vi.stubEnv("TERMINAL_PASSWORD", "");
  expect(authorized(new Request("http://localhost:3002/api/events"))).toBe(true);
  expect(
    authorized(
      new Request("http://localhost:3002/api/events", { headers: { "sec-fetch-site": "cross-site" } }),
    ),
  ).toBe(false);
  expect(authorized(new Request("https://example.org/api/events"))).toBe(false);
  vi.stubEnv("NODE_ENV", "production");
  expect(authorized(new Request("http://localhost:3002/api/events"))).toBe(false);
  vi.unstubAllEnvs();
});
