import { randomUUID } from "node:crypto";
import { db } from "./db";
import { TelegramBotAlert, TelegramDeliveryError } from "./notifications";
import { deserialize, eventInclude } from "./repository";
export async function dispatchPostgresNotifications() {
  const owner = randomUUID();
  const rows = await db().$queryRawUnsafe<{ id: string }[]>(
    `WITH candidates AS (
 SELECT id FROM "NotificationLog" WHERE channel='telegram' AND status='pending' AND attempts<5 AND "retryAt"<=now() AND ("lockedUntil" IS NULL OR "lockedUntil"<now())
 ORDER BY "createdAt" FOR UPDATE SKIP LOCKED LIMIT 1)
 UPDATE "NotificationLog" n SET "lockedUntil"=now()+interval '60 seconds',"leaseOwner"=$1 FROM candidates c WHERE n.id=c.id RETURNING n.id`,
    owner,
  );
  for (const row of rows) {
    const log = await db().notificationLog.findUnique({
      where: { id: row.id },
      include: { event: { include: eventInclude } },
    });
    if (!log) continue;
    try {
      if (!log.event.items.length || log.event.items.some((i) => !i.telegramVerified))
        throw new Error("Unverified event");
      await new TelegramBotAlert().send(deserialize(log.event));
      await db().notificationLog.updateMany({
        where: { id: log.id, leaseOwner: owner },
        data: {
          status: "sent",
          sentAt: new Date(),
          attempts: { increment: 1 },
          lockedUntil: null,
          leaseOwner: null,
          error: null,
        },
      });
    } catch (error) {
      await db().notificationLog.updateMany({
        where: { id: log.id, leaseOwner: owner },
        data: {
          attempts: { increment: 1 },
          status: log.attempts >= 4 ? "failed" : "pending",
          error: "Delivery failed; check outgoing bot settings",
          lockedUntil: null,
          leaseOwner: null,
          retryAt: new Date(
            Date.now() + 1000 * (error instanceof TelegramDeliveryError ? error.retryAfter : 30),
          ),
        },
      });
    }
  }
}
