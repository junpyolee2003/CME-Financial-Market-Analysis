import { DEDUP } from "@/config/scoring";
import type { NewsEvent, NormalizedNews } from "./types";

const STOP = new Set(
  "a an the of on in near at to for and by as with us reports reported announces agrees forces launches yoy est expected versus vs breaking new".split(
    " ",
  ),
);
export function canonical(text: string): string[] {
  return (
    text
      .toLowerCase()
      .replace(/israeli/g, "israel")
      .replace(/iranian/g, "iran")
      .replace(/strikes?|attacks?|explosion/g, "incident")
      .replace(/infrastructure|facilit(?:y|ies)|site/g, "facility")
      .replace(/oil|energy/g, "energy")
      .replace(/output/g, "production")
      .replace(/unexpected/g, "surprise")
      .replace(/opec\+/g, "opec")
      .replace(/consumer price index/g, "cpi")
      .replace(/non.?farm payrolls/g, "nfp")
      .match(/[a-z]+|[+-]?\d+(?:\.\d+)?/g)
      ?.filter((x) => !STOP.has(x)) ?? []
  );
}
function incompatible(a: string, b: string): boolean {
  const polarity = [
    /\b(no|not|denies|denied|false)\b/i,
    /ceasefire|peace deal/i,
    /production increase|output increase|raises production/i,
    /production cut|output cut|cuts production/i,
    /core (cpi|pce)/i,
    /\bmom\b|month.over.month/i,
    /\byoy\b|year.over.year/i,
    /forecast|preview|scheduled|tomorrow|next week/i,
  ];
  // An omitted YOY is compatible with a YOY report, but MOM and YOY explicitly conflict.
  if (
    (/\bmom\b|month.over.month/i.test(a) && /\byoy\b|year.over.year/i.test(b)) ||
    (/\bmom\b|month.over.month/i.test(b) && /\byoy\b|year.over.year/i.test(a))
  )
    return true;
  if (polarity.filter((_, i) => i !== 5 && i !== 6).some((re) => re.test(a) !== re.test(b))) return true;
  const numbers = (t: string) =>
    t
      .match(/[+-]?\d+(?:\.\d+)?/g)
      ?.sort()
      .join("|") ?? "";
  if (numbers(a) !== numbers(b)) return true;
  for (const group of [
    ["iran", "iraq", "ukraine", "russia"],
    ["freeport", "sabine", "corpus"],
    ["cpi", "pce", "gdp", "ism", "nfp"],
  ]) {
    const aa = group.filter((s) => a.toLowerCase().includes(s));
    const bb = group.filter((s) => b.toLowerCase().includes(s));
    if (aa.length && bb.length && !aa.some((s) => bb.includes(s))) return true;
  }
  return false;
}
export function headlineSimilarity(a: string, b: string): number {
  if (incompatible(a, b)) return 0;
  const left = new Set(canonical(a)),
    right = new Set(canonical(b));
  const overlap = [...left].filter((x) => right.has(x)).length;
  if (overlap < 2) return a.toLowerCase() === b.toLowerCase() ? 1 : 0;
  return (2 * overlap) / (left.size + right.size);
}
export function findDuplicate(
  item: NormalizedNews,
  candidates: NewsEvent[],
): { event: NewsEvent; similarity: number } | null {
  let best: { event: NewsEvent; similarity: number } | null = null;
  for (const event of candidates) {
    if (Math.abs(Date.parse(item.publishedAt) - Date.parse(event.publishedAt)) > DEDUP.WINDOW_MS) continue;
    // Compare to the original anchor; prevents chains of weak matches merging unrelated stories.
    const similarity = headlineSimilarity(item.headline, event.headline);
    if (similarity >= DEDUP.THRESHOLD && (!best || similarity > best.similarity))
      best = { event, similarity };
  }
  return best;
}
