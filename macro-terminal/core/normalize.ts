import { SOURCES } from "@/config/sources";
import type { NormalizedNews, RawNews } from "./types";
export function normalize(raw: RawNews): NormalizedNews {
  const source = SOURCES[raw.sourceId];
  if (!source || !raw.text.trim() || !raw.externalId) throw new Error("Invalid news payload");
  const published = new Date(raw.publishedAt);
  const received = raw.receivedAt ? new Date(raw.receivedAt) : new Date();
  if (!Number.isFinite(published.getTime()) || !Number.isFinite(received.getTime()))
    throw new Error("Invalid timestamp");
  const body = raw.text
    .replace(/\r/g, "")
    .replace(/[\u200B-\u200D\uFEFF]/g, "")
    .trim()
    .slice(0, 16000);
  return {
    id: `${raw.sourceId}-${raw.externalId}`,
    externalId: raw.externalId,
    sourceId: raw.sourceId,
    source: source.name,
    sourceReliability: source.reliability,
    sourceUrl: /^\d+$/.test(raw.externalId) ? `https://t.me/${raw.sourceId}/${raw.externalId}` : source.url,
    headline: body.split("\n").find(Boolean)!.slice(0, 500),
    body,
    publishedAt: published.toISOString(),
    receivedAt: received.toISOString(),
  };
}
