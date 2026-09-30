import { readFile } from "node:fs/promises";
import { PGlite } from "@electric-sql/pglite";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
let database: PGlite;
beforeAll(async () => {
  database = new PGlite();
  await database.exec(
    await readFile(
      new URL("../prisma/migrations/202609300001_initial/migration.sql", import.meta.url),
      "utf8",
    ),
  );
  await database.exec(
    await readFile(
      new URL("../prisma/migrations/202609300002_telegram/migration.sql", import.meta.url),
      "utf8",
    ),
  );
}, 30000);
afterAll(async () => {
  await database?.close();
});
describe("PostgreSQL migration and data invariants (PGlite)", () => {
  it("adds provenance with safe legacy default and nullable real timestamps", async () => {
    const result = await database.query<{ column_name: string; column_default: string }>(
      `SELECT column_name, column_default FROM information_schema.columns WHERE table_name = 'NewsItem'`,
    );
    expect(result.rows.find((r) => r.column_name === "telegramVerified")?.column_default).toBe("false");
    expect(result.rows.map((r) => r.column_name)).toEqual(
      expect.arrayContaining(["classifiedAt", "storedAt", "pushedAt"]),
    );
  });
  it("creates all persistent tables", async () => {
    const result = await database.query<{ table_name: string }>(
      "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'",
    );
    expect(result.rows.map((r) => r.table_name)).toEqual(
      expect.arrayContaining([
        "NewsItem",
        "NewsSource",
        "NewsEvent",
        "Asset",
        "Category",
        "AlertRule",
        "UserKeyword",
        "NotificationLog",
        "MarketData",
        "Setting",
      ]),
    );
  });
  it("enforces one notification per event/channel and retains separate channel deliveries", async () => {
    await database.exec(
      `INSERT INTO "NewsEvent" ("id", "headline", "publishedAt", "updatedAt", "importanceScore", "confidence", "isBreaking", "assets", "categories", "analysis") VALUES ('event-1', 'CPI', now(), now(), 90, 88, true, ARRAY['GOLD'], ARRAY['INFLATION'], '{}');`,
    );
    await database.exec(
      `INSERT INTO "NotificationLog" ("id", "eventId", "channel") VALUES ('n1', 'event-1', 'telegram');`,
    );
    await expect(
      database.exec(
        `INSERT INTO "NotificationLog" ("id", "eventId", "channel") VALUES ('n2', 'event-1', 'telegram');`,
      ),
    ).rejects.toThrow();
    await database.exec(
      `INSERT INTO "NotificationLog" ("id", "eventId", "channel") VALUES ('n3', 'event-1', 'browser');`,
    );
    expect(
      (await database.query<{ count: number }>(`SELECT count(*)::int AS count FROM "NotificationLog"`))
        .rows[0].count,
    ).toBe(2);
  });
  it("rejects orphaned notification events", async () => {
    await expect(
      database.exec(
        `INSERT INTO "NotificationLog" ("id", "eventId", "channel") VALUES ('orphan', 'missing', 'browser');`,
      ),
    ).rejects.toThrow();
  });
  it("supports indexed asset arrays and case-insensitive body search", async () => {
    const result = await database.query<{ id: string }>(
      `SELECT "id" FROM "NewsEvent" WHERE "assets" @> ARRAY['GOLD'] AND "headline" ILIKE '%cpi%'`,
    );
    expect(result.rows).toEqual([{ id: "event-1" }]);
  });
});
