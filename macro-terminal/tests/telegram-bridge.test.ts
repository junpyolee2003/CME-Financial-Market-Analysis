import { afterEach, expect, it, vi } from "vitest";
const mocks = vi.hoisted(() => ({ connection: { xgroup: vi.fn(), xautoclaim: vi.fn(), xreadgroup: vi.fn(), xack: vi.fn(), xdel: vi.fn(), disconnect: vi.fn() }, add: vi.fn() }));
vi.mock("@/server/redis", () => ({ redis: () => ({ duplicate: () => mocks.connection }), queue: () => ({ add: mocks.add }) }));
import { bridgeTelegram } from "@/workers/telegram-bridge";
afterEach(() => vi.resetAllMocks());
function arrange() {
  const controller = new AbortController();
  const payload = { telegramMessageId: 123, channelName: "FinancialJuice", text: "FREEPORT LNG REPORTS OUTAGE", publishedAt: "2026-09-30T10:00:00Z", receivedAt: "2026-09-30T10:00:01Z", messageUrl: "https://t.me/FinancialJuice/123" };
  mocks.connection.xautoclaim.mockResolvedValue(["0-0", [["1-0", ["payload", JSON.stringify(payload)]]]]);
  mocks.connection.xdel.mockImplementation(async () => { controller.abort(); });
  return controller;
}
it("acknowledges reclaimed messages only after durable BullMQ enqueue", async () => {
  const controller = arrange();
  await bridgeTelegram(controller.signal);
  expect(mocks.add).toHaveBeenCalledWith("telegram", expect.objectContaining({ sourceId: "FinancialJuice", externalId: "123" }), expect.objectContaining({ jobId: "FinancialJuice-123" }));
  expect(mocks.add.mock.invocationCallOrder[0]).toBeLessThan(mocks.connection.xack.mock.invocationCallOrder[0]);
  expect(mocks.connection.disconnect).toHaveBeenCalled();
});
it("retains pending stream message if queue persistence fails", async () => {
  const controller = arrange();
  mocks.add.mockRejectedValue(new Error("Redis unavailable"));
  await expect(bridgeTelegram(controller.signal)).rejects.toThrow("Redis unavailable");
  expect(mocks.connection.xack).not.toHaveBeenCalled();
  expect(mocks.connection.xdel).not.toHaveBeenCalled();
});
