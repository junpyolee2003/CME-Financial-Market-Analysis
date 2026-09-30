import "dotenv/config";
import { bridgeTelegram } from "./telegram-bridge";
import { Worker } from "bullmq";
import { z } from "zod";
import { NEWS_QUEUE, redis, queue } from "@/server/redis";
import { processNews } from "@/server/pipeline";
import { dispatchNotifications } from "@/server/notifications";
import { db } from "@/server/db";
import { isDemo } from "@/server/env";
if (isDemo()) throw new Error("Set NEWS_SOURCE=telegram; mock mode does not require a worker");
const rawSchema = z.object({
  externalId: z.string().regex(/^[1-9]\d*$/),
  text: z.string().min(1).max(16000),
  sourceId: z.enum(["WalterBloomberg", "FinancialJuice"]),
  publishedAt: z.iso.datetime(),
  receivedAt: z.iso.datetime().optional(),
});
const controller = new AbortController();
const bridge = bridgeTelegram(controller.signal).catch((error) => {
  console.error("Telegram stream bridge stopped", error instanceof Error ? error.name : "UnknownError");
  process.exitCode = 1;
  void shutdown();
});
const worker = new Worker(NEWS_QUEUE, async (job) => processNews(rawSchema.parse(job.data)), {
  connection: redis(),
  concurrency: 1,
});
worker.on("failed", (job) =>
  console.error(JSON.stringify({ type: "job_failed", id: job?.id, attempts: job?.attemptsMade })),
);
worker.on("error", () => console.error("Worker connection error"));
let dispatching = false;
const tick = setInterval(async () => {
  if (dispatching) return;
  dispatching = true;
  try {
    await redis().set("macro:worker", new Date().toISOString(), "EX", 10);
    await dispatchNotifications();
  } catch {
    console.error("Outbox dispatch failed; will retry");
  } finally {
    dispatching = false;
  }
}, 1000);
async function shutdown() {
  controller.abort();
  clearInterval(tick);
  await worker.close();
  await db().$disconnect();
  await queue().close();
  await redis().quit();
}
process.once("SIGINT", () => {
  void shutdown();
});
process.once("SIGTERM", () => {
  void shutdown();
});
console.info("Macro processor started; concurrency=1, durable notification outbox enabled");
