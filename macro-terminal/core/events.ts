import { SCORING } from "@/config/scoring";
import type { Analysis, NewsEvent, NewsItem, NormalizedNews } from "./types";
export function makeEvent(
  item: NormalizedNews,
  analysis: Analysis,
  existing?: NewsEvent,
  similarity = 1,
): NewsEvent {
  const id = existing?.id ?? `evt-${item.id}`;
  const news: NewsItem = { ...item, ...analysis, duplicateGroupId: id, similarity };
  const items = existing ? [...existing.items.filter((i) => i.id !== item.id), news] : [news];
  const strongest = items.reduce((a, b) => (a.importanceScore >= b.importanceScore ? a : b));
  const distinctSources = new Set(items.map((i) => i.sourceId)).size;
  const confidence = Math.min(
    95,
    Math.max(...items.map((i) => i.confidence)) +
      (distinctSources >= 2 ? SCORING.TWO_SOURCE_CONFIRMATION : 0),
  );
  return {
    macroImportance: Math.max(...items.map((i) => i.macroImportance ?? 0)),
    assetRelevance: Math.max(...items.map((i) => i.assetRelevance ?? 0)),
    breaking: items.some((i) => i.breaking ?? i.isBreaking),
    alertScore: Math.max(...items.map((i) => i.alertScore ?? i.importanceScore)),
    sourceCount: distinctSources,
    importanceScore: strongest.importanceScore,
    assets: [...new Set(items.flatMap((i) => i.assets))],
    categories: [...new Set(items.flatMap((i) => i.categories))],
    countries: [...new Set(items.flatMap((i) => i.countries))],
    sentiment: strongest.sentiment,
    direction: strongest.direction,
    eventType: strongest.eventType,
    isBreaking: items.some((i) => i.isBreaking),
    confidence,
    summary: strongest.summary,
    whyItMatters: strongest.whyItMatters,
    transmission: strongest.transmission,
    breakdown: strongest.breakdown,
    id,
    headline: existing?.headline ?? item.headline,
    publishedAt: existing?.publishedAt ?? item.publishedAt,
    updatedAt: new Date().toISOString(),
    items,
  };
}
