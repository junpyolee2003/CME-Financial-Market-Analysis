import { isLocal, localRequest } from "@/server/local";
import { guard } from "@/server/auth";
import { isDemo, isPostgres } from "@/server/env";
import { redis } from "@/server/redis";
import { listEvents } from "@/server/repository";
import { db } from "@/server/db";
export const dynamic = "force-dynamic";
export async function GET(request: Request) {
  const rejected = guard(request);
  if (rejected) return rejected;
  try {
    if (isLocal()) return Response.json(await localRequest("/analytics"));
    const events = await listEvents();
    const latency = isDemo()
      ? []
      : isPostgres()
        ? events.flatMap((e) =>
            e.items
              .filter((i) => i.pushedAt)
              .map((i) => ({
                totalMs: Date.parse(i.storedAt!) - Date.parse(i.receivedAt),
                receivedToPushMs: Date.parse(i.pushedAt!) - Date.parse(i.receivedAt),
                at: i.pushedAt!,
              })),
          )
        : (await redis().lrange("macro:latency", 0, 199)).map(
            (s) => JSON.parse(s) as { totalMs: number; receivedToPushMs: number; at: string },
          );
    const sorted = latency.map((x) => x.receivedToPushMs).sort((a, b) => a - b);
    const notifications = isDemo()
      ? []
      : await db().notificationLog.findMany({
          select: {
            id: true,
            eventId: true,
            channel: true,
            status: true,
            attempts: true,
            error: true,
            createdAt: true,
          },
          take: 30,
          orderBy: { createdAt: "desc" },
        });
    return Response.json({
      sampleEvents: events.length,
      rawHeadlines: events.reduce((n, e) => n + e.items.length, 0),
      confirmed: events.filter((e) => new Set(e.items.map((i) => i.source)).size > 1).length,
      critical: events.filter((e) => e.importanceScore >= 90).length,
      p95ReceivedToPushMs: sorted.length ? sorted[Math.ceil(sorted.length * 0.95) - 1] : null,
      latency,
      notifications,
    });
  } catch {
    return Response.json({ error: "Analytics unavailable" }, { status: 503 });
  }
}
