import { isDemo } from "@/server/env";
import { telegramHealth } from "@/server/telegram-health";
import { SOURCES } from "@/config/sources";
export const dynamic = "force-dynamic";
export async function GET() {
  if (isDemo())
    return Response.json({
      mode: "demo",
      worker: false,
      sources: Object.values(SOURCES).map((s) => ({
        source: s.name,
        state: "demo",
        lastCheck: null,
        detail: "Synthetic development headlines",
        resolved: false,
      })),
    });
  const health = await telegramHealth();
  return Response.json(
    {
      mode: "live",
      worker: health.worker,
      sources: Object.entries(SOURCES).map(([id, source]) => {
        const key = id as keyof typeof health.sources;
        const channel = health.channels[key];
        const stale = (channel.missingCount ?? 0) > 0;
        return {
          source: source.name,
          state: health.sources[key] ? (stale ? "stale" : "connected") : "error",
          lastCheck: health.checkedAt,
          detail: stale ? `${channel.missingCount} Telegram messages pending recovery` : health.reason,
          ...channel,
        };
      }),
    },
    { headers: { "Cache-Control": "no-store" } },
  );
}
