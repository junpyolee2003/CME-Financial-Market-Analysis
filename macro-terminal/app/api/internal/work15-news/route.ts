import { timingSafeEqual } from "node:crypto";
import { db } from "@/server/db";
export const dynamic = "force-dynamic";
export const runtime = "nodejs";

function validToken(given: string | null): boolean {
  const expected = process.env.WORK15_NEWS_FEED_TOKEN ?? "";
  if (expected.length < 32 || !given?.startsWith("Bearer ")) return false;
  const a = Buffer.from(given.slice(7)), b = Buffer.from(expected);
  return a.length === b.length && timingSafeEqual(a, b);
}

export async function GET(request: Request) {
  if (!validToken(request.headers.get("authorization")))
    return Response.json({ error: "Unauthorized" }, { status: 401, headers: { "Cache-Control": "no-store" } });
  try {
    const u = new URL(request.url);
    const since = u.searchParams.get("since");
    const afterId = u.searchParams.get("after_id") ?? "";
    if (afterId.length > 200 || (afterId && !since) || (since && (!Number.isFinite(Date.parse(since)) || Date.parse(since) > Date.now())))
      return Response.json({ error: "Invalid since" }, { status: 400 });
    const items = await db().newsItem.findMany({
      where: { telegramVerified: true, storedAt: { not: null }, ...(since ? { OR: [
        { storedAt: { gt: new Date(since) } },
        { storedAt: new Date(since), id: { gt: afterId } },
      ] } : {}) },
      orderBy: [{ storedAt: "asc" }, { id: "asc" }],
      take: 200,
      select: { id: true, externalId: true, sourceId: true, body: true, headline: true,
        publishedAt: true, receivedAt: true, classifiedAt: true, storedAt: true,
        importanceScore: true, confidence: true, sentiment: true, direction: true,
        telegramVerified: true },
    });
    return Response.json({ schema: "gold.work15.news.v1", items }, { headers: { "Cache-Control": "no-store" } });
  } catch {
    return Response.json({ error: "Feed temporarily unavailable" }, { status: 503, headers: { "Cache-Control": "no-store" } });
  }
}
