import { db } from "./db";
import { json } from "./repository";
import { ADVANCE_CHECKPOINT } from "@/core/postgres-sql";
export async function processorHeartbeat(connected = true) {
  const data = { payload: json({ connected }), updatedAt: new Date() };
  await db().workerHealth.upsert({
    where: { name: "processor" },
    create: { name: "processor", ...data },
    update: data,
  });
}
export async function completeInbox(id: string, leaseOwner: string, sourceId: string, messageId: bigint) {
  await db().$transaction(async (tx) => {
    const changed = await tx.telegramInbox.updateMany({
      where: { id, leaseOwner, status: "processing" },
      data: { status: "done", lockedUntil: null, leaseOwner: null, error: null },
    });
    if (changed.count !== 1) throw new Error("Inbox lease lost; checkpoint not advanced");
    await tx.$executeRawUnsafe(ADVANCE_CHECKPOINT, sourceId, messageId);
  });
}
export async function postgresHealth() {
  const [health, processor, checkpoints] = await Promise.all([
    db().workerHealth.findUnique({ where: { name: "telegram" } }),
    db().workerHealth.findUnique({ where: { name: "processor" } }),
    db().telegramCheckpoint.findMany(),
  ]);
  const worker =
    !!processor &&
    Date.now() - processor.updatedAt.getTime() < 15000 &&
    (processor.payload as { connected?: boolean }).connected === true;
  return {
    raw: health
      ? JSON.stringify({ ...(health.payload as object), checkedAt: health.updatedAt.toISOString() })
      : null,
    worker,
    lastProcessedMessageId: Object.fromEntries(
      ["WalterBloomberg", "FinancialJuice"].map((id) => [
        id,
        checkpoints.find((c) => c.sourceId === id)?.lastProcessedMessageId.toString() ?? "0",
      ]),
    ),
  };
}
export async function markPostgresPushed(eventIds: string[]) {
  await db().newsItem.updateMany({
    where: { duplicateGroupId: { in: eventIds }, pushedAt: null, telegramVerified: true },
    data: { pushedAt: new Date() },
  });
  await db().notificationLog.updateMany({
    where: { eventId: { in: eventIds }, channel: "browser", status: "pending" },
    data: { status: "sent", sentAt: new Date() },
  });
}
