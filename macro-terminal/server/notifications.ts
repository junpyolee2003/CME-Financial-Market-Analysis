import type { AlertChannel, NewsEvent } from "@/core/types";
import { priority } from "@/core/alerts";
import { requireEnv, isPostgres } from "./env";
import { db } from "./db";
import { deserialize, eventInclude } from "./repository";
import { redis } from "./redis";

export class TelegramDeliveryError extends Error {
  constructor(
    message: string,
    public retryAfter = 30,
  ) {
    super(message);
  }
}
export class TelegramBotAlert implements AlertChannel {
  name = "telegram" as const;
  async send(event: NewsEvent) {
    const token = requireEnv("TELEGRAM_ALERT_BOT_TOKEN");
    const text = `${priority(event.importanceScore)} · ${event.importanceScore}/100\n${event.headline}\n${event.assets.join(" · ")}\nConfidence ${event.confidence}/100 · ${new Set(event.items.map((i) => i.source)).size} sources reporting\n${event.items.map((i) => `${i.source}: ${i.sourceUrl}`).join("\n")}\nInitial macro interpretation; not a trade signal.`;
    const response = await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        chat_id: requireEnv("TELEGRAM_ALERT_CHAT_ID"),
        text: text.slice(0, 4000),
        link_preview_options: { is_disabled: true },
      }),
      signal: AbortSignal.timeout(15000),
    });
    const body = (await response.json()) as { ok: boolean; parameters?: { retry_after?: number } };
    if (!response.ok || !body.ok) {
      if (body.parameters?.retry_after && !isPostgres())
        await redis().set("macro:telegram-retry", "1", "EX", body.parameters.retry_after);
      throw new TelegramDeliveryError(
        `Telegram send rejected (${response.status})`,
        body.parameters?.retry_after ?? 30,
      );
    }
  }
}
export class BrowserAlert implements AlertChannel {
  name = "browser" as const;
  async send(event: NewsEvent) {
    if (isPostgres()) return; // PostgreSQL SSE polling delivers browser events.
    await redis().publish("macro:alerts", JSON.stringify({ id: event.id }));
  }
}
const channels: Record<string, AlertChannel> = {
  telegram: new TelegramBotAlert(),
  browser: new BrowserAlert(),
};
export async function dispatchNotifications() {
  const pending = await db().notificationLog.findMany({
    where: {
      status: "pending",
      attempts: { lt: 5 },
      event: { items: { some: { telegramVerified: true }, every: { telegramVerified: true } } },
    },
    include: { event: { include: eventInclude } },
    take: 20,
    orderBy: { createdAt: "asc" },
  });
  for (const log of pending) {
    if (log.channel === "telegram" && (await redis().exists("macro:telegram-retry"))) continue;
    const lock = `macro:notification:${log.id}`;
    if (!(await redis().set(lock, "sending", "EX", 30, "NX"))) continue;
    try {
      // Recheck after acquiring the lock; another dispatcher may have sent it already.
      const fresh = await db().notificationLog.findUnique({ where: { id: log.id } });
      if (fresh?.status !== "pending") continue;
      await channels[log.channel].send(deserialize(log.event));
      await db().notificationLog.update({
        where: { id: log.id },
        data: { status: "sent", sentAt: new Date(), attempts: { increment: 1 }, error: null },
      });
    } catch {
      await db().notificationLog.update({
        where: { id: log.id },
        data: {
          attempts: { increment: 1 },
          error: "Delivery failed; check channel configuration/connectivity",
          ...(log.attempts >= 4 ? { status: "failed" } : {}),
        },
      });
    } finally {
      await redis().del(lock);
    }
  }
}
