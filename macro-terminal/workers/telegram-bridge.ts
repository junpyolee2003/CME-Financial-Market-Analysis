import { randomUUID } from "node:crypto";
import { redis, queue } from "@/server/redis";
import { fromTelegram } from "@/sources/telegram";
const STREAM = "macro:telegram:inbox",
  GROUP = "macro-processors";
type Entries = [string, string[]][];
export async function bridgeTelegram(signal: AbortSignal) {
  const connection = redis().duplicate();
  const consumer = randomUUID();
  try {
    try {
      await connection.xgroup("CREATE", STREAM, GROUP, "0", "MKSTREAM");
    } catch (e) {
      if (!(e instanceof Error) || !e.message.includes("BUSYGROUP")) throw e;
    }
    let cursor = "0-0";
    while (!signal.aborted) {
      const reclaimed = (await connection.xautoclaim(
        STREAM,
        GROUP,
        consumer,
        30000,
        cursor,
        "COUNT",
        100,
      )) as [string, Entries];
      cursor = reclaimed[0];
      const batches = reclaimed[1].length
        ? reclaimed[1]
        : ((
            (await connection.xreadgroup(
              "GROUP",
              GROUP,
              consumer,
              "COUNT",
              100,
              "BLOCK",
              1000,
              "STREAMS",
              STREAM,
              ">",
            )) as [string, Entries][] | null
          )?.[0]?.[1] ?? []);
      for (const [id, fields] of batches) {
        let raw;
        try {
          raw = fromTelegram(JSON.parse(fields[fields.indexOf("payload") + 1]));
        } catch {
          console.error(JSON.stringify({ type: "invalid_telegram_envelope", streamId: id }));
          await connection.xadd("macro:telegram:rejected", "MAXLEN", "~", 100, "*", "streamId", id);
          await connection.xack(STREAM, GROUP, id);
          await connection.xdel(STREAM, id);
          continue;
        }
        await queue().add("telegram", raw, {
          jobId: `${raw.sourceId}-${raw.externalId}`,
          attempts: 10,
          backoff: { type: "exponential", delay: 1000 },
          removeOnComplete: 1000,
        });
        await connection.xack(STREAM, GROUP, id);
        await connection.xdel(STREAM, id);
      }
    }
  } finally {
    connection.disconnect();
  }
}
