import { Redis } from "ioredis";
import { Queue } from "bullmq";
export const NEWS_QUEUE = "macro-news";
const globals = globalThis as unknown as { macroRedis?: Redis; macroQueue?: Queue };
export function redis(): Redis {
  return (globals.macroRedis ??= new Redis(process.env.REDIS_URL ?? "redis://localhost:6379", {
    maxRetriesPerRequest: null,
  }));
}
export function queue(): Queue {
  return (globals.macroQueue ??= new Queue(NEWS_QUEUE, { connection: redis() }));
}
