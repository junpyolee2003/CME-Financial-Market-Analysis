import { PGlite } from "@electric-sql/pglite";
import { readFile } from "node:fs/promises";
import { beforeAll, afterAll, it, expect } from "vitest";
import { CLAIM_INBOX, ADVANCE_CHECKPOINT, LOGIN_RATE_LIMIT } from "@/core/postgres-sql";
let pg: PGlite;
beforeAll(async () => {
  pg = new PGlite();
  for (const name of ["202609300001_initial", "202609300002_telegram", "202610010001_postgres_worker"])
    await pg.exec(
      await readFile(new URL(`../prisma/migrations/${name}/migration.sql`, import.meta.url), "utf8"),
    );
}, 30000);
afterAll(() => pg.close());
it("durable queue rejects duplicates and does not skip a failed earlier message", async () => {
  await pg.exec(
    `INSERT INTO "TelegramInbox" (id,"sourceId","messageId",payload) VALUES ('w10','WalterBloomberg',10,'{}'),('w11','WalterBloomberg',11,'{}')`,
  );
  await expect(
    pg.exec(
      `INSERT INTO "TelegramInbox" (id,"sourceId","messageId",payload) VALUES ('dup','WalterBloomberg',10,'{}')`,
    ),
  ).rejects.toThrow();
  const claim = await pg.query<{ id: string }>(CLAIM_INBOX, ["owner1"]);
  expect(claim.rows[0].id).toBe("w10");
  expect((await pg.query(CLAIM_INBOX, ["owner2"])).rows).toEqual([]);
  await pg.exec(`UPDATE "TelegramInbox" SET "lockedUntil"=now()-interval '1 minute' WHERE id='w10'`);
  expect((await pg.query<{ id: string }>(CLAIM_INBOX, ["owner2"])).rows[0].id).toBe("w10");
  await pg.exec(`UPDATE "TelegramInbox" SET status='done' WHERE id='w10'`);
  expect((await pg.query<{ id: string }>(CLAIM_INBOX, ["owner3"])).rows[0].id).toBe("w11");
});
it("checkpoints are monotonic and transaction rollback does not skip posts", async () => {
  await pg.query(ADVANCE_CHECKPOINT, ["WalterBloomberg", 10]);
  await pg.query(ADVANCE_CHECKPOINT, ["WalterBloomberg", 9]);
  await expect(
    pg.transaction(async (tx) => {
      await tx.query(ADVANCE_CHECKPOINT, ["WalterBloomberg", 11]);
      throw new Error("simulated failed commit");
    }),
  ).rejects.toThrow();
  const checkpoint = await pg.query<{ id: string }>(
    `SELECT "lastProcessedMessageId"::text AS id FROM "TelegramCheckpoint" WHERE "sourceId"='WalterBloomberg'`,
  );
  expect(checkpoint.rows[0].id).toBe("10");
});
it("login throttle persists across callers without Redis", async () => {
  expect((await pg.query<{ count: number }>(LOGIN_RATE_LIMIT)).rows[0].count).toBe(1);
  expect((await pg.query<{ count: number }>(LOGIN_RATE_LIMIT)).rows[0].count).toBe(2);
  await pg.exec(`UPDATE "LoginBucket" SET "expiresAt"=now()-interval '1 second'`);
  expect((await pg.query<{ count: number }>(LOGIN_RATE_LIMIT)).rows[0].count).toBe(1);
});
