import "dotenv/config";
import { randomUUID } from "node:crypto";
import { db } from "@/server/db";
import { processNews } from "@/server/pipeline";
import { fromTelegram } from "@/sources/telegram";
import { CLAIM_INBOX } from "@/core/postgres-sql";
import { completeInbox, processorHeartbeat } from "@/server/postgres-state";
import { dispatchPostgresNotifications } from "@/server/postgres-notifications";
import { isPostgres, newsSource } from "@/server/env";
if (!isPostgres() || newsSource() !== "telegram")
  throw new Error("Postgres worker requires PROCESSING_BACKEND=postgres, NEWS_SOURCE=telegram");
let stopped = false;
process.once("SIGTERM", () => {
  stopped = true;
});
process.once("SIGINT", () => {
  stopped = true;
});
const owner = randomUUID();
let alertBusy = false;
const pulse = setInterval(
  () => void processorHeartbeat().catch(() => console.error("Processor heartbeat unavailable")),
  3000,
);
const alerts = setInterval(() => {
  if (alertBusy) return;
  alertBusy = true;
  void dispatchPostgresNotifications()
    .catch(() => console.error("Postgres alert dispatch unavailable"))
    .finally(() => {
      alertBusy = false;
    });
}, 1000);
console.info("PostgreSQL durable processor started; Redis disabled");
try {
  while (!stopped) {
    const rows = await db().$queryRawUnsafe<
      { id: string; sourceId: string; messageId: bigint; payload: unknown; attempts: number }[]
    >(CLAIM_INBOX, owner);
    const job = rows[0];
    if (!job) {
      await new Promise((r) => setTimeout(r, 200));
      continue;
    }
    try {
      const raw = fromTelegram(job.payload);
      const event = await processNews(raw);
      await completeInbox(job.id, owner, job.sourceId, job.messageId);
      console.info(
        JSON.stringify({
          source: raw.sourceId,
          headline: raw.text.split("\n")[0],
          receivedAt: raw.receivedAt,
          score: event.importanceScore,
          messageId: raw.externalId,
        }),
      );
    } catch (error) {
      console.error(
        JSON.stringify({
          type: "postgres_job_failed",
          id: job.id,
          error: error instanceof Error ? error.name : "Unknown",
          attempts: job.attempts,
        }),
      );
      await db().telegramInbox.updateMany({
        where: { id: job.id, leaseOwner: owner },
        data: {
          status: "pending",
          leaseOwner: null,
          lockedUntil: null,
          error: "Processing failed; check worker log and DB",
          availableAt: new Date(Date.now() + Math.min(60000, 1000 * 2 ** Math.min(job.attempts, 6))),
        },
      });
    }
  }
} catch (error) {
  console.error("Postgres processor stopped", error instanceof Error ? error.name : "Unknown");
  process.exitCode = 1;
} finally {
  clearInterval(pulse);
  clearInterval(alerts);
  while (alertBusy) await new Promise((r) => setTimeout(r, 50));
  await processorHeartbeat(false).catch(() => {});
  await db().$disconnect();
}
