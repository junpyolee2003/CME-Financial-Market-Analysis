import { isPostgres } from "./env";
import { performance } from "node:perf_hooks";
import { normalize } from "@/core/normalize";
import { analyzer } from "@/core/analyzer";
import { findDuplicate } from "@/core/dedup";
import { makeEvent } from "@/core/events";
import { DEDUP } from "@/config/scoring";
import { SOURCES } from "@/config/sources";
import { alertChannels } from "@/core/alerts";
import type { RawNews } from "@/core/types";
import { db } from "./db";
import { deserialize, eventInclude, json, preferences } from "./repository";
import { redis } from "./redis";

export async function processNews(raw: RawNews) {
  if (!/^[1-9]\d*$/.test(raw.externalId)) throw new Error("Production accepts Telegram message IDs only");
  const start = performance.now();
  let classifiedAt: string | null = null;
  let storedAt: string | null = null;
  let last = start;
  const timings: Record<string, number> = {};
  const mark = (stage: string) => {
    const now = performance.now();
    timings[stage] = Math.round((now - last) * 100) / 100;
    last = now;
  };
  const item = normalize(raw);
  mark("normalize");
  const prefs = await preferences();
  const event = await db().$transaction(
    async (tx) => {
      // Transaction-scoped lock protects cross-source merges across multiple worker processes.
      await tx.$executeRaw`SELECT pg_advisory_xact_lock(721039)`;
      const old = await tx.newsItem.findUnique({
        where: { id: item.id },
        include: { event: { include: eventInclude } },
      });
      if (old) {
        if (!old.telegramVerified) throw new Error("Unverified legacy item ID conflict");
        classifiedAt = old.classifiedAt?.toISOString() ?? null;
        storedAt = old.storedAt?.toISOString() ?? null;
        return deserialize(old.event);
      }
      const analysis = await analyzer.analyze(item);
      classifiedAt = new Date().toISOString();
      mark("classify_score");
      const time = Date.parse(item.publishedAt);
      const candidates = await tx.newsEvent.findMany({
        where: {
          items: { some: { telegramVerified: true }, every: { telegramVerified: true } },
          publishedAt: { gte: new Date(time - DEDUP.WINDOW_MS), lte: new Date(time + DEDUP.WINDOW_MS) },
        },
        include: eventInclude,
        take: DEDUP.CANDIDATE_LIMIT,
        orderBy: { publishedAt: "desc" },
      });
      const duplicate = findDuplicate(item, candidates.map(deserialize));
      mark("deduplicate");

      const combined = makeEvent(item, analysis, duplicate?.event, duplicate?.similarity);
      const source = SOURCES[item.sourceId];
      await tx.newsSource.upsert({
        where: { id: item.sourceId },
        create: {
          id: item.sourceId,
          sourceName: source.name,
          reliability: source.reliability,
          sourceUrl: source.url,
        },
        update: {},
      });
      const { items: _items, id, headline, publishedAt, updatedAt: _updated, ...eventAnalysis } = combined;
      const data = {
        headline,
        publishedAt: new Date(publishedAt),
        importanceScore: combined.importanceScore,
        confidence: combined.confidence,
        isBreaking: combined.isBreaking,
        assets: combined.assets,
        categories: combined.categories,
        analysis: json(eventAnalysis),
      };
      await tx.newsEvent.upsert({ where: { id }, create: { id, ...data }, update: data });
      await tx.newsItem.create({
        data: {
          id: item.id,
          externalId: item.externalId,
          headline: item.headline,
          body: item.body,
          sourceId: item.sourceId,
          sourceUrl: item.sourceUrl,
          publishedAt: new Date(item.publishedAt),
          receivedAt: new Date(item.receivedAt),
          classifiedAt: new Date(classifiedAt!),
          telegramVerified: true,
          assets: analysis.assets,
          categories: analysis.categories,
          countries: analysis.countries,
          importanceScore: analysis.importanceScore,
          sentiment: analysis.sentiment,
          direction: json(analysis.direction),
          eventType: analysis.eventType,
          isBreaking: analysis.isBreaking,
          confidence: analysis.confidence,
          duplicateGroupId: id,
          similarity: duplicate?.similarity ?? 1,
          analysis: json(analysis),
        },
      });
      mark("store");
      // Durable outbox: notifications are committed with the event, before any external I/O.
      for (const channel of alertChannels(combined, prefs)) {
        await tx.notificationLog.upsert({
          where: { eventId_channel: { eventId: id, channel } },
          create: { eventId: id, channel },
          update: {},
        });
      }
      mark("alert_outbox");
      return combined;
    },
    { timeout: 15000 },
  );
  storedAt ??= new Date().toISOString();
  await db().newsItem.update({ where: { id: item.id }, data: { storedAt: new Date(storedAt) } });
  if (isPostgres()) {
    console.info(
      JSON.stringify({
        type: "pipeline_stored",
        itemId: item.id,
        receivedAt: item.receivedAt,
        classifiedAt,
        storedAt,
        stagesMs: timings,
      }),
    );
    return event;
  }
  await redis().publish("macro:events", JSON.stringify({ eventId: event.id, updatedAt: event.updatedAt }));
  const pushedAt = new Date().toISOString();
  await db().newsItem.update({ where: { id: item.id }, data: { pushedAt: new Date(pushedAt) } });
  mark("push");
  const totalMs = Math.round(performance.now() - start);
  const receivedToPushMs = Date.now() - Date.parse(item.receivedAt);
  console.info(
    JSON.stringify({
      type: "pipeline_latency",
      receivedAt: item.receivedAt,
      classifiedAt,
      storedAt,
      pushedAt,
      itemId: item.id,
      stagesMs: timings,
      totalMs,
      receivedToPushMs,
    }),
  );
  await redis().lpush(
    "macro:latency",
    JSON.stringify({ totalMs, receivedToPushMs, stagesMs: timings, at: new Date().toISOString() }),
  );
  await redis().ltrim("macro:latency", 0, 199);
  return event;
}
