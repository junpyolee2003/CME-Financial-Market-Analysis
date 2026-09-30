import { isLocal, localRequest } from "./local";
import type { Analysis, NewsEvent, NewsItem, Preferences } from "@/core/types";
import { DEFAULT_PREFERENCES } from "@/core/demo";
import { isDemo } from "./env";
import { demoStore } from "./demo-store";
import { db } from "./db";
import type { Prisma } from "@/generated/prisma/client";

export const json = (value: unknown) => JSON.parse(JSON.stringify(value)) as Prisma.InputJsonValue;
type EventRecord = Prisma.NewsEventGetPayload<{ include: { items: { include: { source: true } } } }>;
export function deserialize(row: EventRecord): NewsEvent {
  const analysis = row.analysis as unknown as Analysis;
  return {
    ...analysis,
    sourceCount: new Set(row.items.map((i) => i.sourceId)).size,
    id: row.id,
    headline: row.headline,
    importanceScore: row.importanceScore,
    confidence: row.confidence,
    isBreaking: row.isBreaking,
    publishedAt: row.publishedAt.toISOString(),
    updatedAt: row.updatedAt.toISOString(),
    items: row.items.map((i) => ({
      ...(i.analysis as unknown as Analysis),
      id: i.id,
      externalId: i.externalId,
      headline: i.headline,
      body: i.body,
      source: i.source.sourceName,
      sourceId: i.sourceId as NewsItem["sourceId"],
      sourceReliability: i.source.reliability,
      sourceUrl: i.sourceUrl,
      publishedAt: i.publishedAt.toISOString(),
      receivedAt: i.receivedAt.toISOString(),
      classifiedAt: i.classifiedAt?.toISOString() ?? null,
      storedAt: i.storedAt?.toISOString() ?? null,
      pushedAt: i.pushedAt?.toISOString() ?? null,
      duplicateGroupId: row.id,
      similarity: i.similarity,
    })),
  };
}
export const eventInclude = { items: { include: { source: true }, orderBy: { receivedAt: "asc" as const } } };
export async function listEvents(
  options: { q?: string; asset?: string; minimum?: number; cursor?: string } = {},
): Promise<NewsEvent[]> {
  if (isLocal()) return localRequest<NewsEvent[]>("/events", options);
  if (isDemo())
    return demoStore().events.filter(
      (e) =>
        (!options.asset || e.assets.some((a) => a === options.asset)) &&
        e.importanceScore >= (options.minimum ?? 0) &&
        (!options.q || e.items.some((i) => i.body.toLowerCase().includes(options.q!.toLowerCase()))),
    );
  const rows = await db().newsEvent.findMany({
    where: {
      AND: [{ items: { some: { telegramVerified: true }, every: { telegramVerified: true } } }],
      ...(options.asset ? { assets: { has: options.asset } } : {}),
      importanceScore: { gte: options.minimum ?? 0 },
      ...(options.q
        ? { items: { some: { body: { contains: options.q.slice(0, 200), mode: "insensitive" } } } }
        : {}),
      ...(options.cursor ? { publishedAt: { lt: new Date(options.cursor) } } : {}),
    },
    include: eventInclude,
    orderBy: [{ publishedAt: "desc" }, { id: "desc" }],
    take: 150,
  });
  return rows.map(deserialize);
}
export async function preferences(): Promise<Preferences> {
  if (isLocal()) return localRequest<Preferences>("/preferences");
  if (isDemo()) return demoStore().preferences;
  const [setting, keywords, rules] = await Promise.all([
    db().setting.findUnique({ where: { key: "threshold" } }),
    db().userKeyword.findMany(),
    db().alertRule.findMany({ orderBy: { createdAt: "asc" } }),
  ]);
  return {
    threshold: Number(setting?.value ?? DEFAULT_PREFERENCES.threshold),
    keywords: keywords.map((k) => k.keyword),
    rules: rules as Preferences["rules"],
  };
}
export async function savePreferences(value: Preferences) {
  if (isLocal()) {
    await localRequest("/preferences", value);
    return;
  }
  if (isDemo()) {
    demoStore().preferences = value;
    return;
  }
  await db().$transaction(async (tx) => {
    await tx.setting.upsert({
      where: { key: "threshold" },
      create: { key: "threshold", value: value.threshold },
      update: { value: value.threshold },
    });
    await tx.userKeyword.deleteMany();
    if (value.keywords.length)
      await tx.userKeyword.createMany({
        data: value.keywords.map((keyword) => ({ keyword })),
        skipDuplicates: true,
      });
    await tx.alertRule.deleteMany();
    if (value.rules.length) await tx.alertRule.createMany({ data: value.rules });
  });
}
