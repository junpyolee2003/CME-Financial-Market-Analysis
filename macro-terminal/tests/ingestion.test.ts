import { afterEach, describe, expect, it, vi } from "vitest";
import { fromTelegram, FinancialJuiceSource, WalterBloombergSource } from "@/sources/telegram";
import { newsSource } from "@/server/env";
import { parseHealth } from "@/server/telegram-health";
const post = {
  telegramMessageId: 22,
  channelName: "WalterBloomberg",
  text: "CPI ABOVE EXPECTATIONS",
  publishedAt: "2026-09-30T10:00:00Z",
  receivedAt: "2026-09-30T10:00:01Z",
  messageUrl: "https://t.me/WalterBloomberg/22",
};
afterEach(() => vi.unstubAllEnvs());
describe("MTProto boundary", () => {
  it("normalizes source, ID, timestamps and original URL", async () => {
    const raw = fromTelegram(post);
    const source = new WalterBloombergSource(async () => [raw]);
    expect(await source.fetchNews()).toEqual([raw]);
    expect(source.normalize(raw)).toMatchObject({
      source: "Walter Bloomberg",
      externalId: "22",
      receivedAt: new Date(post.receivedAt).toISOString(),
      sourceUrl: post.messageUrl,
    });
    expect(() => new FinancialJuiceSource(async () => []).normalize(raw)).toThrow();
  });
  it.each([
    { channelName: "OtherChannel" },
    { messageUrl: "https://t.me/OtherChannel/22" },
    { telegramMessageId: -1 },
    { text: " " },
    { publishedAt: "invalid" },
  ])("rejects invalid envelope %j", (change) => expect(() => fromTelegram({ ...post, ...change })).toThrow());
  it("defaults to Telegram and rejects production mock", () => {
    vi.stubEnv("NEWS_SOURCE", undefined);
    expect(newsSource()).toBe("telegram");
    vi.stubEnv("NEWS_SOURCE", "mock");
    vi.stubEnv("NODE_ENV", "development");
    expect(newsSource()).toBe("mock");
    vi.stubEnv("NODE_ENV", "production");
    expect(() => newsSource()).toThrow();
  });
  it("does not accept missing, stale or partial channel health as connected", () => {
    const now = Date.now();
    const good = {
      connected: true,
      sources: { WalterBloomberg: true, FinancialJuice: true },
      checkedAt: new Date(now).toISOString(),
    };
    expect(parseHealth(null, false).connected).toBe(false);
    expect(parseHealth(JSON.stringify(good), true, now).connected).toBe(true);
    expect(parseHealth(JSON.stringify(good), true, now + 16000).connected).toBe(false);
    expect(
      parseHealth(JSON.stringify({ ...good, sources: { WalterBloomberg: true } }), true, now).connected,
    ).toBe(false);
    expect(parseHealth(JSON.stringify({ ...good, connected: false }), true, now).connected).toBe(false);
  });
});
