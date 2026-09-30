import "dotenv/config";
import { db } from "@/server/db";
import { ASSETS, CATEGORIES } from "@/core/types";
import { SOURCES } from "@/config/sources";
import { ASSET_PAGES } from "@/config/assets";
import { DEFAULT_PREFERENCES } from "@/core/demo";
import { marketProvider } from "@/server/market";

async function seed() {
  if (process.argv.includes("--demo"))
    throw new Error("DB demo seeding disabled. Use NEWS_SOURCE=mock in development (in-memory).");
  for (const [id, source] of Object.entries(SOURCES))
    await db().newsSource.upsert({
      where: { id },
      create: { id, sourceName: source.name, reliability: source.reliability, sourceUrl: source.url },
      update: {},
    });
  for (const symbol of ASSETS)
    await db().asset.upsert({
      where: { symbol },
      create: {
        symbol,
        name: symbol,
        drivers: Object.values(ASSET_PAGES).find((a) => a.asset === symbol)?.drivers ?? [],
      },
      update: {},
    });
  for (const code of CATEGORIES)
    await db().category.upsert({ where: { code }, create: { code, name: code }, update: {} });
  await db().setting.upsert({
    where: { key: "threshold" },
    create: { key: "threshold", value: 80 },
    update: {},
  });
  for (const keyword of DEFAULT_PREFERENCES.keywords)
    await db().userKeyword.upsert({ where: { keyword }, create: { keyword }, update: {} });
  for (const quote of await marketProvider.getSnapshot()) {
    const { label: _label, ...data } = quote;
    await db().marketData.upsert({ where: { symbol: data.symbol }, create: data, update: {} });
  }
  console.info("Reference data seeded; no synthetic news was inserted.");
}
seed()
  .catch(() => {
    console.error("Seed failed. Check database connectivity and migrations.");
    process.exitCode = 1;
  })
  .finally(() => db().$disconnect());
